from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Any, Iterable

from .models import (
    BibliographyStyle,
    EndNoteField,
    FontStyle,
    NameStyle,
    ReferenceTemplate,
    TemplateSegment,
    TextCase,
)


@dataclass(frozen=True)
class RenderedText:
    plain: str
    html: str


_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "Author": ("Author", "Authors", "author", "authors"),
    "Editor": ("Editor", "Editors", "Secondary Author", "editor", "editors"),
    "Secondary Author": ("Secondary Author", "Editor", "Editors"),
    "Journal": ("Journal", "Secondary Title", "Container Title", "journal"),
    "Book Title": ("Book Title", "Secondary Title", "Container Title"),
    "Secondary Title": ("Secondary Title", "Journal", "Book Title", "Container Title"),
    "Issue": ("Issue", "Number", "issue", "number"),
    "Number": ("Number", "Issue", "number", "issue"),
    "Pages": ("Pages", "Page", "pages", "page"),
    "DOI": ("DOI", "doi"),
    "URL": ("URL", "url"),
    "Access Date": ("Access Date", "accessed", "Accessed"),
    "Bibliography Number": ("Bibliography Number", "Citation Number", "number", "citation_number"),
    "Pages Cited": ("Pages Cited", "Locator", "locator"),
}


def _lookup(record: dict[str, Any], field: str) -> Any:
    keys = _FIELD_ALIASES.get(field, (field, field.lower(), field.replace(" ", "_")))
    for key in keys:
        if key in record and record[key] not in (None, "", [], {}):
            return record[key]
    folded = {str(key).casefold(): value for key, value in record.items()}
    for key in keys:
        value = folded.get(key.casefold())
        if value not in (None, "", [], {}):
            return value
    return None


def _people(value: Any) -> list[tuple[str, str]]:
    if value is None:
        return []
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, (list, tuple)):
        people: list[tuple[str, str]] = []
        for person in value:
            if isinstance(person, dict):
                literal = str(person.get("literal") or person.get("corporate") or "").strip()
                if literal:
                    people.append((literal, ""))
                    continue
                family = str(person.get("family") or person.get("last") or "").strip()
                given = str(person.get("given") or person.get("first") or "").strip()
                if family or given:
                    people.append((family, given))
            else:
                people.extend(_people(str(person)))
        return people

    text = str(value).strip()
    if not text:
        return []
    separators = ";" if ";" in text else "|" if "|" in text else None
    raw_people = [part.strip() for part in text.split(separators)] if separators else [text]
    output: list[tuple[str, str]] = []
    for raw in raw_people:
        if not raw:
            continue
        if "," in raw:
            family, given = [part.strip() for part in raw.split(",", 1)]
        else:
            pieces = raw.split()
            if len(pieces) == 1:
                family, given = pieces[0], ""
            else:
                family, given = pieces[-1], " ".join(pieces[:-1])
        output.append((family, given))
    return output


def _initials(given: str, style: str) -> str:
    if style == "full":
        return given
    if style == "none":
        return ""
    tokens = re.findall(r"[\wÀ-ÖØ-öø-ÿĀ-ž가-힣]+", given, flags=re.UNICODE)
    initials = [token[0] for token in tokens if token]
    if style == "spaced_with_periods":
        return ". ".join(initials) + ("." if initials else "")
    if style == "compact_with_periods":
        return ".".join(initials) + ("." if initials else "")
    if style == "spaced":
        return " ".join(initials)
    if style == "compact":
        return "".join(initials)
    return given


def _format_person(family: str, given: str, style: NameStyle) -> str:
    if style.uppercase_family:
        family = family.upper()
    given_value = _initials(given, style.initials)
    if style.order == "family_only":
        return family
    if style.order == "given_family":
        return " ".join(part for part in [given_value, family] if part)
    separator = style.name_part_separator if given_value and style.order == "family_given" else ""
    return f"{family}{separator}{given_value}".strip()


def format_names(value: Any, style: NameStyle) -> str:
    people = _people(value)
    if not people:
        return ""
    rendered = [_format_person(family, given, style) for family, given in people]
    if style.et_al_enabled and style.et_al_min_authors and len(rendered) >= style.et_al_min_authors:
        rendered = rendered[: style.et_al_use_first or 1]
        base = style.name_delimiter.join(rendered)
        et_al = style.et_al_text
        return f"{base}{style.name_delimiter}{et_al}"
    if len(rendered) == 1:
        return rendered[0]
    conjunction = ""
    if style.conjunction == "and":
        conjunction = "and"
    elif style.conjunction == "ampersand":
        conjunction = "&"
    if not conjunction:
        return style.name_delimiter.join(rendered)
    if len(rendered) == 2:
        return f"{rendered[0]}{style.last_name_delimiter}{conjunction} {rendered[1]}"
    prefix = style.name_delimiter.join(rendered[:-1])
    delimiter = style.last_name_delimiter
    if style.delimiter_precedes_last == "never" and delimiter.startswith(style.name_delimiter):
        delimiter = delimiter[len(style.name_delimiter) :]
    return f"{prefix}{delimiter}{conjunction} {rendered[-1]}"


def _apply_case(text: str, case: str) -> str:
    if case == TextCase.UPPER.value:
        return text.upper()
    if case == TextCase.LOWER.value:
        return text.lower()
    if case == TextCase.SENTENCE.value and text:
        return text[:1].upper() + text[1:]
    if case == TextCase.TITLE.value:
        # Conservative: title() is only used for a requested preview; the source data is never mutated.
        return text.title()
    return text


def _styled_html(text: str, style: str) -> str:
    escaped = html.escape(text)
    if style == FontStyle.ITALIC.value:
        return f"<em>{escaped}</em>"
    if style == FontStyle.BOLD.value:
        return f"<strong>{escaped}</strong>"
    if style == FontStyle.BOLD_ITALIC.value:
        return f"<strong><em>{escaped}</em></strong>"
    if style == FontStyle.UNDERLINE.value:
        return f"<u>{escaped}</u>"
    if style == FontStyle.SUPERSCRIPT.value:
        return f"<sup>{escaped}</sup>"
    if style == FontStyle.SUBSCRIPT.value:
        return f"<sub>{escaped}</sub>"
    return escaped


def _segment_value(
    segment: TemplateSegment,
    record: dict[str, Any],
    *,
    author_style: NameStyle,
    editor_style: NameStyle,
    bibliography: BibliographyStyle | None,
) -> str:
    if segment.kind == "literal":
        return segment.text
    if segment.kind == "line_break":
        return "\n"
    field = str(segment.field)
    value = _lookup(record, field)
    if value is None:
        return ""
    if field == EndNoteField.AUTHOR.value:
        return format_names(value, author_style)
    if field in {EndNoteField.EDITOR.value, EndNoteField.SECONDARY_AUTHOR.value}:
        return format_names(value, editor_style)
    if field in {EndNoteField.JOURNAL.value, EndNoteField.SECONDARY_TITLE.value} and bibliography:
        if bibliography.journal_name != "full":
            suffix = bibliography.journal_name.split("_")[-1]
            abbreviation = _lookup(record, f"Journal Abbreviation {suffix}")
            if abbreviation:
                value = abbreviation
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(item) for item in value)
    value = str(value)
    if bibliography and field == EndNoteField.TITLE.value and segment.text_case == TextCase.AS_IS.value:
        return _apply_case(value, str(bibliography.title_case))
    return value


def render_segments(
    segments: Iterable[TemplateSegment],
    record: dict[str, Any],
    *,
    author_style: NameStyle,
    editor_style: NameStyle | None = None,
    bibliography: BibliographyStyle | None = None,
) -> RenderedText:
    editor = editor_style or author_style
    plain_parts: list[str] = []
    html_parts: list[str] = []
    for segment in segments:
        value = _segment_value(
            segment,
            record,
            author_style=author_style,
            editor_style=editor,
            bibliography=bibliography,
        )
        if not value and segment.kind == "field" and segment.conditional:
            continue
        if segment.kind == "line_break":
            plain_parts.append("\n")
            html_parts.append("<br>")
            continue
        value = _apply_case(value, str(segment.text_case))
        count = len(_people(_lookup(record, str(segment.field)))) if segment.field else 0
        if segment.singular_text is not None or segment.plural_text is not None:
            linked = segment.singular_text if count == 1 else segment.plural_text
            if linked:
                value += linked
        plain = f"{segment.prefix}{value}{segment.suffix}"
        styled = _styled_html(value, str(segment.font_style))
        html_value = f"{html.escape(segment.prefix)}{styled}{html.escape(segment.suffix)}"
        plain_parts.append(plain)
        html_parts.append(html_value)
    return RenderedText("".join(plain_parts), "".join(html_parts))


def render_reference(
    template: ReferenceTemplate,
    record: dict[str, Any],
    bibliography: BibliographyStyle,
) -> RenderedText:
    return render_segments(
        template.segments,
        record,
        author_style=bibliography.author_style,
        editor_style=bibliography.editor_style,
        bibliography=bibliography,
    )
