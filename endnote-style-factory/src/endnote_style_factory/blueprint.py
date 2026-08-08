from __future__ import annotations

from typing import Any

from .models import JournalStyleSpec


def build_endnote_blueprint(spec: JournalStyleSpec) -> dict[str, Any]:
    """Human-auditable mapping from extracted rules to EndNote Style Editor panels."""
    return {
        "schema_version": "1.0",
        "style": {
            "name": spec.metadata.style_name,
            "journal": spec.metadata.journal_name,
            "citation_mode": spec.citation.mode,
        },
        "endnote_panels": {
            "Citations > Templates": [segment.model_dump(mode="json") for segment in spec.citation.segments],
            "Citations > Author Lists": spec.citation.author_style.model_dump(mode="json"),
            "Citations > Sort Order": [key.model_dump(mode="json") for key in spec.citation.sort_keys],
            "Citations > Numbering": {
                "collapse_numeric_ranges": spec.citation.collapse_numeric_ranges,
                "range_delimiter": spec.citation.range_delimiter,
                "use_en_dash": spec.citation.use_en_dash_for_ranges,
            },
            "Bibliography > Templates": {
                str(template.reference_type): [segment.model_dump(mode="json") for segment in template.segments]
                for template in spec.templates
            },
            "Bibliography > Layout": {
                "numbered": spec.bibliography.numbered,
                "number_segments": [
                    segment.model_dump(mode="json") for segment in spec.bibliography.number_segments
                ],
                "hanging_indent": spec.bibliography.hanging_indent,
                "line_spacing": spec.bibliography.line_spacing,
                "space_after_entry_points": spec.bibliography.space_after_entry_points,
            },
            "Bibliography > Author Lists": spec.bibliography.author_style.model_dump(mode="json"),
            "Bibliography > Editor Lists": spec.bibliography.editor_style.model_dump(mode="json"),
            "Bibliography > Sort Order": [key.model_dump(mode="json") for key in spec.bibliography.sort_keys],
            "Bibliography > Title Capitalization": spec.bibliography.title_case,
            "Bibliography > Journal Names": spec.bibliography.journal_name,
        },
        "unresolved": spec.unresolved,
        "assumptions": spec.assumptions,
        "source_hashes": spec.source_hashes,
    }
