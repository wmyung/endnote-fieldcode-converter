from __future__ import annotations

from ..models import EndNoteField, FontStyle, ReferenceType

SIGNATURES = {b"RSFTSTYL", b"ENDNENFT"}
HEADER_SIZE = 0x20

FIELD_CODES: dict[str, bytes] = {
    EndNoteField.REFERENCE_TYPE.value: b"\x01",
    EndNoteField.AUTHOR.value: b"\x02",
    EndNoteField.YEAR.value: b"\x03",
    EndNoteField.TITLE.value: b"\x04",
    EndNoteField.PAGES.value: b"\x05",
    EndNoteField.SECONDARY_TITLE.value: b"\x06",
    EndNoteField.JOURNAL.value: b"\x06",
    EndNoteField.BOOK_TITLE.value: b"\x06",
    EndNoteField.VOLUME.value: b"\x07",
    EndNoteField.ISSUE.value: b"\x08",
    EndNoteField.NUMBER.value: b"\x08",
    EndNoteField.NUMBER_OF_VOLUMES.value: b"\x09",
    EndNoteField.SECONDARY_AUTHOR.value: b"\x0A",
    EndNoteField.EDITOR.value: b"\x0A",
    EndNoteField.PLACE_PUBLISHED.value: b"\x0B",
    EndNoteField.PUBLISHER.value: b"\x0C",
    EndNoteField.SUBSIDIARY_AUTHOR.value: b"\x0D",
    EndNoteField.TRANSLATOR.value: b"\x0D",
    EndNoteField.EDITION.value: b"\x0E",
    EndNoteField.TYPE_OF_WORK.value: b"\x10",
    EndNoteField.DATE.value: b"\x11",
    EndNoteField.ABSTRACT.value: b"\x12",
    EndNoteField.LABEL.value: b"\x13",
    EndNoteField.URL.value: b"\x14",
    EndNoteField.TERTIARY_TITLE.value: b"\x15",
    EndNoteField.TERTIARY_AUTHOR.value: b"\x16",
    EndNoteField.NOTES.value: b"\x17",
    EndNoteField.ISBN.value: b"\x18",
    EndNoteField.SHORT_TITLE.value: b"\x20",
    EndNoteField.SECTION.value: b"\x23",
    EndNoteField.DOI.value: b"\x2B",
    EndNoteField.ACCESS_DATE.value: b"\x33",
    EndNoteField.CITATION.value: b"\x00\x40",
    EndNoteField.CITATION_NUMBER.value: b"\x01\x40",
    EndNoteField.RECORD_NUMBER.value: b"\x02\x40",
    EndNoteField.LOCATOR.value: b"\x06\x40",
}

CODE_TO_FIELD: dict[bytes, str] = {}
for _name, _code in FIELD_CODES.items():
    CODE_TO_FIELD.setdefault(_code, _name)

REFERENCE_TYPE_CODES: dict[str, int] = {
    ReferenceType.JOURNAL_ARTICLE.value: 0x00,
    ReferenceType.BOOK.value: 0x01,
    ReferenceType.THESIS.value: 0x02,
    ReferenceType.CONFERENCE_PROCEEDINGS.value: 0x03,
    ReferenceType.PERSONAL_COMMUNICATION.value: 0x04,
    ReferenceType.NEWSPAPER_ARTICLE.value: 0x05,
    ReferenceType.BOOK_SECTION.value: 0x07,
    ReferenceType.MAGAZINE_ARTICLE.value: 0x08,
    ReferenceType.EDITED_BOOK.value: 0x09,
    ReferenceType.REPORT.value: 0x0A,
    ReferenceType.PATENT.value: 0x0F,
    ReferenceType.WEB_PAGE.value: 0x10,
    ReferenceType.BILL.value: 0x11,
    ReferenceType.LEGAL_CASE.value: 0x12,
    ReferenceType.MANUSCRIPT.value: 0x14,
    ReferenceType.CONFERENCE_PAPER.value: 0x21,
    ReferenceType.GENERIC.value: 0x1F,
}
CODE_TO_REFERENCE_TYPE = {value: key for key, value in REFERENCE_TYPE_CODES.items()}

FORMAT_BITS: dict[str, int] = {
    FontStyle.NORMAL.value: 0,
    FontStyle.BOLD.value: 0x01,
    FontStyle.ITALIC.value: 0x02,
    FontStyle.BOLD_ITALIC.value: 0x03,
    FontStyle.UNDERLINE.value: 0x04,
    FontStyle.SUPERSCRIPT.value: 0x20,
    FontStyle.SUBSCRIPT.value: 0x40,
}
