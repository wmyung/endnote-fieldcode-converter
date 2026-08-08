from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from .models import JournalStyleSpec, ReferenceType, ValidationReport, package_root
from .renderer import render_reference, render_segments

_DEFAULT_RECORDS: dict[str, dict[str, Any]] = {
    ReferenceType.GENERIC.value: {
        "Author": [{"family": "Kim", "given": "Min J"}, {"family": "Lee", "given": "Sara"}],
        "Year": "2025",
        "Title": "A generic reference title",
        "Secondary Title": "Source Title",
        "Volume": "12",
        "Issue": "3",
        "Pages": "101-109",
        "DOI": "10.1000/example",
        "URL": "https://example.org/reference",
        "Bibliography Number": "1",
    },
    ReferenceType.JOURNAL_ARTICLE.value: {
        "Author": [
            {"family": "Kim", "given": "Min J"},
            {"family": "Lee", "given": "Sara"},
            {"family": "Park", "given": "John H"},
        ],
        "Year": "2025",
        "Title": "Clinical heterogeneity in mood disorders",
        "Journal": "Journal of Clinical Research",
        "Journal Abbreviation 1": "J Clin Res",
        "Volume": "42",
        "Issue": "7",
        "Pages": "123-131",
        "DOI": "10.1000/jcr.2025.001",
        "Bibliography Number": "1",
    },
    ReferenceType.BOOK.value: {
        "Author": [{"family": "Smith", "given": "Anna B"}],
        "Year": "2024",
        "Title": "Methods in Clinical Research",
        "Edition": "2",
        "Place Published": "Seoul",
        "Publisher": "Research Press",
        "Bibliography Number": "2",
    },
    ReferenceType.BOOK_SECTION.value: {
        "Author": [{"family": "Jones", "given": "Robert"}],
        "Year": "2023",
        "Title": "Latent profile analysis",
        "Editor": [{"family": "Brown", "given": "Emily"}],
        "Book Title": "Advanced Psychiatric Statistics",
        "Place Published": "New York",
        "Publisher": "Academic Press",
        "Pages": "55-78",
        "Bibliography Number": "3",
    },
    ReferenceType.WEB_PAGE.value: {
        "Author": [{"literal": "World Health Organization"}],
        "Year": "2026",
        "Title": "Mental health evidence portal",
        "URL": "https://example.org/mental-health",
        "Access Date": "2026-08-08",
        "Bibliography Number": "4",
    },
}


def _template_environment() -> Environment:
    # The template filename ends in .html.j2, so extension-based autoescape would treat
    # it as a Jinja file rather than HTML. Enable escaping unconditionally. Rendered
    # citation/reference fragments are escaped by renderer.py before the template marks
    # those two narrowly scoped values as safe.
    return Environment(
        loader=FileSystemLoader(str(package_root() / "templates")),
        autoescape=True,
    )


def build_preview_context(spec: JournalStyleSpec, validation: ValidationReport) -> dict[str, Any]:
    rows = []
    for template in spec.templates:
        type_name = str(template.reference_type)
        record = _DEFAULT_RECORDS.get(type_name, _DEFAULT_RECORDS[ReferenceType.GENERIC.value]).copy()
        rendered = render_reference(template, record, spec.bibliography)
        rows.append(
            {
                "reference_type": type_name,
                "plain": rendered.plain,
                "html": rendered.html,
                "record": record,
            }
        )
    citation_record = _DEFAULT_RECORDS[ReferenceType.JOURNAL_ARTICLE.value]
    citation = render_segments(
        spec.citation.segments,
        citation_record,
        author_style=spec.citation.author_style,
    )
    return {
        "spec": spec.model_dump(mode="json"),
        "validation": validation.model_dump(mode="json"),
        "rows": rows,
        "citation": citation,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def render_preview_html(spec: JournalStyleSpec, validation: ValidationReport) -> str:
    template = _template_environment().get_template("preview.html.j2")
    return template.render(**build_preview_context(spec, validation))


def write_preview(path: str | Path, spec: JournalStyleSpec, validation: ValidationReport) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_preview_html(spec, validation), encoding="utf-8")
    return target
