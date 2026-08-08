from __future__ import annotations

import hashlib
import io
import ipaddress
import mimetypes
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from docx import Document
from pypdf import PdfReader

from .models import SourceDocument, SourceKind

MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_ALLOWED_SCHEMES = {"http", "https"}


class IngestionError(RuntimeError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalize_lines(lines: Iterable[str]) -> list[str]:
    output: list[str] = []
    previous_blank = False
    for raw in lines:
        raw = raw.replace("\u00a0", " ")
        cells = [re.sub(r"[ ]+", " ", cell).strip() for cell in raw.split("\t")]
        line = "\t".join(cells).strip()
        if not line:
            if output and not previous_blank:
                output.append("")
            previous_blank = True
            continue
        output.append(line)
        previous_blank = False
    while output and output[-1] == "":
        output.pop()
    return output


def _document_from_lines(
    *,
    source_id: str,
    kind: SourceKind,
    lines: list[str],
    raw: bytes,
    mime_type: str,
    title: str | None = None,
    url: str | None = None,
    metadata: dict | None = None,
) -> SourceDocument:
    normalized = _normalize_lines(lines)
    if not any(normalized):
        raise IngestionError("No readable text was found in the supplied source")
    return SourceDocument(
        source_id=source_id,
        kind=kind,
        title=title,
        url=url,
        retrieved_at=_utc_now(),
        sha256=_sha256(raw),
        mime_type=mime_type,
        text="\n".join(normalized),
        lines=normalized,
        metadata=metadata or {},
    )


def _is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise IngestionError("Only http and https URLs are allowed")
    if not parts.hostname:
        raise IngestionError("URL hostname is missing")
    if parts.username or parts.password:
        raise IngestionError("URLs containing embedded credentials are not allowed")
    host = parts.hostname.rstrip(".")
    if host.lower() in {"localhost", "localhost.localdomain"}:
        raise IngestionError("Localhost URLs are not allowed as journal sources")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, parts.port or 443)}
    except socket.gaierror as exc:
        raise IngestionError(f"Could not resolve URL hostname: {host}") from exc
    if not addresses or any(not _is_public_ip(address) for address in addresses):
        raise IngestionError("The URL resolves to a non-public network address")
    return url


def _decode_html(raw: bytes, encoding: str | None) -> str:
    candidates = [encoding, "utf-8", "utf-8-sig", "cp949", "latin-1"]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return raw.decode(candidate)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def extract_html_text(html: str) -> tuple[str | None, list[str]]:
    soup = BeautifulSoup(html, "lxml")
    title = None
    if soup.title and soup.title.string:
        title = re.sub(r"\s+", " ", soup.title.string).strip()
    for tag in soup(["script", "style", "noscript", "svg", "canvas", "iframe", "form"]):
        tag.decompose()
    for selector in ["nav", "footer", "header", "aside"]:
        for tag in soup.select(selector):
            tag.decompose()

    root = soup.find("main") or soup.find("article") or soup.body or soup
    lines: list[str] = []
    block_tags = {
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "li",
        "dt",
        "dd",
        "caption",
        "figcaption",
        "blockquote",
        "pre",
    }
    for node in root.find_all(list(block_tags)):
        # Table content is preserved below as one tab-delimited row; do not duplicate
        # nested paragraphs or captions as independent lines.
        if node.find_parent("table") is not None:
            continue
        text = node.get_text(" ", strip=True)
        if text:
            lines.append(text)

    # Preserve tables as tab-delimited rows because citation examples often occur in tables.
    for table in root.find_all("table"):
        for row in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"])]
            if any(cells):
                lines.append("\t".join(cells))

    if not lines:
        lines = root.get_text("\n", strip=True).splitlines()
    return title, _normalize_lines(lines)


def ingest_url(
    url: str,
    *,
    source_id: str = "source-1",
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
    max_bytes: int = MAX_SOURCE_BYTES,
    client: httpx.Client | None = None,
) -> SourceDocument:
    current = validate_public_url(url)
    own_client = client is None
    http = client or httpx.Client(timeout=timeout, headers={"User-Agent": "EndNoteStyleFactory/1.0"})
    try:
        for _ in range(MAX_REDIRECTS + 1):
            validate_public_url(current)
            with http.stream("GET", current, follow_redirects=False) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise IngestionError("Redirect response did not contain a Location header")
                    current = urljoin(current, location)
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "text/html").split(";", 1)[0].strip()
                if content_type not in {
                    "text/html",
                    "application/xhtml+xml",
                    "text/plain",
                    "text/markdown",
                }:
                    raise IngestionError(f"Unsupported URL content type: {content_type}")
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise IngestionError(f"Source exceeded the {max_bytes} byte limit")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                encoding = response.encoding
                text = _decode_html(raw, encoding)
                if content_type in {"text/html", "application/xhtml+xml"}:
                    title, lines = extract_html_text(text)
                else:
                    title, lines = None, text.splitlines()
                return _document_from_lines(
                    source_id=source_id,
                    kind=SourceKind.URL,
                    lines=lines,
                    raw=raw,
                    mime_type=content_type,
                    title=title,
                    url=str(response.url),
                    metadata={"status_code": response.status_code, "redirected_from": url},
                )
        raise IngestionError(f"Too many redirects (maximum {MAX_REDIRECTS})")
    except httpx.HTTPError as exc:
        raise IngestionError(f"Could not retrieve source URL: {exc}") from exc
    finally:
        if own_client:
            http.close()


def ingest_text(
    text: str,
    *,
    title: str | None = None,
    source_id: str = "source-1",
    is_html: bool = False,
) -> SourceDocument:
    raw = text.encode("utf-8")
    if len(raw) > MAX_SOURCE_BYTES:
        raise IngestionError("Text source exceeds the maximum size")
    if is_html:
        parsed_title, lines = extract_html_text(text)
        return _document_from_lines(
            source_id=source_id,
            kind=SourceKind.HTML,
            lines=lines,
            raw=raw,
            mime_type="text/html",
            title=title or parsed_title,
        )
    return _document_from_lines(
        source_id=source_id,
        kind=SourceKind.TEXT,
        lines=text.splitlines(),
        raw=raw,
        mime_type="text/plain",
        title=title,
    )


def _extract_pdf(raw: bytes) -> tuple[list[str], dict]:
    reader = PdfReader(io.BytesIO(raw))
    lines: list[str] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text:
            lines.append(f"[Page {page_number}]")
            lines.extend(text.splitlines())
    return lines, {"pages": len(reader.pages)}


def _extract_docx(raw: bytes) -> tuple[list[str], dict]:
    document = Document(io.BytesIO(raw))
    lines = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                lines.append("\t".join(cells))
    return lines, {"paragraphs": len(document.paragraphs), "tables": len(document.tables)}


def ingest_file_bytes(
    filename: str,
    raw: bytes,
    *,
    source_id: str = "source-1",
    mime_type: str | None = None,
) -> SourceDocument:
    if len(raw) > MAX_SOURCE_BYTES:
        raise IngestionError("Uploaded source exceeds the maximum size")
    suffix = Path(filename).suffix.lower()
    mime = mime_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    metadata: dict = {"filename": Path(filename).name}
    if suffix == ".pdf" or mime == "application/pdf":
        lines, extra = _extract_pdf(raw)
        metadata.update(extra)
        mime = "application/pdf"
    elif suffix == ".docx" or mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        lines, extra = _extract_docx(raw)
        metadata.update(extra)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif suffix in {".html", ".htm"} or mime in {"text/html", "application/xhtml+xml"}:
        decoded = _decode_html(raw, None)
        parsed_title, lines = extract_html_text(decoded)
        metadata["html_title"] = parsed_title
        mime = "text/html"
    elif suffix in {".txt", ".md", ".markdown"} or mime.startswith("text/"):
        decoded = _decode_html(raw, None)
        lines = decoded.splitlines()
    else:
        raise IngestionError(f"Unsupported file type: {suffix or mime}")
    return _document_from_lines(
        source_id=source_id,
        kind=SourceKind.FILE,
        lines=lines,
        raw=raw,
        mime_type=mime,
        title=Path(filename).stem,
        metadata=metadata,
    )


def ingest_file(path: str | Path, *, source_id: str = "source-1") -> SourceDocument:
    source = Path(path)
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise IngestionError(f"Could not read source file: {exc}") from exc
    return ingest_file_bytes(source.name, raw, source_id=source_id)


def numbered_source_text(document: SourceDocument, *, start: int = 1, end: int | None = None) -> str:
    last = end or len(document.lines)
    width = len(str(last))
    return "\n".join(
        f"L{index:0{width}d}: {document.lines[index - 1]}"
        for index in range(start, min(last, len(document.lines)) + 1)
    )
