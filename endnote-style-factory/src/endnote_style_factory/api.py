from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import __version__
from .compiler import compile_style
from .ens.inspector import rank_seed_styles
from .ens.style import EnsFormatError, EnsStyleDocument
from .extractor import ExtractionError, extract_style_spec
from .ingest import MAX_SOURCE_BYTES, IngestionError, ingest_file_bytes, ingest_text, ingest_url
from .llm import LLMError, build_llm_client
from .models import (
    CompileMode,
    CompileRequest,
    ExtractRequest,
    IngestRequest,
    JournalStyleSpec,
    LLMConfig,
    PreviewRequest,
    StrictModel,
    package_root,
)
from .preview import render_preview_html
from .validator import validate_style_spec
from .workspace import workspace


class ValidationRequest(StrictModel):
    spec: JournalStyleSpec
    strict: bool = True


class SeedScanRequest(StrictModel):
    spec: JournalStyleSpec
    limit: int = Field(default=25, ge=1, le=100)
    max_files: int = Field(default=10_000, ge=1, le=100_000)


class WebCompileRequest(StrictModel):
    spec: JournalStyleSpec
    mode: CompileMode = CompileMode.STRICT_NATIVE
    seed_token: str | None = None
    finalize_with_endnote: bool = True
    endnote_executable: str | None = None


class SeedInspectRequest(StrictModel):
    seed_token: str


_MEDIA_BY_KIND = {
    "style_spec": "application/json",
    "validation_report": "application/json",
    "endnote_blueprint": "application/json",
    "preview": "text/html",
    "audit_csl": "application/xml",
    "stylepack": "application/zip",
    "endnote_style": "application/octet-stream",
    "endnote_draft": "application/octet-stream",
    "endnote_rejected": "application/octet-stream",
}


async def _read_upload_limited(file: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await file.read(min(1024 * 1024, limit + 1 - size))
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail=f"Upload exceeds the {limit} byte limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _resolve_seed(token: str | None) -> str | None:
    if not token:
        return None
    registered = workspace.resolve(token)
    if not registered:
        raise HTTPException(status_code=404, detail="Uploaded seed token was not found or expired")
    return str(registered.path)


def create_app() -> FastAPI:
    app = FastAPI(
        title="EndNote Style Factory",
        version=__version__,
        docs_url=None,
        redoc_url=None,
    )
    static_dir = package_root() / "static"

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse((static_dir / "index.html").read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "workspace_ready": workspace.root.is_dir()}

    @app.post("/api/ingest")
    def ingest(request: IngestRequest) -> dict[str, Any]:
        try:
            if str(request.kind) == "url":
                document = ingest_url(request.url or "")
            else:
                document = ingest_text(
                    request.text or "",
                    title=request.title,
                    is_html=str(request.kind) == "html",
                )
        except IngestionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return document.model_dump(mode="json")

    @app.post("/api/ingest/file")
    async def ingest_file(file: UploadFile = File(...)) -> dict[str, Any]:
        data = await _read_upload_limited(file, MAX_SOURCE_BYTES)
        try:
            document = ingest_file_bytes(
                file.filename or "source.txt",
                data,
                mime_type=file.content_type,
            )
        except IngestionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return document.model_dump(mode="json")

    @app.post("/api/seeds/upload")
    async def upload_seed(file: UploadFile = File(...)) -> dict[str, Any]:
        name = file.filename or "seed.ens"
        if Path(name).suffix.lower() != ".ens":
            raise HTTPException(status_code=422, detail="Seed file must have the .ens extension")
        data = await _read_upload_limited(file, 20 * 1024 * 1024)
        try:
            inspection = EnsStyleDocument.from_bytes(data).inspect()
        except EnsFormatError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported or malformed .ens seed: {exc}") from exc
        stored = workspace.store_upload(name, data)
        return {
            "token": stored.token,
            "filename": stored.download_name,
            "inspection": inspection.__dict__,
        }

    @app.post("/api/llm/models")
    def llm_models(config: LLMConfig) -> dict[str, Any]:
        try:
            models = build_llm_client(config).list_models()
        except LLMError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"models": models}

    @app.post("/api/extract")
    def extract(request: ExtractRequest) -> dict[str, Any]:
        try:
            spec = extract_style_spec(request)
        except ExtractionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return spec.model_dump(mode="json")

    @app.post("/api/validate")
    def validate(request: ValidationRequest) -> dict[str, Any]:
        return validate_style_spec(request.spec, strict=request.strict).model_dump(mode="json")

    @app.post("/api/preview", response_class=HTMLResponse)
    def preview(request: PreviewRequest) -> HTMLResponse:
        report = validate_style_spec(request.spec, strict=False)
        return HTMLResponse(render_preview_html(request.spec, report))

    @app.post("/api/seeds/scan")
    def scan_seeds(request: SeedScanRequest) -> list[dict[str, Any]]:
        candidates = rank_seed_styles(
            request.spec,
            None,
            limit=request.limit,
            max_files=request.max_files,
        )
        return [candidate.__dict__ for candidate in candidates]

    @app.post("/api/seeds/inspect")
    def inspect_seed(request: SeedInspectRequest) -> dict[str, Any]:
        path = _resolve_seed(request.seed_token)
        if path is None:
            raise HTTPException(status_code=422, detail="An uploaded seed token is required")
        try:
            return EnsStyleDocument.from_file(path).inspect().__dict__
        except (OSError, EnsFormatError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/compile")
    def compile_endpoint(request: WebCompileRequest) -> dict[str, Any]:
        seed_path = _resolve_seed(request.seed_token)
        project = workspace.create_project(request.spec.metadata.style_name)
        result = compile_style(
            CompileRequest(
                spec=request.spec,
                seed_ens_path=seed_path,
                output_dir=str(project),
                mode=request.mode,
                finalize_with_endnote=request.finalize_with_endnote,
                endnote_executable=request.endnote_executable,
            )
        )
        downloads = []
        for artifact in result.artifacts:
            path = Path(artifact.path)
            media = _MEDIA_BY_KIND.get(
                artifact.kind,
                mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            )
            registered = workspace.register(path, media_type=media)
            downloads.append(
                {
                    "kind": artifact.kind,
                    "filename": registered.download_name,
                    "token": registered.token,
                    "url": f"/api/artifacts/{registered.token}",
                    "sha256": artifact.sha256,
                    "verified": artifact.verified,
                    "note": artifact.note,
                }
            )
        payload = result.model_dump(mode="json")
        payload["downloads"] = downloads
        return payload

    @app.get("/api/artifacts/{token}")
    def download_artifact(token: str) -> FileResponse:
        item = workspace.resolve(token)
        if not item:
            raise HTTPException(status_code=404, detail="Artifact token was not found or expired")
        return FileResponse(
            item.path,
            media_type=item.media_type,
            filename=item.download_name,
        )

    return app


app = create_app()
