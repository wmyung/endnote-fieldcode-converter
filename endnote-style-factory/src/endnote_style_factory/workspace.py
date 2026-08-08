from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from platformdirs import user_data_dir


_SAFE_NAME = re.compile(r"[^0-9A-Za-z가-힣._-]+")


@dataclass(frozen=True)
class RegisteredFile:
    token: str
    path: Path
    download_name: str
    media_type: str


class WorkspaceManager:
    """Local artifact registry.

    Tokens are intentionally process-local. A browser cannot request an arbitrary filesystem path;
    it can only download a file explicitly registered by the local API process.
    """

    def __init__(self, root: str | Path | None = None):
        configured_root = os.environ.get("ENSF_WORKSPACE_ROOT")
        base = (
            Path(root)
            if root
            else Path(configured_root)
            if configured_root
            else Path(user_data_dir("EndNoteStyleFactory", "OpenAI"))
        )
        self.root = (base / "projects").expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._files: dict[str, RegisteredFile] = {}
        self._lock = RLock()

    @staticmethod
    def safe_filename(name: str) -> str:
        cleaned = _SAFE_NAME.sub("-", Path(name).name).strip("-._")
        return cleaned or "artifact"

    def create_project(self, prefix: str = "project") -> Path:
        token = secrets.token_hex(8)
        project = self.root / f"{self.safe_filename(prefix)}-{token}"
        project.mkdir(parents=True, exist_ok=False)
        return project

    def store_upload(self, filename: str, data: bytes, *, media_type: str = "application/octet-stream") -> RegisteredFile:
        project = self.create_project("upload")
        path = project / self.safe_filename(filename)
        path.write_bytes(data)
        return self.register(path, download_name=path.name, media_type=media_type)

    def register(
        self,
        path: str | Path,
        *,
        download_name: str | None = None,
        media_type: str = "application/octet-stream",
    ) -> RegisteredFile:
        resolved = Path(path).expanduser().resolve(strict=True)
        token = secrets.token_urlsafe(24)
        registered = RegisteredFile(
            token=token,
            path=resolved,
            download_name=self.safe_filename(download_name or resolved.name),
            media_type=media_type,
        )
        with self._lock:
            self._files[token] = registered
        return registered

    def resolve(self, token: str) -> RegisteredFile | None:
        with self._lock:
            item = self._files.get(token)
        if item is None or not item.path.is_file():
            return None
        return item


workspace = WorkspaceManager()
