from __future__ import annotations

import io

import pytest
from docx import Document

from endnote_style_factory.ingest import (
    IngestionError,
    extract_html_text,
    ingest_file_bytes,
    ingest_text,
    numbered_source_text,
    validate_public_url,
)


def test_ingest_text_normalizes_whitespace():
    doc = ingest_text("A   B\n\n\nC\u00a0D", title="Rules")
    assert doc.lines == ["A B", "", "C D"]
    assert doc.title == "Rules"
    assert len(doc.sha256) == 64


def test_numbered_source_text_preserves_line_numbers():
    doc = ingest_text("one\ntwo\nthree")
    assert numbered_source_text(doc).splitlines() == ["L1: one", "L2: two", "L3: three"]


def test_html_extraction_drops_navigation_and_preserves_table():
    title, lines = extract_html_text(
        "<html><head><title>Guide</title></head><body><nav>noise</nav><main>"
        "<h1>References</h1><p>Use numbers.</p><table><tr><td>A</td><td>B</td></tr></table>"
        "<script>bad()</script></main></body></html>"
    )
    assert title == "Guide"
    assert "noise" not in lines
    assert "bad()" not in lines
    assert "A\tB" in lines


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "http://localhost/a", "http://user:pass@example.com/a"],
)
def test_url_security_rejects_unsafe_sources(url):
    with pytest.raises(IngestionError):
        validate_public_url(url)


def test_text_file_ingestion():
    doc = ingest_file_bytes("guide.txt", b"References\nExample")
    assert doc.mime_type.startswith("text/")
    assert doc.lines[0] == "References"


def test_html_file_ingestion():
    doc = ingest_file_bytes("guide.html", b"<main><p>Reference example</p></main>")
    assert doc.lines == ["Reference example"]


def test_docx_ingestion_includes_tables():
    source = Document()
    source.add_paragraph("Reference rules")
    table = source.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Type"
    table.cell(0, 1).text = "Example"
    stream = io.BytesIO()
    source.save(stream)
    doc = ingest_file_bytes("rules.docx", stream.getvalue())
    assert "Reference rules" in doc.lines
    assert "Type\tExample" in doc.lines


def test_unsupported_file_is_rejected():
    with pytest.raises(IngestionError, match="Unsupported file type"):
        ingest_file_bytes("malware.exe", b"MZ")


def test_html_table_text_is_not_duplicated():
    _, lines = extract_html_text(
        "<main><table><tr><td><p>Journal article</p></td><td>Example</td></tr></table></main>"
    )
    assert lines == ["Journal article\tExample"]
