from __future__ import annotations

from datetime import datetime, timezone
from lxml import etree

from .models import EndNoteField, JournalStyleSpec, ReferenceType, TemplateSegment

CSL_NS = "http://purl.org/net/xbiblio/csl"
NSMAP = {None: CSL_NS}

_FIELD_MAP = {
    EndNoteField.TITLE.value: "title",
    EndNoteField.PAGES.value: "page",
    EndNoteField.SECONDARY_TITLE.value: "container-title",
    EndNoteField.JOURNAL.value: "container-title",
    EndNoteField.BOOK_TITLE.value: "container-title",
    EndNoteField.VOLUME.value: "volume",
    EndNoteField.ISSUE.value: "issue",
    EndNoteField.NUMBER.value: "issue",
    EndNoteField.PLACE_PUBLISHED.value: "publisher-place",
    EndNoteField.PUBLISHER.value: "publisher",
    EndNoteField.EDITION.value: "edition",
    EndNoteField.TYPE_OF_WORK.value: "genre",
    EndNoteField.URL.value: "URL",
    EndNoteField.DOI.value: "DOI",
    EndNoteField.ISBN.value: "ISBN",
    EndNoteField.CITATION_NUMBER.value: "citation-number",
    EndNoteField.LABEL.value: "citation-label",
    EndNoteField.LOCATOR.value: "locator",
}
_TYPE_MAP = {
    ReferenceType.JOURNAL_ARTICLE.value: "article-journal",
    ReferenceType.BOOK.value: "book",
    ReferenceType.BOOK_SECTION.value: "chapter",
    ReferenceType.EDITED_BOOK.value: "book",
    ReferenceType.CONFERENCE_PAPER.value: "paper-conference",
    ReferenceType.CONFERENCE_PROCEEDINGS.value: "book",
    ReferenceType.THESIS.value: "thesis",
    ReferenceType.REPORT.value: "report",
    ReferenceType.WEB_PAGE.value: "webpage",
    ReferenceType.NEWSPAPER_ARTICLE.value: "article-newspaper",
    ReferenceType.MAGAZINE_ARTICLE.value: "article-magazine",
    ReferenceType.PREPRINT.value: "article",
    ReferenceType.DATASET.value: "dataset",
    ReferenceType.SOFTWARE.value: "software",
    ReferenceType.PATENT.value: "patent",
    ReferenceType.LEGAL_CASE.value: "legal_case",
    ReferenceType.BILL.value: "bill",
    ReferenceType.MANUSCRIPT.value: "manuscript",
    ReferenceType.PERSONAL_COMMUNICATION.value: "personal_communication",
}


def _q(tag: str) -> str:
    return f"{{{CSL_NS}}}{tag}"


def _format_attributes(segment: TemplateSegment) -> dict[str, str]:
    attrs: dict[str, str] = {}
    if segment.prefix:
        attrs["prefix"] = segment.prefix
    if segment.suffix:
        attrs["suffix"] = segment.suffix
    style = str(segment.font_style)
    if style in {"italic", "bold_italic"}:
        attrs["font-style"] = "italic"
    if style in {"bold", "bold_italic"}:
        attrs["font-weight"] = "bold"
    if style == "underline":
        attrs["text-decoration"] = "underline"
    if style == "superscript":
        attrs["vertical-align"] = "sup"
    if style == "subscript":
        attrs["vertical-align"] = "sub"
    text_case = str(segment.text_case)
    case_map = {"sentence": "sentence", "title": "title", "lower": "lowercase", "upper": "uppercase"}
    if text_case in case_map:
        attrs["text-case"] = case_map[text_case]
    return attrs


def _name_element(parent: etree._Element, variable: str, segment: TemplateSegment, spec: JournalStyleSpec, bibliography: bool) -> None:
    names = etree.SubElement(parent, _q("names"), variable=variable, **_format_attributes(segment))
    style = spec.bibliography.author_style if bibliography else spec.citation.author_style
    attrs = {
        "delimiter": style.name_delimiter,
        "initialize-with": {
            "spaced_with_periods": ". ",
            "compact_with_periods": ".",
            "spaced": " ",
            "compact": "",
            "none": "",
            "full": "",
        }[style.initials],
    }
    if style.order == "family_given":
        attrs["name-as-sort-order"] = "all"
        attrs["sort-separator"] = style.name_part_separator
    if style.order == "family_only":
        attrs["form"] = "short"
    if style.conjunction == "and":
        attrs["and"] = "text"
    elif style.conjunction == "ampersand":
        attrs["and"] = "symbol"
    etree.SubElement(names, _q("name"), **attrs)


def _append_segment(parent: etree._Element, segment: TemplateSegment, spec: JournalStyleSpec, *, bibliography: bool) -> None:
    if segment.kind == "literal":
        etree.SubElement(parent, _q("text"), value=segment.text, **_format_attributes(segment))
        return
    if segment.kind == "line_break":
        etree.SubElement(parent, _q("text"), value="\n")
        return
    field = str(segment.field)
    if field == EndNoteField.AUTHOR.value:
        _name_element(parent, "author", segment, spec, bibliography)
        return
    if field in {EndNoteField.EDITOR.value, EndNoteField.SECONDARY_AUTHOR.value}:
        _name_element(parent, "editor", segment, spec, bibliography)
        return
    if field == EndNoteField.YEAR.value:
        date = etree.SubElement(parent, _q("date"), variable="issued", **_format_attributes(segment))
        etree.SubElement(date, _q("date-part"), name="year")
        return
    if field == EndNoteField.ACCESS_DATE.value:
        date = etree.SubElement(parent, _q("date"), variable="accessed", **_format_attributes(segment))
        etree.SubElement(date, _q("date-part"), name="year")
        return
    variable = _FIELD_MAP.get(field)
    if variable:
        etree.SubElement(parent, _q("text"), variable=variable, **_format_attributes(segment))
    else:
        etree.SubElement(parent, _q("text"), value=f"[{field}]", **_format_attributes(segment))


def generate_csl(spec: JournalStyleSpec) -> bytes:
    root = etree.Element(_q("style"), nsmap=NSMAP, version="1.0", **{"class": "note" if str(spec.citation.mode) == "note" else "in-text"})
    info = etree.SubElement(root, _q("info"))
    etree.SubElement(info, _q("title")).text = spec.metadata.style_name
    identifier = "urn:endnote-style-factory:" + spec.metadata.style_name.lower().replace(" ", "-")
    etree.SubElement(info, _q("id")).text = identifier
    etree.SubElement(info, _q("updated")).text = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    citation = etree.SubElement(root, _q("citation"))
    if spec.citation.author_style.et_al_enabled:
        citation.set("et-al-min", str(spec.citation.author_style.et_al_min_authors))
        citation.set("et-al-use-first", str(spec.citation.author_style.et_al_use_first))
    layout = etree.SubElement(citation, _q("layout"), delimiter=spec.citation.multiple_citation_delimiter)
    for segment in spec.citation.segments:
        _append_segment(layout, segment, spec, bibliography=False)

    bibliography = etree.SubElement(root, _q("bibliography"))
    if spec.bibliography.hanging_indent:
        bibliography.set("hanging-indent", "true")
    if spec.bibliography.author_style.et_al_enabled:
        bibliography.set("et-al-min", str(spec.bibliography.author_style.et_al_min_authors))
        bibliography.set("et-al-use-first", str(spec.bibliography.author_style.et_al_use_first))
    bib_layout = etree.SubElement(bibliography, _q("layout"))
    templates = {str(template.reference_type): template for template in spec.templates}
    typed = [(key, value) for key, value in templates.items() if key != ReferenceType.GENERIC.value]
    generic = templates.get(ReferenceType.GENERIC.value)
    if typed:
        choose = etree.SubElement(bib_layout, _q("choose"))
        for index, (type_name, template) in enumerate(typed):
            tag = "if" if index == 0 else "else-if"
            branch = etree.SubElement(choose, _q(tag), type=_TYPE_MAP.get(type_name, "article"))
            for segment in template.segments:
                _append_segment(branch, segment, spec, bibliography=True)
        if generic:
            branch = etree.SubElement(choose, _q("else"))
            for segment in generic.segments:
                _append_segment(branch, segment, spec, bibliography=True)
    elif generic:
        for segment in generic.segments:
            _append_segment(bib_layout, segment, spec, bibliography=True)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=True)
