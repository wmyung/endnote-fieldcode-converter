#!/usr/bin/env python3
"""Hardened DOCX to EndNote field-code converter.

The converter is intentionally conservative:
- it preserves visible text and run properties;
- it inserts EndNote fields around isolated citation runs instead of rebuilding
  whole paragraphs;
- it supports all WordprocessingML story parts that contain paragraphs;
- it embeds a traveling-library payload both as visible field data and as
  base64 ``w:fldData`` using the nested ``ADDIN EN.CITE.DATA`` pattern;
- it produces a machine-readable report and deterministic manual-mapping
  template whenever automatic matching is not safe.

This project is independent of Clarivate. Microsoft Word with EndNote CWYW is
required for the final proprietary "Update Citations and Bibliography" check.
"""
from __future__ import annotations

import argparse
import base64
import copy
import dataclasses
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
import textwrap
import uuid
import zipfile
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, MutableMapping, Optional, Sequence, Tuple

try:
    from lxml import etree
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Missing dependency: lxml. Install: python -m pip install -r requirements-hardened.txt") from exc

__version__ = "2.0.2-hardened"

NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_XML = "http://www.w3.org/XML/1998/namespace"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
W = "{%s}" % NS_W
R = "{%s}" % NS_R
XML = "{%s}" % NS_XML
NSMAP = {"w": NS_W, "r": NS_R}

REF_HEADING_RE = re.compile(
    r"^(?:references?|bibliography|works\s+cited|literature\s+cited|참고\s*문헌|인용\s*문헌)\s*[:：]?\s*$",
    re.I,
)
STOP_HEADINGS = {
    "acknowledgements", "acknowledgments", "author contributions", "funding",
    "conflicts of interest", "conflict of interest", "competing interests",
    "declarations", "supplementary material", "supplemental material", "tables",
    "figures", "figure legends", "disclosures", "appendix", "appendices",
    "감사의 글", "저자 기여", "연구비", "이해상충", "부록", "표", "그림",
}
MAIN_TEXT_HEADINGS = {
    "abstract", "summary", "structured abstract", "introduction", "background",
    "초록", "요약", "서론", "배경",
}
EXPLICIT_REF_RE = re.compile(
    r"^\s*(?:\[\s*(\d{1,5})\s*\]|\(\s*(\d{1,5})\s*\)|(\d{1,5})\s*[.)]|(\d{1,5})\s{2,})(?:\s*)(.*)$",
    re.S,
)
YEAR_RE = re.compile(r"(?<!\d)((?:18|19|20)\d{2})([a-z]?)?(?!\d)", re.I)
DOI_RE = re.compile(r"\b(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)?(10\.\d{4,9}/[-._;()/:A-Z0-9]+)", re.I)
PMID_RE = re.compile(r"\bPMID\s*[:：]?\s*(\d{5,10})\b", re.I)
URL_RE = re.compile(r"https?://[^\s<>\]\[)]+", re.I)

NUM_INNER = r"\s*\d{1,5}\s*(?:(?:,|;|，|；|\-|\u2010|\u2011|\u2012|\u2013|\u2014|\u2212)\s*\d{1,5}\s*)*"
NUM_BRACKET_RE = re.compile(rf"(?:\[({NUM_INNER})\]|［({NUM_INNER})］)")
NUM_PAREN_RE = re.compile(rf"(?:\(({NUM_INNER})\)|（({NUM_INNER})）)")
TEMP_CITATION_RE = re.compile(r"\{([^{}\r\n]{1,260}?)(?:#\s*(\d{1,9}))\s*\}")
AUTHOR_YEAR_PAREN_RE = re.compile(
    r"(?:\(|（)([^()\r\n]{0,260}?(?:(?:18|19|20)\d{2}[a-z]?)[^()\r\n]{0,120}?)(?:\)|）)",
    re.I,
)
NARRATIVE_RE = re.compile(
    r"\b([A-ZÀ-ÖØ-öø-ÿ가-힣][A-Za-zÀ-ÖØ-öø-ÿ'’\-가-힣]{1,80}(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z'’\-]+|&\s*[A-Z][A-Za-z'’\-]+|등))?)\s*(?:\(|（)((?:18|19|20)\d{2}[a-z]?)(?:\)|）)",
    re.I,
)
SUPER_NUM_RE = re.compile(r"(?<!\d)(\d{1,4}(?:\s*(?:,|;|\-|\u2013|\u2014)\s*\d{1,4})*)(?!\d)")
PLAIN_CITE_NUM = r"(?:[1-9]\d{0,4})"
PLAIN_CITE_SEQ = rf"{PLAIN_CITE_NUM}(?:\s*(?:,|;|\-|\u2013|\u2014)\s*{PLAIN_CITE_NUM})*"
PLAIN_CITE_RE = re.compile(
    rf"(?<=[A-Za-zÀ-ÖØ-öø-ÿ가-힣\),.;:])({PLAIN_CITE_SEQ})(?=(?:\s|[.;,:）)\u2013\u2014-]|$))"
)

MAX_ZIP_MEMBERS = 10_000
MAX_TOTAL_UNCOMPRESSED = 512 * 1024 * 1024
MAX_SINGLE_MEMBER = 128 * 1024 * 1024
MAX_XML_MEMBER = 32 * 1024 * 1024
MAX_COMPRESSION_RATIO = 500

ICD10_PREFIXES = set("ABCDEFGHJKLMNPQRSTVWXYZ")
AIR_POLLUTANT_PREFIXES = {
    "PM", "NO", "NOX", "SO", "SOX", "CO", "CO2", "O3", "NH3", "CH4",
    "BC", "EC", "OC", "VOC", "VOCS",
}
ELEMENT_SYMBOLS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra",
    "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg",
    "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
}


class ConverterError(RuntimeError):
    """Base converter error."""


class UnsafeEditError(ConverterError):
    """Raised when a text range cannot be isolated without risking content loss."""


@dataclass
class Issue:
    level: str
    code: str
    message: str
    part: str = ""
    paragraph_index: Optional[int] = None
    candidate_id: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class ReferenceRecord:
    num: int
    raw_text: str = ""
    ref_type: str = "journal_article"
    authors: List[str] = field(default_factory=list)
    title: str = ""
    journal: str = ""
    book_title: str = ""
    publisher: str = ""
    year: str = ""
    year_suffix: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str = ""
    pmid: str = ""
    url: str = ""
    record_number: str = ""
    source: str = "document"
    parsed: bool = False
    paragraph_indices: List[int] = field(default_factory=list)

    @property
    def first_author(self) -> str:
        if not self.authors:
            return ""
        return surname_from_author(self.authors[0])

    def merge_missing(self, other: "ReferenceRecord") -> None:
        for name in (
            "ref_type", "title", "journal", "book_title", "publisher", "year",
            "year_suffix", "volume", "issue", "pages", "doi", "pmid", "url",
            "record_number",
        ):
            current = getattr(self, name)
            incoming = getattr(other, name)
            if (not current or current == "journal_article" and name == "ref_type") and incoming:
                setattr(self, name, incoming)
        if not self.authors and other.authors:
            self.authors = list(other.authors)
        self.parsed = self.parsed or other.parsed
        if other.source and other.source != "document":
            self.source = f"{self.source}+{other.source}"

    def as_dict(self) -> Dict[str, Any]:
        data = dataclasses.asdict(self)
        data["first_author"] = self.first_author
        return data


@dataclass
class ReferenceSection:
    found: bool = False
    heading_index: Optional[int] = None
    start_index: Optional[int] = None
    end_index: Optional[int] = None
    entry_paragraph_indices: List[int] = field(default_factory=list)
    heading_text: str = ""
    mode: str = ""
    safe_to_wrap: bool = False
    wrap_reason: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class CitationCandidate:
    candidate_id: str
    part: str
    paragraph_index: int
    start: int
    end: int
    text: str
    style: str
    reference_numbers: List[int] = field(default_factory=list)
    status: str = "mapped"
    reason: str = ""
    manually_added: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class TextSpan:
    start: int
    end: int
    text_node: etree._Element
    run: etree._Element
    superscript: bool
    inside_field: bool
    inside_endnote: bool


@dataclass
class RunSpan:
    start: int
    end: int
    run: etree._Element
    text: str


@dataclass
class ZipMember:
    info: zipfile.ZipInfo
    data: bytes


class DocxPackage:
    """DOCX package that retains original member order, ZipInfo and bytes."""

    def __init__(self, source: Path, members: "OrderedDict[str, ZipMember]") -> None:
        self.source = source
        self.members = members
        self.modified: Dict[str, bytes] = {}

    @classmethod
    def load(cls, path: Path) -> "DocxPackage":
        if not path.exists():
            raise ConverterError(f"Input file not found: {path}")
        if not zipfile.is_zipfile(path):
            raise ConverterError("Input is not a readable DOCX ZIP package. It may be encrypted or damaged.")
        members: "OrderedDict[str, ZipMember]" = OrderedDict()
        with zipfile.ZipFile(path, "r") as zin:
            infos = zin.infolist()
            if len(infos) > MAX_ZIP_MEMBERS:
                raise ConverterError(f"DOCX contains too many ZIP members: {len(infos)}")
            total_uncompressed = 0
            seen_names: set[str] = set()
            for info in infos:
                normalized_name = info.filename.replace("\\", "/")
                path_parts = [part for part in normalized_name.split("/") if part]
                if normalized_name.startswith("/") or ".." in path_parts:
                    raise ConverterError(f"Unsafe ZIP member path: {info.filename}")
                if info.filename in seen_names:
                    raise ConverterError(f"Duplicate ZIP member: {info.filename}")
                seen_names.add(info.filename)
                if info.flag_bits & 0x1:
                    raise ConverterError(f"Encrypted ZIP member is not supported: {info.filename}")
                if info.file_size > MAX_SINGLE_MEMBER:
                    raise ConverterError(f"DOCX ZIP member is too large: {info.filename}")
                if info.filename.endswith(".xml") and info.file_size > MAX_XML_MEMBER:
                    raise ConverterError(f"DOCX XML member is too large: {info.filename}")
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_TOTAL_UNCOMPRESSED:
                    raise ConverterError("DOCX expands beyond the safe uncompressed-size limit.")
                if (
                    info.file_size > 1024 * 1024
                    and info.compress_size > 0
                    and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
                ):
                    raise ConverterError(f"Suspicious ZIP compression ratio: {info.filename}")
            bad = zin.testzip()
            if bad:
                raise ConverterError(f"Corrupt ZIP member in input DOCX: {bad}")
            for info in infos:
                members[info.filename] = ZipMember(copy.copy(info), zin.read(info.filename))
        if "word/document.xml" not in members:
            raise ConverterError("word/document.xml is missing; input is not a standard DOCX file.")
        if any(name.startswith("_xmlsignatures/") for name in members):
            raise ConverterError(
                "The DOCX contains a digital signature. Create an unsigned working copy before conversion; "
                "modifying a signed package invalidates the signature."
            )
        return cls(path, members)

    def get(self, name: str) -> bytes:
        if name in self.modified:
            return self.modified[name]
        return self.members[name].data

    def set(self, name: str, data: bytes) -> None:
        if name not in self.members:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            self.members[name] = ZipMember(info, b"")
        self.modified[name] = data

    def parse_xml(self, name: str, recover: bool = False) -> etree._Element:
        data = self.get(name)
        if b"<!DOCTYPE" in data.upper():
            raise ConverterError(f"DOCTYPE is not allowed in DOCX XML: {name}")
        parser = etree.XMLParser(
            remove_blank_text=False,
            recover=recover,
            resolve_entities=False,
            no_network=True,
            huge_tree=False,
        )
        try:
            return etree.fromstring(data, parser)
        except etree.XMLSyntaxError as exc:
            raise ConverterError(f"Invalid XML in {name}: {exc}") from exc

    def story_parts(self) -> List[str]:
        preferred: List[str] = []
        for name in self.members:
            if not name.startswith("word/") or not name.endswith(".xml"):
                continue
            if name in {
                "word/styles.xml", "word/settings.xml", "word/numbering.xml",
                "word/fontTable.xml", "word/webSettings.xml", "word/commentsExtended.xml",
                "word/commentsIds.xml", "word/people.xml",
            } or name.startswith("word/theme/"):
                continue
            data = self.get(name)
            if b"<w:p" not in data and b":p" not in data:
                continue
            try:
                root = self.parse_xml(name)
            except ConverterError:
                continue
            if root.xpath(".//w:p", namespaces=NSMAP):
                preferred.append(name)
        if "word/document.xml" in preferred:
            preferred.remove("word/document.xml")
            preferred.insert(0, "word/document.xml")
        return preferred

    def write(self, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destination, "w") as zout:
            for name, member in self.members.items():
                info = copy.copy(member.info)
                data = self.modified.get(name, member.data)
                zout.writestr(info, data)


@dataclass
class FieldState:
    instr: str = ""
    separated: bool = False
    fld_data: str = ""

    @property
    def is_endnote(self) -> bool:
        upper = self.instr.upper()
        return "ADDIN EN.CITE" in upper or "ADDIN EN.REFLIST" in upper


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_dash(text: str) -> str:
    return re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2212]", "-", text)


def normalize_name(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"\bet\s+al\.?\b", "", text, flags=re.I)
    text = re.sub(r"\b(and|&|등)\b.*$", "", text, flags=re.I)
    text = re.sub(r"[^0-9A-Za-zÀ-ÖØ-öø-ÿ가-힣]+", "", text).casefold()
    return text


def title_tokens(text: str) -> set[str]:
    return {
        token for token in re.findall(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ가-힣]+", (text or "").casefold())
        if len(token) > 2
    }


def title_similarity(a: str, b: str) -> float:
    aa, bb = title_tokens(a), title_tokens(b)
    if not aa or not bb:
        return 0.0
    return len(aa & bb) / len(aa | bb)


def surname_from_author(author: str) -> str:
    author = normalize_space(author.strip(" ,.;"))
    if not author:
        return ""
    if "," in author:
        return author.split(",", 1)[0].strip()
    parts = author.split()
    if len(parts) == 1:
        return parts[0]
    # Vancouver: Smith JA / Smith J A / Kim HJ
    trailing_initials = 0
    for part in reversed(parts):
        compact = part.replace(".", "")
        if re.fullmatch(r"[A-ZÀ-ÖØ-Þ]{1,4}", compact):
            trailing_initials += 1
        else:
            break
    if trailing_initials:
        return " ".join(parts[:-trailing_initials]) or parts[0]
    # APA without comma is uncommon; first token is usually surname in citations.
    return parts[0]


def split_author_list(text: str) -> List[str]:
    text = re.sub(r"\bet\s+al\.?", "", text or "", flags=re.I)
    text = re.sub(r"\s+(?:and|&)\s+", ";", text, flags=re.I)
    if ";" in text:
        tokens = [normalize_space(x) for x in text.split(";")]
    else:
        # Vancouver lists often use comma between complete "Surname Initials" tokens.
        tokens = [normalize_space(x) for x in re.split(r"\s*,\s*(?=[A-ZÀ-ÖØ-Þ가-힣])", text)]
    return [x.strip(" ,.;") for x in tokens if x.strip(" ,.;")]


def clean_reference_text(text: str) -> str:
    text = normalize_space(text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text.strip()


def nearest_ancestor(element: etree._Element, tag: str, stop: Optional[etree._Element] = None) -> Optional[etree._Element]:
    cur = element.getparent()
    while cur is not None and cur is not stop:
        if cur.tag == tag:
            return cur
        cur = cur.getparent()
    return stop if stop is not None and stop.tag == tag else None


def belongs_to_paragraph(element: etree._Element, paragraph: etree._Element) -> bool:
    cur = element.getparent()
    while cur is not None:
        if cur.tag == W + "p":
            return cur is paragraph
        cur = cur.getparent()
    return False


def has_ancestor(element: etree._Element, tag: str, stop: Optional[etree._Element] = None) -> bool:
    cur = element.getparent()
    while cur is not None and cur is not stop:
        if cur.tag == tag:
            return True
        cur = cur.getparent()
    return False


def run_is_hidden(run: etree._Element) -> bool:
    rpr = run.find(W + "rPr")
    if rpr is None:
        return False
    return rpr.find(W + "vanish") is not None or rpr.find(W + "webHidden") is not None


def run_is_superscript(run: etree._Element) -> bool:
    return bool(run.xpath("./w:rPr/w:vertAlign[@w:val='superscript']", namespaces=NSMAP))


def paragraphs_in_root(root: etree._Element) -> List[etree._Element]:
    return list(root.xpath(".//w:p", namespaces=NSMAP))


def paragraph_text_spans(paragraph: etree._Element) -> Tuple[str, List[TextSpan]]:
    text_parts: List[str] = []
    spans: List[TextSpan] = []
    stack: List[FieldState] = []
    position = 0
    for element in paragraph.iter():
        if element is paragraph:
            continue
        if not belongs_to_paragraph(element, paragraph):
            continue
        if element.tag == W + "fldChar":
            field_type = element.get(W + "fldCharType") or element.get("fldCharType")
            if field_type == "begin":
                fld_data_el = element.find(W + "fldData")
                stack.append(FieldState(fld_data=(fld_data_el.text or "") if fld_data_el is not None else ""))
            elif field_type == "separate":
                if stack:
                    stack[-1].separated = True
            elif field_type == "end":
                if stack:
                    stack.pop()
            continue
        if element.tag == W + "instrText":
            if stack and element.text:
                stack[-1].instr += element.text
            continue
        if element.tag != W + "t":
            continue
        if has_ancestor(element, W + "del", stop=paragraph):
            continue
        run = nearest_ancestor(element, W + "r", stop=paragraph)
        if run is None or run is paragraph or run_is_hidden(run):
            continue
        value = element.text or ""
        if not value:
            continue
        inside_field = any(state.separated for state in stack)
        inside_endnote = any(state.separated and state.is_endnote for state in stack)
        start = position
        end = start + len(value)
        text_parts.append(value)
        spans.append(TextSpan(start, end, element, run, run_is_superscript(run), inside_field, inside_endnote))
        position = end
    return "".join(text_parts), spans


def paragraph_visible_text(paragraph: etree._Element) -> str:
    return paragraph_text_spans(paragraph)[0]


def run_text_for_paragraph(run: etree._Element, paragraph: etree._Element) -> str:
    pieces: List[str] = []
    for t in run.iter(W + "t"):
        if belongs_to_paragraph(t, paragraph) and not has_ancestor(t, W + "del", stop=paragraph):
            pieces.append(t.text or "")
    return "".join(pieces)


def paragraph_run_spans(paragraph: etree._Element) -> List[RunSpan]:
    _, text_spans = paragraph_text_spans(paragraph)
    by_run: "OrderedDict[int, Tuple[etree._Element, int, int, List[str]]]" = OrderedDict()
    for span in text_spans:
        key = id(span.run)
        if key not in by_run:
            by_run[key] = (span.run, span.start, span.end, [span.text_node.text or ""])
        else:
            run, start, _, texts = by_run[key]
            texts.append(span.text_node.text or "")
            by_run[key] = (run, start, span.end, texts)
    return [RunSpan(start, end, run, "".join(texts)) for run, start, end, texts in by_run.values()]


def paragraph_has_word_numbering(paragraph: etree._Element) -> bool:
    return bool(paragraph.xpath("./w:pPr/w:numPr", namespaces=NSMAP))


def paragraph_container_key(paragraph: etree._Element) -> Tuple[str, int]:
    cell = nearest_ancestor(paragraph, W + "tc")
    if cell is not None:
        return ("cell", id(cell))
    body = nearest_ancestor(paragraph, W + "body")
    if body is not None:
        return ("body", id(body))
    note = paragraph.getparent()
    while note is not None and note.tag not in {W + "footnote", W + "endnote", W + "comment", W + "hdr", W + "ftr"}:
        note = note.getparent()
    return ((etree.QName(note).localname if note is not None else "other"), id(note) if note is not None else 0)


def find_reference_section(paragraphs: Sequence[etree._Element], manual: Mapping[str, Any]) -> ReferenceSection:
    manual_section = manual.get("reference_section") if isinstance(manual, Mapping) else None
    heading_index: Optional[int] = None
    if isinstance(manual_section, Mapping) and manual_section.get("heading_paragraph_index") is not None:
        heading_index = int(manual_section["heading_paragraph_index"])
        if heading_index < 0 or heading_index >= len(paragraphs):
            raise ConverterError("manual reference_section.heading_paragraph_index is outside the document.")
    else:
        for i, paragraph in enumerate(paragraphs):
            text = normalize_space(paragraph_visible_text(paragraph))
            if REF_HEADING_RE.match(text):
                heading_index = i
                break
    if heading_index is None:
        return ReferenceSection(found=False, wrap_reason="Reference heading not found")

    heading = paragraphs[heading_index]
    parent = heading.getparent()
    if parent is None:
        return ReferenceSection(found=True, heading_index=heading_index, wrap_reason="Reference heading has no container")
    paragraph_index_by_id = {id(paragraph): i for i, paragraph in enumerate(paragraphs)}
    siblings = list(parent)
    try:
        heading_sibling_index = siblings.index(heading)
    except ValueError:
        return ReferenceSection(found=True, heading_index=heading_index, wrap_reason="Reference heading is detached")

    indices: List[int] = []
    explicit_started = False
    last_explicit: Optional[int] = None
    blank_after_entry = False
    for child in siblings[heading_sibling_index + 1 :]:
        # A table/drawing/other block after a body-level reference list marks a
        # structural boundary. Nested paragraphs elsewhere in the body must not
        # be absorbed merely because .//w:p traversal encounters them later.
        if child.tag != W + "p":
            if indices:
                break
            continue
        paragraph_index = paragraph_index_by_id.get(id(child))
        if paragraph_index is None:
            continue
        text = normalize_space(paragraph_visible_text(child))
        if not text:
            if indices:
                blank_after_entry = True
            continue
        lowered = text.casefold().rstrip(":：")
        if lowered in {x.casefold() for x in STOP_HEADINGS}:
            break
        match = EXPLICIT_REF_RE.match(clean_reference_text(text))
        explicit_num = int(next(g for g in match.groups()[:4] if g is not None)) if match else None

        if not indices:
            indices.append(paragraph_index)
            explicit_started = explicit_num is not None
            last_explicit = explicit_num
            blank_after_entry = False
            continue
        if explicit_started:
            if explicit_num is not None:
                if last_explicit is not None and explicit_num != last_explicit + 1:
                    break
                indices.append(paragraph_index)
                last_explicit = explicit_num
                blank_after_entry = False
                continue
            if blank_after_entry:
                break
            # Allow an immediately adjacent continuation paragraph, but stop at
            # content that independently resembles a new bibliography entry.
            if looks_like_reference(text):
                break
            indices.append(paragraph_index)
            continue
        if blank_after_entry:
            break
        indices.append(paragraph_index)

    end_index = indices[-1] + 1 if indices else heading_index + 1
    safe = bool(indices) and all(paragraphs[i].getparent() is parent for i in indices)
    reason = "same immediate Word container" if safe else "reference entries cross Word containers or are empty"
    return ReferenceSection(
        found=True,
        heading_index=heading_index,
        start_index=(indices[0] if indices else heading_index + 1),
        end_index=(indices[-1] + 1 if indices else heading_index + 1),
        entry_paragraph_indices=indices,
        heading_text=paragraph_visible_text(paragraphs[heading_index]),
        safe_to_wrap=safe,
        wrap_reason=reason,
    )


def find_citation_start_index(
    paragraphs: Sequence[etree._Element], section: ReferenceSection, manual: Mapping[str, Any]
) -> int:
    manual_index = manual.get("citation_start_paragraph_index") if isinstance(manual, Mapping) else None
    if manual_index is not None:
        index = int(manual_index)
        if index < 0 or index >= len(paragraphs):
            raise ConverterError("manual citation_start_paragraph_index is outside the document.")
        return index
    stop = section.heading_index if section.heading_index is not None else len(paragraphs)
    reference_parent = paragraphs[section.heading_index].getparent() if section.heading_index is not None else None
    matches: List[Tuple[int, str]] = []
    for index, paragraph in enumerate(paragraphs[:stop]):
        if reference_parent is not None and paragraph.getparent() is not reference_parent:
            continue
        text = normalize_space(paragraph_visible_text(paragraph)).casefold().rstrip(":：")
        if text in MAIN_TEXT_HEADINGS:
            matches.append((index, text))
    if not matches:
        return 0
    # Abstract/summary begins the citable manuscript body. If absent, use the
    # earliest Introduction/Background heading.
    for index, text in matches:
        if text in {"abstract", "summary", "structured abstract", "초록", "요약"}:
            return index
    return matches[0][0]


def looks_like_reference(text: str) -> bool:
    if len(text) < 18:
        return False
    return bool(YEAR_RE.search(text) or DOI_RE.search(text) or PMID_RE.search(text) or len(text.split(".")) >= 3)


def parse_reference_paragraphs(
    paragraphs: Sequence[etree._Element], section: ReferenceSection, issues: List[Issue]
) -> List[ReferenceRecord]:
    if not section.found:
        return []
    refs: List[ReferenceRecord] = []
    current_num: Optional[int] = None
    current_parts: List[str] = []
    current_indices: List[int] = []
    next_implicit = 1
    explicit_seen = False
    implicit_seen = False

    def flush() -> None:
        nonlocal current_num, current_parts, current_indices
        if current_num is not None and current_parts:
            refs.append(parse_reference_text(current_num, clean_reference_text(" ".join(current_parts)), current_indices))
        current_num = None
        current_parts = []
        current_indices = []

    for i in section.entry_paragraph_indices:
        text = clean_reference_text(paragraph_visible_text(paragraphs[i]))
        if not text:
            continue
        match = EXPLICIT_REF_RE.match(text)
        if match:
            flush()
            explicit_seen = True
            current_num = int(next(g for g in match.groups()[:4] if g is not None))
            next_implicit = max(next_implicit, current_num + 1)
            current_parts = [match.group(5).strip()]
            current_indices = [i]
            continue
        if paragraph_has_word_numbering(paragraphs[i]):
            flush()
            implicit_seen = True
            current_num = next_implicit
            next_implicit += 1
            current_parts = [text]
            current_indices = [i]
            continue
        if current_num is None:
            implicit_seen = True
            current_num = next_implicit
            next_implicit += 1
            current_parts = [text]
            current_indices = [i]
        elif explicit_seen and not looks_like_reference(text):
            current_parts.append(text)
            current_indices.append(i)
        else:
            flush()
            implicit_seen = True
            current_num = next_implicit
            next_implicit += 1
            current_parts = [text]
            current_indices = [i]
    flush()

    nums = [ref.num for ref in refs]
    duplicates = sorted({n for n in nums if nums.count(n) > 1})
    for num in duplicates:
        issues.append(Issue("error", "duplicate-reference-number", f"Reference number {num} occurs more than once."))
    section.mode = "mixed" if explicit_seen and implicit_seen else ("explicit-numbered" if explicit_seen else "implicit/author-year")
    return refs


def parse_reference_text(num: int, raw_text: str, paragraph_indices: Optional[List[int]] = None) -> ReferenceRecord:
    record = ReferenceRecord(num=num, raw_text=raw_text, paragraph_indices=list(paragraph_indices or []))
    doi = DOI_RE.search(raw_text)
    if doi:
        record.doi = doi.group(1).rstrip(".,;)")
    pmid = PMID_RE.search(raw_text)
    if pmid:
        record.pmid = pmid.group(1)
    url = URL_RE.search(raw_text)
    if url:
        record.url = url.group(0).rstrip(".,;)")
    year_match = YEAR_RE.search(raw_text)
    if year_match:
        record.year = year_match.group(1)
        record.year_suffix = (year_match.group(2) or "").lower()

    work = raw_text
    work = re.sub(r"^\s*(?:\[\d+\]|\(\d+\)|\d+[.)])\s*", "", work)
    apa_year = re.search(r"\(\s*((?:18|19|20)\d{2})([a-z]?)\s*\)", work, re.I)
    if apa_year:
        author_text = work[: apa_year.start()].strip(" .;,")
        after = work[apa_year.end() :].lstrip(" .")
        record.authors = split_author_list(author_text)
        title_match = re.match(r"(.+?)(?:\.\s+|$)", after)
        if title_match:
            record.title = title_match.group(1).strip()
        rest = after[title_match.end() :] if title_match else ""
        journal_match = re.match(r"([^.;]+)", rest.strip())
        if journal_match:
            record.journal = journal_match.group(1).strip()
    else:
        # Protect common abbreviations weakly by splitting only at period + whitespace.
        parts = [p.strip(" .") for p in re.split(r"\.\s+(?=[A-ZÀ-ÖØ-Þ0-9가-힣])", work) if p.strip(" .")]
        if parts:
            record.authors = split_author_list(parts[0])
        if len(parts) >= 2:
            record.title = parts[1]
        if len(parts) >= 3:
            record.journal = parts[2]

    if year_match:
        after_year = raw_text[year_match.end() :]
        volume = re.search(r"[;,.]\s*([A-Za-z0-9]+)\s*(?:\(([^)]+)\))?\s*[:;,]\s*([A-Za-z0-9eE\-\u2013\u2014]+)", after_year)
        if volume:
            record.volume = volume.group(1) or ""
            record.issue = volume.group(2) or ""
            record.pages = normalize_dash(volume.group(3) or "")
    if re.search(r"\bIn\s*:", raw_text, re.I):
        record.ref_type = "book_section"
    elif not record.title and not record.year and not record.doi:
        record.ref_type = "generic"
    record.parsed = bool(record.title or record.year or record.doi or record.pmid or record.authors)
    if not record.title:
        record.title = raw_text
    return record


def parse_ris(path: Path, text: str) -> List[ReferenceRecord]:
    records: List[ReferenceRecord] = []
    current: Dict[str, List[str]] = defaultdict(list)
    for line in text.splitlines():
        match = re.match(r"^([A-Z0-9]{2})\s*-\s?(.*)$", line)
        if not match:
            continue
        tag, value = match.group(1), match.group(2).strip()
        if tag == "ER":
            if current:
                records.append(record_from_ris_fields(current, path.name, len(records) + 1))
            current = defaultdict(list)
        else:
            current[tag].append(value)
    if current:
        records.append(record_from_ris_fields(current, path.name, len(records) + 1))
    return records


def record_from_ris_fields(fields: Mapping[str, List[str]], source: str, fallback_num: int) -> ReferenceRecord:
    def first(*tags: str) -> str:
        for tag in tags:
            values = fields.get(tag) or []
            if values:
                return values[0]
        return ""

    year_match = YEAR_RE.search(first("PY", "Y1", "DA"))
    pages = first("SP")
    if first("EP"):
        pages = f"{pages}-{first('EP')}" if pages else first("EP")
    num_text = first("ID", "AN", "N1")
    num_match = re.search(r"\d+", num_text)
    record = ReferenceRecord(
        num=int(num_match.group(0)) if num_match else fallback_num,
        raw_text="",
        ref_type=ris_type(first("TY")),
        authors=list(fields.get("AU") or fields.get("A1") or []),
        title=first("TI", "T1"),
        journal=first("JO", "JF", "T2", "JA"),
        publisher=first("PB"),
        year=year_match.group(1) if year_match else "",
        volume=first("VL"),
        issue=first("IS"),
        pages=pages,
        doi=first("DO").replace("https://doi.org/", ""),
        pmid=extract_digits(first("AN", "M3")) if "PMID" in first("AN", "M3").upper() else "",
        url=first("UR"),
        record_number=num_text,
        source=source,
        parsed=True,
    )
    record.raw_text = format_reference_fallback(record)
    return record


def ris_type(value: str) -> str:
    value = value.upper()
    if value in {"BOOK", "EDBOOK"}:
        return "book"
    if value in {"CHAP"}:
        return "book_section"
    if value in {"THES"}:
        return "thesis"
    if value in {"CONF", "CPAPER"}:
        return "conference"
    return "journal_article"


def extract_digits(value: str) -> str:
    match = re.search(r"\d+", value or "")
    return match.group(0) if match else ""


def parse_enw(path: Path, text: str) -> List[ReferenceRecord]:
    records: List[ReferenceRecord] = []
    blocks = re.split(r"\n\s*\n", text.strip())
    for idx, block in enumerate(blocks, 1):
        fields: Dict[str, List[str]] = defaultdict(list)
        for line in block.splitlines():
            match = re.match(r"^%([0-9A-Z])\s+(.*)$", line)
            if match:
                fields[match.group(1)].append(match.group(2).strip())
        if not fields:
            continue
        def first(tag: str) -> str:
            return (fields.get(tag) or [""])[0]
        year_match = YEAR_RE.search(first("D"))
        num_text = first("M")
        record = ReferenceRecord(
            num=int(extract_digits(num_text) or idx),
            raw_text="",
            ref_type=endnote_type(first("0")),
            authors=list(fields.get("A") or []),
            title=first("T"),
            journal=first("J") or first("B"),
            publisher=first("I"),
            year=year_match.group(1) if year_match else "",
            volume=first("V"),
            issue=first("N"),
            pages=first("P"),
            doi=first("R").replace("DOI ", "").replace("https://doi.org/", ""),
            url=first("U"),
            record_number=num_text,
            source=path.name,
            parsed=True,
        )
        record.raw_text = format_reference_fallback(record)
        records.append(record)
    return records


def endnote_type(value: str) -> str:
    value = value.casefold()
    if "book section" in value or "book chapter" in value:
        return "book_section"
    if "book" in value:
        return "book"
    if "thesis" in value:
        return "thesis"
    if "conference" in value:
        return "conference"
    return "journal_article"


def parse_bibtex(path: Path, text: str) -> List[ReferenceRecord]:
    records: List[ReferenceRecord] = []
    entry_re = re.compile(r"@(\w+)\s*\{\s*([^,]+),", re.I)
    positions = list(entry_re.finditer(text))
    for idx, match in enumerate(positions):
        start = match.end()
        end = positions[idx + 1].start() if idx + 1 < len(positions) else len(text)
        block = text[start:end]
        fields: Dict[str, str] = {}
        for fm in re.finditer(
            r"(?is)([A-Za-z][\w-]*)\s*=\s*(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|([^,}\r\n]+))\s*,?",
            block,
        ):
            fields[fm.group(1).casefold()] = normalize_space(fm.group(2) or fm.group(3) or fm.group(4) or "")
        year_match = YEAR_RE.search(fields.get("year", ""))
        pages = normalize_dash(fields.get("pages", ""))
        record = ReferenceRecord(
            num=idx + 1,
            raw_text="",
            ref_type=bibtex_type(match.group(1)),
            authors=[normalize_space(a) for a in re.split(r"\s+and\s+", fields.get("author", ""), flags=re.I) if normalize_space(a)],
            title=fields.get("title", "").strip("{}"),
            journal=fields.get("journal", "") or fields.get("booktitle", ""),
            book_title=fields.get("booktitle", ""),
            publisher=fields.get("publisher", ""),
            year=year_match.group(1) if year_match else "",
            volume=fields.get("volume", ""),
            issue=fields.get("number", ""),
            pages=pages,
            doi=fields.get("doi", "").replace("https://doi.org/", ""),
            pmid=extract_digits(fields.get("pmid", "")),
            url=fields.get("url", ""),
            record_number=match.group(2).strip(),
            source=path.name,
            parsed=True,
        )
        record.raw_text = format_reference_fallback(record)
        records.append(record)
    return records


def bibtex_type(value: str) -> str:
    value = value.casefold()
    return {
        "book": "book", "inbook": "book_section", "incollection": "book_section",
        "phdthesis": "thesis", "mastersthesis": "thesis", "inproceedings": "conference",
        "proceedings": "conference",
    }.get(value, "journal_article")


def parse_json_metadata(path: Path, text: str) -> List[ReferenceRecord]:
    data = json.loads(text)
    if isinstance(data, Mapping):
        if isinstance(data.get("items"), list):
            items = data["items"]
        elif isinstance(data.get("references"), list):
            items = data["references"]
        elif isinstance(data.get("additional_references"), list):
            items = data["additional_references"]
        else:
            items = [data]
    elif isinstance(data, list):
        items = data
    else:
        return []
    records: List[ReferenceRecord] = []
    for idx, item in enumerate(items, 1):
        if not isinstance(item, Mapping):
            continue
        records.append(reference_from_mapping(item, idx, path.name))
    return records


def reference_from_mapping(item: Mapping[str, Any], fallback_num: int, source: str = "manual") -> ReferenceRecord:
    issued = item.get("issued")
    year = str(item.get("year") or "")
    if not year and isinstance(issued, Mapping):
        parts = issued.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            year = str(parts[0][0])
    authors: List[str] = []
    raw_authors = item.get("authors") or item.get("author") or []
    if isinstance(raw_authors, str):
        authors = split_author_list(raw_authors)
    elif isinstance(raw_authors, list):
        for author in raw_authors:
            if isinstance(author, str):
                authors.append(author)
            elif isinstance(author, Mapping):
                family = str(author.get("family") or author.get("last") or "").strip()
                given = str(author.get("given") or author.get("first") or "").strip()
                authors.append((family + (", " + given if given else "")).strip(" ,"))
    num_value = item.get("num") or item.get("number") or item.get("citation_number") or fallback_num
    try:
        num = int(num_value)
    except (TypeError, ValueError):
        num = fallback_num
    record = ReferenceRecord(
        num=num,
        raw_text=str(item.get("raw_text") or item.get("formatted") or ""),
        ref_type=str(item.get("ref_type") or item.get("type") or "journal_article").replace("article-journal", "journal_article"),
        authors=authors,
        title=str(item.get("title") or ""),
        journal=str(item.get("journal") or item.get("container-title") or item.get("secondary-title") or ""),
        book_title=str(item.get("book_title") or item.get("book-title") or ""),
        publisher=str(item.get("publisher") or ""),
        year=year,
        year_suffix=str(item.get("year_suffix") or ""),
        volume=str(item.get("volume") or ""),
        issue=str(item.get("issue") or item.get("number_issue") or ""),
        pages=str(item.get("pages") or item.get("page") or ""),
        doi=str(item.get("doi") or item.get("DOI") or "").replace("https://doi.org/", ""),
        pmid=str(item.get("pmid") or item.get("PMID") or ""),
        url=str(item.get("url") or item.get("URL") or ""),
        record_number=str(item.get("record_number") or item.get("id") or ""),
        source=source,
        parsed=True,
    )
    if not record.raw_text:
        record.raw_text = format_reference_fallback(record)
    return record


def parse_metadata_files(paths: Sequence[Path], issues: List[Issue]) -> List[ReferenceRecord]:
    records: List[ReferenceRecord] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="latin-1")
        suffix = path.suffix.casefold()
        try:
            if suffix in {".ris"}:
                parsed = parse_ris(path, text)
            elif suffix in {".enw", ".endnote"}:
                parsed = parse_enw(path, text)
            elif suffix in {".bib", ".bibtex"}:
                parsed = parse_bibtex(path, text)
            elif suffix in {".json", ".csljson"}:
                parsed = parse_json_metadata(path, text)
            else:
                issues.append(Issue("warning", "unsupported-metadata-format", f"Unsupported metadata file: {path}"))
                continue
            records.extend(parsed)
        except Exception as exc:
            issues.append(Issue("error", "metadata-parse-failed", f"Failed to parse {path}: {exc}"))
    return records


def format_reference_fallback(record: ReferenceRecord) -> str:
    pieces: List[str] = []
    if record.authors:
        pieces.append(", ".join(record.authors).rstrip(".") + ".")
    if record.title:
        pieces.append(record.title.rstrip(".") + ".")
    journal = record.journal or record.book_title
    if journal:
        pieces.append(journal.rstrip(".") + ".")
    tail = record.year
    if record.volume:
        tail += (";" if tail else "") + record.volume
        if record.issue:
            tail += f"({record.issue})"
    if record.pages:
        tail += (":" if tail else "") + record.pages
    if tail:
        pieces.append(tail.rstrip(".") + ".")
    if record.doi:
        pieces.append("doi:" + record.doi.rstrip(".") + ".")
    if record.pmid:
        pieces.append("PMID:" + record.pmid + ".")
    return " ".join(pieces) or record.title or f"Reference {record.num}"


def merge_external_metadata(
    references: List[ReferenceRecord], external: Sequence[ReferenceRecord], issues: List[Issue]
) -> None:
    for ref in references:
        scored: List[Tuple[float, ReferenceRecord, str]] = []
        for candidate in external:
            if ref.doi and candidate.doi and ref.doi.casefold() == candidate.doi.casefold():
                scored.append((1.0, candidate, "DOI"))
                continue
            if ref.pmid and candidate.pmid and ref.pmid == candidate.pmid:
                scored.append((1.0, candidate, "PMID"))
                continue
            title_score = title_similarity(ref.title, candidate.title)
            author_year = (
                ref.year and candidate.year and ref.year == candidate.year
                and normalize_name(ref.first_author) and normalize_name(ref.first_author) == normalize_name(candidate.first_author)
            )
            score = title_score + (0.18 if author_year else 0.0)
            if score >= 0.68:
                scored.append((score, candidate, "title/author/year"))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            continue
        if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05:
            issues.append(Issue(
                "warning", "ambiguous-external-metadata",
                f"Reference {ref.num} has multiple similarly plausible external metadata matches; no automatic merge was made."
            ))
            continue
        ref.merge_missing(scored[0][1])


def load_manual_mapping(path: Optional[Path], input_sha256: str, ignore_hash: bool = False) -> Dict[str, Any]:
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, Mapping) and isinstance(data.get("manual_mapping_template"), Mapping):
        mapping = dict(data["manual_mapping_template"])
    elif isinstance(data, Mapping):
        mapping = dict(data)
    else:
        raise ConverterError("Manual mapping JSON must contain an object.")
    expected = str(mapping.get("document_sha256") or "")
    if expected and expected != input_sha256 and not ignore_hash:
        raise ConverterError(
            "Manual mapping document_sha256 does not match the input DOCX. "
            "Use the report generated from this exact document or pass --ignore-mapping-hash deliberately."
        )
    return mapping


def apply_reference_mapping(
    references: List[ReferenceRecord], manual: Mapping[str, Any], issues: List[Issue]
) -> List[ReferenceRecord]:
    by_num = {ref.num: ref for ref in references}
    additional = manual.get("additional_references") or manual.get("references") or []
    if isinstance(additional, list):
        for idx, item in enumerate(additional, 1):
            if not isinstance(item, Mapping):
                continue
            record = reference_from_mapping(item, idx, "manual")
            if record.num in by_num:
                by_num[record.num].merge_missing(record)
                # Explicit manual values should win when nonempty.
                for field_name, value in item.items():
                    normalized = field_name.replace("-", "_")
                    if hasattr(by_num[record.num], normalized) and value not in (None, "", []):
                        setattr(by_num[record.num], normalized, getattr(record, normalized))
            else:
                references.append(record)
                by_num[record.num] = record
    overrides = manual.get("reference_overrides") or {}
    if isinstance(overrides, Mapping):
        for key, item in overrides.items():
            if not isinstance(item, Mapping):
                continue
            try:
                num = int(key)
            except (TypeError, ValueError):
                issues.append(Issue("warning", "bad-reference-override-key", f"Invalid reference override key: {key}"))
                continue
            record = reference_from_mapping({**item, "num": num}, num, "manual-override")
            if num not in by_num:
                references.append(record)
                by_num[num] = record
            else:
                target = by_num[num]
                for field_name in dataclasses.asdict(record):
                    if field_name in {"num", "paragraph_indices"}:
                        continue
                    value = getattr(record, field_name)
                    if value not in (None, "", [], False):
                        setattr(target, field_name, copy.deepcopy(value))
                target.parsed = True
    references.sort(key=lambda ref: ref.num)
    return references


def expand_numeric_sequence(raw: str) -> List[int]:
    raw = normalize_dash(raw)
    raw = raw.replace("；", ";").replace("，", ",").replace(";", ",")
    numbers: List[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = [x.strip() for x in part.split("-", 1)]
            if left.isdigit() and right.isdigit():
                a, b = int(left), int(right)
                if a <= b and b - a <= 500:
                    numbers.extend(range(a, b + 1))
                else:
                    numbers.extend([a, b])
        elif part.isdigit():
            numbers.append(int(part))
    out: List[int] = []
    seen: set[int] = set()
    for number in numbers:
        if number not in seen:
            out.append(number)
            seen.add(number)
    return out


def citation_id(part: str, paragraph_index: int, start: int, end: int, text: str) -> str:
    digest = hashlib.sha1(f"{part}|{paragraph_index}|{start}|{end}|{text}".encode("utf-8")).hexdigest()[:14]
    return "cite-" + digest


def overlaps_field(spans: Sequence[TextSpan], start: int, end: int) -> Tuple[bool, bool]:
    inside_field = False
    inside_endnote = False
    for span in spans:
        if span.end <= start or span.start >= end:
            continue
        inside_field = inside_field or span.inside_field
        inside_endnote = inside_endnote or span.inside_endnote
    return inside_field, inside_endnote


def chars_are_superscript(spans: Sequence[TextSpan], start: int, end: int, text: str) -> bool:
    for pos in range(start, end):
        char = text[pos]
        if char.isspace() or char in ",;-–—":
            continue
        span = next((s for s in spans if s.start <= pos < s.end), None)
        if span is None or not span.superscript:
            return False
    return True


def split_range_by_immediate_container(
    spans: Sequence[TextSpan], start: int, end: int
) -> List[Tuple[int, int]]:
    """Split a flattened range where adjacent runs belong to different wrappers."""
    groups: List[Tuple[int, int, Optional[etree._Element]]] = []
    for span in spans:
        overlap_start = max(start, span.start)
        overlap_end = min(end, span.end)
        if overlap_start >= overlap_end:
            continue
        parent = span.run.getparent()
        if groups and groups[-1][2] is parent and groups[-1][1] == overlap_start:
            groups[-1] = (groups[-1][0], overlap_end, parent)
        else:
            groups.append((overlap_start, overlap_end, parent))
    return [(group_start, group_end) for group_start, group_end, _parent in groups]


def blocked_superscript_context(text: str, start: int, end: int) -> bool:
    left = text[max(0, start - 16) : start]
    right = text[end : min(len(text), end + 8)]
    prefix_match = re.search(r"([A-Za-z]{1,5})$", left)
    prefix = prefix_match.group(1) if prefix_match else ""
    upper = prefix.upper()
    if upper in {x.upper() for x in AIR_POLLUTANT_PREFIXES}:
        return True
    if prefix in ELEMENT_SYMBOLS:
        return True
    if len(prefix) == 1 and prefix in ICD10_PREFIXES and (not right or re.match(r"^[\s,.;:)\]-]", right)):
        return True
    if re.search(r"(?:10|[xX×*])$", left.rstrip()):
        return True
    if re.search(r"\d[.·]$", left):
        return True
    if right.lstrip().startswith((".", "·")) and re.match(r"^[.·]\d", right.lstrip()):
        return True
    return False


def references_by_author_year(references: Sequence[ReferenceRecord]) -> Dict[Tuple[str, str], List[ReferenceRecord]]:
    index: Dict[Tuple[str, str], List[ReferenceRecord]] = defaultdict(list)
    for ref in references:
        if ref.year and ref.first_author:
            index[(normalize_name(ref.first_author), ref.year)].append(ref)
    return index


def parse_author_year_groups(text: str) -> List[Tuple[str, str, str]]:
    groups: List[Tuple[str, str, str]] = []
    for chunk in re.split(r"\s*;\s*", text):
        year_matches = list(YEAR_RE.finditer(chunk))
        if not year_matches:
            continue
        first_year = year_matches[0]
        author_text = chunk[: first_year.start()].strip(" ,;()（），")
        if not author_text and groups:
            author_text = groups[-1][0]
        for ym in year_matches:
            groups.append((author_text, ym.group(1), (ym.group(2) or "").lower()))
    return groups


def match_author_year(
    author_text: str,
    year: str,
    suffix: str,
    index: Mapping[Tuple[str, str], List[ReferenceRecord]],
    references: Sequence[ReferenceRecord],
) -> Tuple[List[int], str]:
    author_norm = normalize_name(author_text)
    candidates: List[ReferenceRecord] = []
    if author_norm:
        exact = index.get((author_norm, year), [])
        candidates.extend(exact)
        if not candidates:
            for (name, y), refs in index.items():
                if y == year and (name.startswith(author_norm) or author_norm.startswith(name)):
                    candidates.extend(refs)
    if not candidates:
        # Weak fallback: raw reference text contains author token and year.
        for ref in references:
            if ref.year == year and author_norm and author_norm in normalize_name(ref.raw_text[:120]):
                candidates.append(ref)
    unique = {ref.num: ref for ref in candidates}
    candidates = list(unique.values())
    if suffix:
        with_suffix = [ref for ref in candidates if ref.year_suffix == suffix]
        if with_suffix:
            candidates = with_suffix
    if len(candidates) == 1:
        return [candidates[0].num], ""
    if not candidates:
        return [], f"No reference matched author/year '{author_text}, {year}{suffix}'."
    return [], f"Author/year '{author_text}, {year}{suffix}' matched multiple references: {[r.num for r in candidates]}."


def add_candidate(
    candidates: List[CitationCandidate],
    part: str,
    paragraph_index: int,
    start: int,
    end: int,
    text: str,
    style: str,
    refs: List[int],
    reason: str,
) -> None:
    status = "mapped" if refs and not reason else "unresolved"
    candidates.append(CitationCandidate(
        citation_id(part, paragraph_index, start, end, text),
        part, paragraph_index, start, end, text, style, refs, status, reason,
    ))


def detect_citations_in_paragraph(
    part: str,
    paragraph_index: int,
    paragraph: etree._Element,
    references: Sequence[ReferenceRecord],
) -> List[CitationCandidate]:
    text, spans = paragraph_text_spans(paragraph)
    if not text:
        return []
    ref_by_num = {ref.num: ref for ref in references}
    author_index = references_by_author_year(references)
    found: List[CitationCandidate] = []

    def numeric_from_match(match: re.Match[str], style: str) -> None:
        inner = next((g for g in match.groups() if g is not None), "")
        numbers = expand_numeric_sequence(inner)
        unknown = [n for n in numbers if n not in ref_by_num]
        reason = f"Reference number(s) not found: {unknown}." if unknown else ""
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0), style,
                      [] if unknown else numbers, reason)

    for match in NUM_BRACKET_RE.finditer(text):
        numeric_from_match(match, "numeric-bracket")
    for match in NUM_PAREN_RE.finditer(text):
        inner = next((g for g in match.groups() if g is not None), "")
        numbers = expand_numeric_sequence(inner)
        # Avoid ordinary years such as (2020) unless reference 2020 exists.
        if len(numbers) == 1 and 1800 <= numbers[0] <= 2099 and numbers[0] not in ref_by_num:
            continue
        numeric_from_match(match, "numeric-parenthesis")

    for match in TEMP_CITATION_RE.finditer(text):
        body, record_num = match.group(1), match.group(2)
        refs: List[int] = []
        reason = ""
        if record_num and int(record_num) in ref_by_num:
            refs = [int(record_num)]
        else:
            groups = parse_author_year_groups(body)
            for author, year, suffix in groups:
                matched, error = match_author_year(author, year, suffix, author_index, references)
                if error:
                    reason = error
                    refs = []
                    break
                refs.extend(matched)
            if not groups:
                reason = "Temporary citation did not contain a usable year/record number."
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0),
                      "endnote-temporary", list(dict.fromkeys(refs)), reason)

    for match in AUTHOR_YEAR_PAREN_RE.finditer(text):
        # Do not duplicate a numeric parenthesis.
        if re.fullmatch(NUM_INNER, match.group(1) or ""):
            continue
        body = match.group(1)
        if not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ가-힣]", body):
            continue
        groups = parse_author_year_groups(body)
        if not groups:
            continue
        refs: List[int] = []
        reason = ""
        for author, year, suffix in groups:
            matched, error = match_author_year(author, year, suffix, author_index, references)
            if error:
                reason = error
                refs = []
                break
            refs.extend(matched)
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0),
                      "author-year-parenthetical", list(dict.fromkeys(refs)), reason)

    for match in NARRATIVE_RE.finditer(text):
        author, year_full = match.group(1), match.group(2)
        ym = YEAR_RE.search(year_full)
        if not ym:
            continue
        refs, reason = match_author_year(author, ym.group(1), (ym.group(2) or "").lower(), author_index, references)
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0),
                      "author-year-narrative", refs, reason)

    # Lancet-style manuscripts sometimes contain citation numbers that lost
    # superscript formatting during editing (for example, "diagnosis.16").
    # Only accept these ambiguous bare numbers when every number exists in the
    # parsed reference list and the local context is not a protected biomedical
    # code, pollutant metric, isotope, decimal, or exponent.
    for match in PLAIN_CITE_RE.finditer(text):
        if blocked_superscript_context(text, match.start(), match.end()):
            continue
        numbers = expand_numeric_sequence(match.group(1))
        if not numbers or any(number not in ref_by_num for number in numbers):
            continue
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0),
                      "numeric-plain", numbers, "")

    for match in SUPER_NUM_RE.finditer(text):
        if not chars_are_superscript(spans, match.start(), match.end(), text):
            continue
        if blocked_superscript_context(text, match.start(), match.end()):
            continue
        container_ranges = split_range_by_immediate_container(spans, match.start(), match.end())
        if len(container_ranges) > 1:
            fragments = [text[start:end] for start, end in container_ranges]
            if all(re.fullmatch(NUM_INNER, fragment) for fragment in fragments):
                for (start, end), fragment in zip(container_ranges, fragments):
                    numbers = expand_numeric_sequence(fragment)
                    unknown = [number for number in numbers if number not in ref_by_num]
                    reason = f"Reference number(s) not found: {unknown}." if unknown else ""
                    add_candidate(
                        found, part, paragraph_index, start, end, fragment,
                        "numeric-superscript", [] if unknown else numbers, reason,
                    )
                continue
        numbers = expand_numeric_sequence(match.group(1))
        unknown = [n for n in numbers if n not in ref_by_num]
        reason = f"Reference number(s) not found: {unknown}." if unknown else ""
        add_candidate(found, part, paragraph_index, match.start(), match.end(), match.group(0),
                      "numeric-superscript", [] if unknown else numbers, reason)

    # Existing Word/EndNote fields are never nested or replaced.
    for candidate in found:
        inside_field, inside_endnote = overlaps_field(spans, candidate.start, candidate.end)
        if inside_endnote:
            candidate.status = "already-fielded"
            candidate.reason = "Citation is already inside an EndNote field."
            candidate.reference_numbers = []
        elif inside_field:
            candidate.status = "unresolved"
            candidate.reason = "Citation overlaps an existing non-EndNote Word field; manual review is required."
            candidate.reference_numbers = []

    priority = {
        "endnote-temporary": 0,
        "numeric-bracket": 1,
        "numeric-parenthesis": 1,
        "author-year-parenthetical": 2,
        "author-year-narrative": 3,
        "numeric-superscript": 4,
        "numeric-plain": 5,
    }
    selected: List[CitationCandidate] = []
    for candidate in sorted(found, key=lambda c: (c.start, priority.get(c.style, 99), -(c.end - c.start))):
        if any(not (candidate.end <= existing.start or candidate.start >= existing.end) for existing in selected):
            continue
        selected.append(candidate)
    return sorted(selected, key=lambda c: c.start)


def citation_style_family(candidate: CitationCandidate) -> str:
    if candidate.style in {"numeric-superscript", "numeric-plain"}:
        return "lancet"
    if candidate.style in {"numeric-bracket", "numeric-parenthesis"}:
        return "numeric"
    if candidate.style in {"author-year-parenthetical", "author-year-narrative"}:
        return "author-year"
    if candidate.style == "endnote-temporary":
        return "temporary"
    return "manual"


def select_citation_style(
    candidates: Sequence[CitationCandidate], requested: str
) -> Tuple[str, List[CitationCandidate]]:
    if requested == "all":
        return requested, list(candidates)
    effective = requested
    if requested == "auto":
        families = ("lancet", "numeric", "author-year", "temporary")
        mapped_counts = {
            family: sum(
                1 for candidate in candidates
                if citation_style_family(candidate) == family and candidate.status == "mapped"
            )
            for family in families
        }
        if max(mapped_counts.values(), default=0) > 0:
            effective = max(families, key=lambda family: mapped_counts[family])
        else:
            total_counts = {
                family: sum(1 for candidate in candidates if citation_style_family(candidate) == family)
                for family in families
            }
            effective = max(families, key=lambda family: total_counts[family]) if any(total_counts.values()) else "all"
    selected = [
        candidate for candidate in candidates
        if citation_style_family(candidate) == effective
        or candidate.manually_added
        or candidate.status == "already-fielded"
    ]
    return effective, selected


def apply_manual_citation_mappings(
    candidates: List[CitationCandidate],
    manual: Mapping[str, Any],
    part_paragraphs: Mapping[str, Sequence[etree._Element]],
    references: Sequence[ReferenceRecord],
    issues: List[Issue],
) -> List[CitationCandidate]:
    by_id = {candidate.candidate_id: candidate for candidate in candidates}
    ref_nums = {ref.num for ref in references}
    mappings = manual.get("citation_mappings") or []
    if not isinstance(mappings, list):
        return candidates
    for entry in mappings:
        if not isinstance(entry, Mapping):
            continue
        action = str(entry.get("action") or "map").casefold()
        target: Optional[CitationCandidate] = None
        candidate_key = str(entry.get("candidate_id") or "")
        if candidate_key:
            target = by_id.get(candidate_key)
        if target is None and entry.get("part") is not None and entry.get("paragraph_index") is not None:
            part = str(entry["part"])
            paragraph_index = int(entry["paragraph_index"])
            for candidate in candidates:
                if candidate.part == part and candidate.paragraph_index == paragraph_index:
                    if entry.get("start") is not None and candidate.start != int(entry["start"]):
                        continue
                    if entry.get("text") and candidate.text != str(entry["text"]):
                        continue
                    target = candidate
                    break
            if target is None and entry.get("start") is not None and entry.get("end") is not None:
                paragraphs = part_paragraphs.get(part)
                if paragraphs is None or paragraph_index < 0 or paragraph_index >= len(paragraphs):
                    issues.append(Issue("error", "manual-citation-location-invalid", f"Invalid manual citation location: {part} paragraph {paragraph_index}"))
                    continue
                paragraph_text = paragraph_visible_text(paragraphs[paragraph_index])
                start, end = int(entry["start"]), int(entry["end"])
                if start < 0 or end <= start or end > len(paragraph_text):
                    issues.append(Issue("error", "manual-citation-range-invalid", f"Invalid range {start}:{end} in {part} paragraph {paragraph_index}"))
                    continue
                selected_text = paragraph_text[start:end]
                expected_text = str(entry.get("text") or selected_text)
                if expected_text != selected_text:
                    issues.append(Issue("error", "manual-citation-text-mismatch", f"Manual range text mismatch in {part} paragraph {paragraph_index}"))
                    continue
                target = CitationCandidate(
                    citation_id(part, paragraph_index, start, end, selected_text),
                    part, paragraph_index, start, end, selected_text,
                    str(entry.get("style") or "manual-range"), [], "unresolved", "", True,
                )
                candidates.append(target)
                by_id[target.candidate_id] = target
        if target is None:
            issues.append(Issue("warning", "manual-citation-not-found", f"Could not locate manual citation mapping: {entry}"))
            continue
        if action in {"ignore", "skip"}:
            target.status = "ignored"
            target.reason = str(entry.get("reason") or "Ignored by manual mapping.")
            target.reference_numbers = []
            continue
        raw_nums = entry.get("reference_numbers") or entry.get("references") or []
        if isinstance(raw_nums, (int, str)):
            raw_nums = [raw_nums]
        nums: List[int] = []
        for value in raw_nums:
            try:
                nums.append(int(value))
            except (TypeError, ValueError):
                pass
        unknown = [num for num in nums if num not in ref_nums]
        if not nums or unknown:
            target.status = "unresolved"
            target.reason = "Manual mapping has no valid reference numbers." if not nums else f"Manual mapping references unknown numbers: {unknown}."
            target.reference_numbers = []
        else:
            target.status = "mapped"
            target.reason = "Mapped explicitly by manual JSON."
            target.reference_numbers = list(dict.fromkeys(nums))
            target.manually_added = True
    return sorted(candidates, key=lambda c: (c.part, c.paragraph_index, c.start, c.end))


def xml_text(value: str) -> str:
    return value or ""


def endnote_ref_type(record: ReferenceRecord) -> Tuple[str, str]:
    mapping = {
        "journal_article": ("Journal Article", "17"),
        "article-journal": ("Journal Article", "17"),
        "book": ("Book", "6"),
        "book_section": ("Book Section", "5"),
        "thesis": ("Thesis", "32"),
        "conference": ("Conference Proceedings", "10"),
        "generic": ("Unpublished Work", "39"),
    }
    return mapping.get(record.ref_type, ("Journal Article", "17"))


def append_text_element(parent: etree._Element, tag: str, value: str) -> Optional[etree._Element]:
    if not value:
        return None
    element = etree.SubElement(parent, tag)
    element.text = xml_text(value)
    return element


def build_record_element(record: ReferenceRecord) -> etree._Element:
    ref_name, ref_code = endnote_ref_type(record)
    root = etree.Element("record")
    append_text_element(root, "rec-number", record.record_number or str(record.num))
    foreign = etree.SubElement(root, "foreign-keys")
    key = etree.SubElement(foreign, "key", app="EN", **{"db-id": hashlib.sha1((record.doi or record.title or str(record.num)).encode("utf-8")).hexdigest()[:32]})
    key.text = record.record_number or str(record.num)
    ref_type = etree.SubElement(root, "ref-type", name=ref_name)
    ref_type.text = ref_code
    if record.authors:
        contributors = etree.SubElement(root, "contributors")
        authors = etree.SubElement(contributors, "authors")
        for author in record.authors:
            append_text_element(authors, "author", author)
    titles = etree.SubElement(root, "titles")
    append_text_element(titles, "title", record.title or record.raw_text)
    journal = record.journal or record.book_title
    append_text_element(titles, "secondary-title", journal)
    if record.book_title:
        append_text_element(titles, "book-title", record.book_title)
    if journal:
        periodical = etree.SubElement(root, "periodical")
        append_text_element(periodical, "full-title", journal)
    append_text_element(root, "pages", record.pages)
    append_text_element(root, "volume", record.volume)
    append_text_element(root, "number", record.issue)
    if record.year:
        dates = etree.SubElement(root, "dates")
        append_text_element(dates, "year", record.year + record.year_suffix)
    append_text_element(root, "publisher", record.publisher)
    if record.doi:
        append_text_element(root, "electronic-resource-num", record.doi)
    if record.pmid:
        append_text_element(root, "accession-num", "PMID:" + record.pmid)
    if record.url:
        urls = etree.SubElement(root, "urls")
        related = etree.SubElement(urls, "related-urls")
        append_text_element(related, "url", record.url)
    if record.raw_text:
        append_text_element(root, "notes", record.raw_text)
        append_text_element(root, "custom2", "OriginalReference: " + record.raw_text)
    return root


def build_endnote_xml(display: str, refs: Sequence[ReferenceRecord]) -> bytes:
    root = etree.Element("EndNote")
    for record in refs:
        cite = etree.SubElement(root, "Cite")
        if record.first_author:
            append_text_element(cite, "Author", record.first_author)
        if record.year:
            append_text_element(cite, "Year", record.year + record.year_suffix)
        append_text_element(cite, "RecNum", record.record_number or str(record.num))
        append_text_element(cite, "DisplayText", display)
        cite.append(build_record_element(record))
    return etree.tostring(root, encoding="UTF-8", xml_declaration=False)


def encode_fld_data(xml_bytes: bytes) -> str:
    encoded = base64.b64encode(xml_bytes).decode("ascii")
    return "\n".join(textwrap.wrap(encoded, 76))


def clone_control_rpr(source_run: Optional[etree._Element]) -> etree._Element:
    if source_run is not None:
        original = source_run.find(W + "rPr")
        rpr = copy.deepcopy(original) if original is not None else etree.Element(W + "rPr")
    else:
        rpr = etree.Element(W + "rPr")
    if rpr.find(W + "noProof") is None:
        rpr.append(etree.Element(W + "noProof"))
    return rpr


def make_control_run(kind: str, value: str = "", rpr: Optional[etree._Element] = None, fld_data: str = "") -> etree._Element:
    run = etree.Element(W + "r")
    if rpr is not None:
        run.append(copy.deepcopy(rpr))
    if kind == "fldChar":
        fld = etree.SubElement(run, W + "fldChar", {W + "fldCharType": value})
        if value == "begin":
            fld.set(W + "dirty", "true")
        if fld_data:
            data = etree.SubElement(fld, W + "fldData")
            data.set(XML + "space", "preserve")
            data.text = fld_data
    elif kind == "instrText":
        instr = etree.SubElement(run, W + "instrText")
        instr.set(XML + "space", "preserve")
        instr.text = value
    else:
        raise ValueError(kind)
    return run


def citation_prefix_runs(fld_data: str, source_run: Optional[etree._Element]) -> List[etree._Element]:
    rpr = clone_control_rpr(source_run)
    return [
        make_control_run("fldChar", "begin", rpr),
        make_control_run("instrText", " ADDIN EN.CITE ", rpr),
        make_control_run("fldChar", "begin", rpr, fld_data),
        make_control_run("instrText", " ADDIN EN.CITE.DATA ", rpr),
        make_control_run("fldChar", "end", rpr),
        make_control_run("fldChar", "separate", rpr),
    ]


def citation_end_run(source_run: Optional[etree._Element]) -> etree._Element:
    return make_control_run("fldChar", "end", clone_control_rpr(source_run))


def split_run(run: etree._Element, paragraph: etree._Element, offsets: Sequence[int]) -> List[etree._Element]:
    text = run_text_for_paragraph(run, paragraph)
    cuts = sorted({int(offset) for offset in offsets if 0 < int(offset) < len(text)})
    if not cuts:
        return [run]
    allowed = {W + "rPr", W + "t"}
    complex_children = [child for child in run if child.tag not in allowed]
    if complex_children:
        tags = [etree.QName(child).localname for child in complex_children]
        raise UnsafeEditError(f"Cannot split a run containing non-text elements: {tags}")
    parent = run.getparent()
    if parent is None:
        raise UnsafeEditError("Citation run has no parent.")
    intervals = [0] + cuts + [len(text)]
    fragments: List[etree._Element] = []
    original_rpr = run.find(W + "rPr")
    for left, right in zip(intervals, intervals[1:]):
        fragment_text = text[left:right]
        if not fragment_text:
            continue
        fragment = etree.Element(W + "r", attrib=dict(run.attrib))
        if original_rpr is not None:
            fragment.append(copy.deepcopy(original_rpr))
        t = etree.SubElement(fragment, W + "t")
        if fragment_text.startswith(" ") or fragment_text.endswith(" "):
            t.set(XML + "space", "preserve")
        t.text = fragment_text
        fragments.append(fragment)
    index = parent.index(run)
    parent.remove(run)
    for fragment in reversed(fragments):
        parent.insert(index, fragment)
    return fragments


def isolate_range_runs(paragraph: etree._Element, start: int, end: int) -> List[etree._Element]:
    if end <= start:
        raise UnsafeEditError("Empty citation range.")
    run_spans = paragraph_run_spans(paragraph)
    overlapping = [span for span in run_spans if span.end > start and span.start < end]
    if not overlapping:
        raise UnsafeEditError("Citation range does not overlap visible text runs.")
    # Split from right to left so tree locations remain stable. Text offsets remain unchanged.
    for span in reversed(overlapping):
        local_start = max(0, start - span.start)
        local_end = min(len(span.text), end - span.start)
        split_run(span.run, paragraph, [local_start, local_end])
    result: List[etree._Element] = []
    for span in paragraph_run_spans(paragraph):
        if span.start >= start and span.end <= end and span.end > span.start:
            result.append(span.run)
        elif span.end > start and span.start < end:
            raise UnsafeEditError("Citation boundary could not be isolated exactly at run level.")
    if not result:
        raise UnsafeEditError("No isolated citation result runs were produced.")
    actual = "".join(run_text_for_paragraph(run, paragraph) for run in result)
    paragraph_text = paragraph_visible_text(paragraph)
    if actual != paragraph_text[start:end]:
        raise UnsafeEditError(f"Isolated text mismatch: expected {paragraph_text[start:end]!r}, got {actual!r}")
    return result


def wrap_range_with_endnote_field(
    paragraph: etree._Element,
    start: int,
    end: int,
    display: str,
    records: Sequence[ReferenceRecord],
) -> None:
    result_runs = isolate_range_runs(paragraph, start, end)
    first_run, last_run = result_runs[0], result_runs[-1]
    first_parent = first_run.getparent()
    if first_parent is None or any(run.getparent() is not first_parent for run in result_runs):
        raise UnsafeEditError(
            "Citation crosses a hyperlink, structured-document, revision, or other run-container boundary."
        )
    fld_data = encode_fld_data(build_endnote_xml(display, records))
    last_parent = last_run.getparent()
    if first_parent is None or last_parent is None:
        raise UnsafeEditError("Citation result run is detached from the document tree.")
    first_index = first_parent.index(first_run)
    prefix = citation_prefix_runs(fld_data, first_run)
    for run in reversed(prefix):
        first_parent.insert(first_index, run)
    # Obtain index after prefix insertion; this also handles first_parent == last_parent.
    last_index = last_parent.index(last_run)
    last_parent.insert(last_index + 1, citation_end_run(last_run))


def paragraph_style_signature(paragraph: etree._Element) -> List[str]:
    text, spans = paragraph_text_spans(paragraph)
    signatures = [""] * len(text)
    for span in spans:
        rpr = span.run.find(W + "rPr")
        signature = etree.tostring(rpr, encoding="unicode") if rpr is not None else ""
        for pos in range(span.start, span.end):
            signatures[pos] = signature
    return signatures


def capture_visible_state(part_paragraphs: Mapping[str, Sequence[etree._Element]]) -> Dict[str, List[Dict[str, Any]]]:
    state: Dict[str, List[Dict[str, Any]]] = {}
    for part, paragraphs in part_paragraphs.items():
        state[part] = [
            {"text": paragraph_visible_text(paragraph), "style_signature": paragraph_style_signature(paragraph)}
            for paragraph in paragraphs
        ]
    return state


def compare_visible_state(
    before: Mapping[str, Sequence[Mapping[str, Any]]],
    part_roots: Mapping[str, etree._Element],
) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    for part, items in before.items():
        current_paragraphs = paragraphs_in_root(part_roots[part])
        if len(current_paragraphs) != len(items):
            errors.append(f"{part}: paragraph count changed from {len(items)} to {len(current_paragraphs)}")
            continue
        for idx, (expected, paragraph) in enumerate(zip(items, current_paragraphs)):
            text = paragraph_visible_text(paragraph)
            if text != expected["text"]:
                errors.append(f"{part} paragraph {idx}: visible text changed")
            signature = paragraph_style_signature(paragraph)
            if signature != expected["style_signature"]:
                errors.append(f"{part} paragraph {idx}: character run properties changed")
    return not errors, errors


def field_instructions(root: etree._Element) -> List[str]:
    return [normalize_space(x.text or "") for x in root.xpath(".//w:instrText", namespaces=NSMAP)]


def root_has_reflist(root: etree._Element) -> bool:
    return any("ADDIN EN.REFLIST" in instr.upper() for instr in field_instructions(root))


def insert_reflist_wrapper(paragraphs: Sequence[etree._Element], section: ReferenceSection) -> None:
    if not section.safe_to_wrap or not section.entry_paragraph_indices:
        raise UnsafeEditError(section.wrap_reason or "Reference section cannot be wrapped safely.")
    first_p = paragraphs[section.entry_paragraph_indices[0]]
    last_p = paragraphs[section.entry_paragraph_indices[-1]]
    first_runs = [run for run in first_p.xpath(".//w:r", namespaces=NSMAP) if belongs_to_paragraph(run, first_p)]
    last_runs = [run for run in last_p.xpath(".//w:r", namespaces=NSMAP) if belongs_to_paragraph(run, last_p)]
    first_run = first_runs[0] if first_runs else etree.SubElement(first_p, W + "r")
    last_run = last_runs[-1] if last_runs else etree.SubElement(last_p, W + "r")
    first_parent = first_run.getparent()
    last_parent = last_run.getparent()
    if first_parent is None or last_parent is None:
        raise UnsafeEditError("Reference paragraph has no run container.")
    rpr = clone_control_rpr(first_run)
    prefix = [
        make_control_run("fldChar", "begin", rpr),
        make_control_run("instrText", " ADDIN EN.REFLIST ", rpr),
        make_control_run("fldChar", "separate", rpr),
    ]
    index = first_parent.index(first_run)
    for run in reversed(prefix):
        first_parent.insert(index, run)
    last_parent.insert(last_parent.index(last_run) + 1, make_control_run("fldChar", "end", clone_control_rpr(last_run)))


def validate_field_structure(root: etree._Element, part: str) -> Dict[str, Any]:
    stack: List[Dict[str, Any]] = []
    errors: List[str] = []
    decoded = 0
    cite_fields = 0
    cite_data_fields = 0
    reflist_fields = 0
    for element in root.iter():
        if element.tag == W + "fldChar":
            field_type = element.get(W + "fldCharType") or element.get("fldCharType")
            if field_type == "begin":
                data_el = element.find(W + "fldData")
                data_text = (data_el.text or "") if data_el is not None else ""
                stack.append({"instr": "", "separated": False, "data": data_text, "nested_data": False})
                if data_text:
                    try:
                        raw = base64.b64decode("".join(data_text.split()), validate=True)
                        if b"<!DOCTYPE" in raw.upper():
                            raise ValueError("DOCTYPE is not allowed in w:fldData")
                        xml_root = etree.fromstring(
                            raw,
                            etree.XMLParser(
                                recover=False,
                                resolve_entities=False,
                                no_network=True,
                                huge_tree=False,
                            ),
                        )
                        if xml_root.tag != "EndNote":
                            errors.append(f"{part}: w:fldData root is not EndNote")
                        elif not xml_root.xpath("./Cite/record"):
                            errors.append(f"{part}: EndNote field data has no Cite/record")
                        decoded += 1
                    except Exception as exc:
                        errors.append(f"{part}: invalid w:fldData: {exc}")
            elif field_type == "separate":
                if not stack:
                    errors.append(f"{part}: field separate without begin")
                elif stack[-1]["separated"]:
                    errors.append(f"{part}: duplicate field separate")
                else:
                    stack[-1]["separated"] = True
            elif field_type == "end":
                if not stack:
                    errors.append(f"{part}: field end without begin")
                else:
                    field_state = stack.pop()
                    instr = field_state["instr"].upper()
                    if "ADDIN EN.CITE.DATA" in instr:
                        cite_data_fields += 1
                        if not field_state["data"]:
                            errors.append(f"{part}: EN.CITE.DATA field has no w:fldData")
                        elif stack:
                            stack[-1]["nested_data"] = True
                    elif "ADDIN EN.CITE" in instr:
                        cite_fields += 1
                        if not field_state["nested_data"] and not field_state["data"] and "<ENDNOTE>" not in instr:
                            errors.append(f"{part}: EN.CITE field has neither nested EN.CITE.DATA nor inline EndNote XML")
                        if not field_state["separated"]:
                            errors.append(f"{part}: EN.CITE field has no result separator")
                    elif "ADDIN EN.REFLIST" in instr:
                        reflist_fields += 1
                        if not field_state["separated"]:
                            errors.append(f"{part}: EN.REFLIST field has no result separator")
        elif element.tag == W + "instrText" and stack:
            stack[-1]["instr"] += element.text or ""
    if stack:
        errors.append(f"{part}: {len(stack)} unclosed field(s)")
    return {
        "part": part,
        "valid": not errors,
        "errors": errors,
        "decoded_fldData": decoded,
        "endnote_cite_fields": cite_fields,
        "endnote_cite_data_fields": cite_data_fields,
        "endnote_reflist_fields": reflist_fields,
    }


def serialize_xml(root: etree._Element) -> bytes:
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def manual_mapping_template(
    input_sha256: str,
    references: Sequence[ReferenceRecord],
    candidates: Sequence[CitationCandidate],
    section: ReferenceSection,
) -> Dict[str, Any]:
    unresolved = [candidate for candidate in candidates if candidate.status == "unresolved"]
    return {
        "version": 1,
        "document_sha256": input_sha256,
        "reference_section": {
            "heading_paragraph_index": section.heading_index,
        } if section.found else {},
        "reference_overrides": {},
        "additional_references": [],
        "citation_mappings": [
            {
                "candidate_id": candidate.candidate_id,
                "part": candidate.part,
                "paragraph_index": candidate.paragraph_index,
                "start": candidate.start,
                "end": candidate.end,
                "text": candidate.text,
                "style": candidate.style,
                "reference_numbers": [],
                "action": "map",
                "reason": candidate.reason,
            }
            for candidate in unresolved
        ],
        "notes": [
            "Populate reference_numbers for each unresolved candidate.",
            "For a citation not detected automatically, add part, paragraph_index, start, end, text, and reference_numbers.",
            "Add missing bibliographic records to additional_references or reference_overrides.",
            "Use action='ignore' only after confirming the token is not a citation.",
        ],
    }


def report_path_default(input_path: Path, output_path: Optional[Path], analyze_only: bool) -> Path:
    if analyze_only or output_path is None:
        return input_path.with_name(input_path.stem + ".endnote-analysis.json")
    return output_path.with_suffix(output_path.suffix + ".report.json")


def write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def output_staging_path(output: Path) -> Path:
    return output.with_name(f".{output.name}.endnote-staging-{uuid.uuid4().hex}.docx")


def prepare_roots(package: DocxPackage, stories: str) -> Tuple[Dict[str, etree._Element], Dict[str, List[etree._Element]]]:
    part_names = package.story_parts()
    if stories == "main":
        part_names = ["word/document.xml"]
    roots: Dict[str, etree._Element] = {}
    paragraphs: Dict[str, List[etree._Element]] = {}
    for part in part_names:
        root = package.parse_xml(part)
        roots[part] = root
        paragraphs[part] = paragraphs_in_root(root)
    return roots, paragraphs


def build_report_base(
    input_path: Path,
    input_sha: str,
    output_path: Optional[Path],
    options: Mapping[str, Any],
    section: ReferenceSection,
    references: Sequence[ReferenceRecord],
    candidates: Sequence[CitationCandidate],
    issues: Sequence[Issue],
) -> Dict[str, Any]:
    return {
        "tool": "endnote_docx.py",
        "version": __version__,
        "status": "analyzed",
        "input": str(input_path),
        "input_sha256": input_sha,
        "output": str(output_path) if output_path else "",
        "options": dict(options),
        "reference_section": section.as_dict(),
        "references": [ref.as_dict() for ref in references],
        "citations": [candidate.as_dict() for candidate in candidates],
        "counts": {
            "references": len(references),
            "references_parsed": sum(1 for ref in references if ref.parsed),
            "citation_candidates": len(candidates),
            "mapped": sum(1 for c in candidates if c.status == "mapped"),
            "unresolved": sum(1 for c in candidates if c.status == "unresolved"),
            "already_fielded": sum(1 for c in candidates if c.status == "already-fielded"),
            "ignored": sum(1 for c in candidates if c.status == "ignored"),
        },
        "issues": [issue.as_dict() for issue in issues],
        "manual_mapping_template": manual_mapping_template(input_sha, references, candidates, section),
        "validation": {},
    }


def convert(args: argparse.Namespace) -> Tuple[int, Dict[str, Any]]:
    input_path = Path(args.input).expanduser().resolve()
    input_sha = sha256_file(input_path)
    output_path: Optional[Path]
    if args.analyze:
        output_path = None
    elif args.in_place:
        output_path = input_path
    else:
        output_path = Path(args.output).expanduser().resolve() if args.output else input_path.with_name(input_path.stem + "_EndNote.docx")
    report_path = Path(args.report).expanduser().resolve() if args.report else report_path_default(input_path, output_path, args.analyze)
    mapping = load_manual_mapping(Path(args.mapping).expanduser().resolve() if args.mapping else None, input_sha, args.ignore_mapping_hash)
    package = DocxPackage.load(input_path)
    roots, part_paragraphs = prepare_roots(package, args.stories)
    issues: List[Issue] = []

    main_paragraphs = part_paragraphs["word/document.xml"]
    section = find_reference_section(main_paragraphs, mapping)
    citation_start_index = find_citation_start_index(main_paragraphs, section, mapping)
    references = parse_reference_paragraphs(main_paragraphs, section, issues)
    external_paths = [Path(path).expanduser().resolve() for path in (args.metadata or [])]
    external = parse_metadata_files(external_paths, issues)
    merge_external_metadata(references, external, issues)
    references = apply_reference_mapping(references, mapping, issues)

    if not references:
        issues.append(Issue(
            "error", "no-references",
            "No usable references were found. Add a References section, metadata file, or manual additional_references."
        ))

    candidates: List[CitationCandidate] = []
    ref_indices = set(section.entry_paragraph_indices)
    if section.heading_index is not None:
        ref_indices.add(section.heading_index)
    for part, paragraphs in part_paragraphs.items():
        for paragraph_index, paragraph in enumerate(paragraphs):
            if part == "word/document.xml":
                if paragraph_index < citation_start_index:
                    continue
                if section.heading_index is not None and paragraph_index >= section.heading_index:
                    continue
                if paragraph_index in ref_indices:
                    continue
            candidates.extend(detect_citations_in_paragraph(part, paragraph_index, paragraph, references))
    candidates = apply_manual_citation_mappings(candidates, mapping, part_paragraphs, references, issues)

    # Re-check mapped numbers after manual operations.
    ref_by_num = {ref.num: ref for ref in references}
    for candidate in candidates:
        if candidate.status == "mapped":
            unknown = [num for num in candidate.reference_numbers if num not in ref_by_num]
            if unknown:
                candidate.status = "unresolved"
                candidate.reason = f"Mapped reference number(s) do not exist: {unknown}."

    effective_citation_style, candidates = select_citation_style(candidates, args.citation_style)

    unresolved = [candidate for candidate in candidates if candidate.status == "unresolved"]
    for candidate in unresolved:
        issues.append(Issue(
            "error" if args.strict else "warning",
            "unresolved-citation", candidate.reason or "Citation could not be mapped safely.",
            candidate.part, candidate.paragraph_index, candidate.candidate_id,
        ))

    options = {
        "strict": bool(args.strict),
        "stories": args.stories,
        "bibliography": args.bibliography,
        "analyze": bool(args.analyze),
        "citation_style_requested": args.citation_style,
        "citation_style_effective": effective_citation_style,
        "citation_start_paragraph_index": citation_start_index,
        "metadata": [str(p) for p in external_paths],
        "mapping": str(args.mapping or ""),
    }
    report = build_report_base(input_path, input_sha, output_path, options, section, references, candidates, issues)

    blocking = [issue for issue in issues if issue.level == "error"]
    if args.analyze:
        report["status"] = "analyzed"
        write_json(report_path, report)
        return (1 if args.strict and blocking else 0), report
    if output_path is None:
        raise AssertionError("output_path")
    if output_path == input_path and not args.in_place:
        raise ConverterError("Refusing to overwrite input without --in-place.")
    if output_path.exists() and output_path != input_path and not args.overwrite:
        raise ConverterError(f"Output already exists: {output_path}. Use --overwrite to replace it.")
    if args.strict and blocking:
        report["status"] = "blocked"
        report["blocking_reasons"] = [issue.as_dict() for issue in blocking]
        write_json(report_path, report)
        if output_path.exists() and output_path != input_path:
            # Never delete pre-existing user output; only ensure this run did not create one.
            pass
        return 1, report

    before_state = capture_visible_state(part_paragraphs)
    converted = 0
    changed_parts: set[str] = set()
    edit_failures: List[Issue] = []
    # Process right-to-left per paragraph so original offsets remain stable.
    grouped: Dict[Tuple[str, int], List[CitationCandidate]] = defaultdict(list)
    for candidate in candidates:
        if candidate.status == "mapped":
            grouped[(candidate.part, candidate.paragraph_index)].append(candidate)
    for (part, paragraph_index), group in grouped.items():
        paragraph = part_paragraphs[part][paragraph_index]
        for candidate in sorted(group, key=lambda item: item.start, reverse=True):
            try:
                records = [ref_by_num[num] for num in candidate.reference_numbers]
                wrap_range_with_endnote_field(paragraph, candidate.start, candidate.end, candidate.text, records)
                candidate.status = "converted"
                converted += 1
                changed_parts.add(part)
            except Exception as exc:
                candidate.status = "unresolved"
                candidate.reason = f"Safe OOXML range isolation failed: {exc}"
                issue = Issue(
                    "error" if args.strict else "warning", "citation-edit-failed", candidate.reason,
                    part, paragraph_index, candidate.candidate_id,
                )
                issues.append(issue)
                edit_failures.append(issue)

    bibliography_wrapped = False
    if args.bibliography == "wrap":
        try:
            if root_has_reflist(roots["word/document.xml"]):
                issues.append(Issue("info", "reflist-already-present", "An ADDIN EN.REFLIST field already exists; no duplicate was inserted."))
            elif section.found:
                insert_reflist_wrapper(main_paragraphs, section)
                bibliography_wrapped = True
                changed_parts.add("word/document.xml")
            else:
                raise UnsafeEditError("Reference heading not found; bibliography field was not inserted.")
        except Exception as exc:
            issue = Issue("error" if args.strict else "warning", "bibliography-wrap-failed", str(exc), "word/document.xml")
            issues.append(issue)
            edit_failures.append(issue)

    visible_ok, visible_errors = compare_visible_state(before_state, roots)
    if not visible_ok:
        for error in visible_errors:
            issues.append(Issue("error", "visible-content-preservation-failed", error))

    validation_parts: List[Dict[str, Any]] = []
    for part, root in roots.items():
        result = validate_field_structure(root, part)
        validation_parts.append(result)
        for error in result["errors"]:
            issues.append(Issue("error", "field-validation-failed", error, part))

    # Update report after modifications before any disk write.
    report = build_report_base(input_path, input_sha, output_path, options, section, references, candidates, issues)
    report["counts"]["converted"] = converted
    report["counts"]["bibliography_wrapped"] = int(bibliography_wrapped)
    report["validation"] = {
        "visible_text_and_character_properties_preserved": visible_ok,
        "visible_state_errors": visible_errors,
        "field_parts": validation_parts,
    }
    blocking_after = [issue for issue in issues if issue.level == "error"]
    if args.strict and blocking_after:
        report["status"] = "blocked"
        report["blocking_reasons"] = [issue.as_dict() for issue in blocking_after]
        write_json(report_path, report)
        return 1, report
    if not visible_ok or any(not item["valid"] for item in validation_parts):
        report["status"] = "failed"
        write_json(report_path, report)
        return 1, report

    for part in changed_parts:
        package.set(part, serialize_xml(roots[part]))

    staging = output_staging_path(output_path)
    backup: Optional[Path] = None
    try:
        package.write(staging)
        with zipfile.ZipFile(staging, "r") as check:
            bad = check.testzip()
            if bad:
                raise ConverterError(f"Staging DOCX ZIP validation failed at member: {bad}")
            for part in roots:
                part_data = check.read(part)
                if b"<!DOCTYPE" in part_data.upper():
                    raise ConverterError(f"DOCTYPE is not allowed in staging XML: {part}")
                etree.fromstring(
                    part_data,
                    etree.XMLParser(
                        recover=False,
                        resolve_entities=False,
                        no_network=True,
                        huge_tree=False,
                    ),
                )
        reopened = DocxPackage.load(staging)
        reopened_roots, _ = prepare_roots(reopened, args.stories)
        reopened_validation = [validate_field_structure(root, part) for part, root in reopened_roots.items()]
        if any(not result["valid"] for result in reopened_validation):
            raise ConverterError("Reopened staging DOCX failed field validation.")
        if output_path == input_path:
            backup = input_path.with_name(input_path.name + ".pre-endnote.bak")
            if backup.exists() and not args.overwrite:
                raise ConverterError(f"Backup already exists: {backup}. Use --overwrite or move it first.")
            shutil.copy2(input_path, backup)
        os.replace(staging, output_path)
        report["status"] = "converted"
        report["output"] = str(output_path)
        report["output_sha256"] = sha256_file(output_path)
        report["backup"] = str(backup) if backup else ""
        report["modified_members"] = sorted(package.modified)
        report["unchanged_member_byte_hashes_preserved"] = all(
            sha256_bytes(package.members[name].data) == sha256_bytes(DocxPackage.load(output_path).members[name].data)
            for name in package.members
            if name not in package.modified
        )
        report["validation"]["staging_zip_test"] = "passed"
        report["validation"]["staging_reopen"] = "passed"
        report["validation"]["reopened_field_parts"] = reopened_validation
        write_json(report_path, report)
        return 0, report
    except Exception:
        if staging.exists():
            staging.unlink()
        report["status"] = "failed"
        write_json(report_path, report)
        raise


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preservatively convert DOCX citations and a reference list into EndNote-compatible Word fields.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python endnote_docx.py -i manuscript.docx -o manuscript_EndNote.docx --strict
  python endnote_docx.py -i manuscript.docx --analyze --strict
  python endnote_docx.py -i manuscript.docx -o out.docx --mapping manuscript.endnote-analysis.json --strict
  python endnote_docx.py -i manuscript.docx -o out.docx --metadata library.ris --metadata library.bib

Strict mode never writes a new output when a citation, reference, field structure,
or preservation check remains unresolved. The JSON report contains a reusable
manual_mapping_template for nonstandard citations and incomplete references.
""",
    )
    parser.add_argument("-i", "--input", required=True, help="Input DOCX path")
    parser.add_argument("-o", "--output", help="Output DOCX path; default: *_EndNote.docx")
    parser.add_argument("--report", help="JSON report path")
    parser.add_argument("--analyze", action="store_true", help="Analyze only; do not write a DOCX")
    parser.add_argument("--strict", action="store_true", help="Block output if any unresolved or unsafe item remains")
    parser.add_argument("--mapping", help="Manual mapping JSON, or a prior JSON report containing manual_mapping_template")
    parser.add_argument("--ignore-mapping-hash", action="store_true", help="Allow a mapping created for a different DOCX (unsafe)")
    parser.add_argument("--metadata", action="append", default=[], help="RIS, ENW, BibTeX, CSL-JSON or JSON metadata; repeatable")
    parser.add_argument("--stories", choices=["all", "main"], default="all", help="Convert all Word story parts or main document only")
    parser.add_argument(
        "--citation-style",
        choices=["auto", "all", "lancet", "numeric", "author-year", "temporary"],
        default="auto",
        help="Citation family to convert; auto selects the dominant mapped family",
    )
    parser.add_argument("--bibliography", choices=["wrap", "keep", "none"], default="wrap", help="Wrap existing reference text in ADDIN EN.REFLIST, or keep it unfielded")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output/backup file")
    parser.add_argument("--in-place", action="store_true", help="Replace the input only after validation and create .pre-endnote.bak")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.analyze and args.in_place:
        parser.error("--analyze and --in-place cannot be combined")
    try:
        code, report = convert(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    counts = report.get("counts", {})
    print(f"Status: {report.get('status')}")
    print(f"References: {counts.get('references', 0)} (parsed {counts.get('references_parsed', 0)})")
    print(f"Citations: {counts.get('citation_candidates', 0)} candidates; {counts.get('converted', 0)} converted; {counts.get('unresolved', 0)} unresolved")
    if report.get("output"):
        print(f"Output: {report['output']}")
    report_path = args.report or str(report_path_default(Path(args.input), Path(report["output"]) if report.get("output") else None, args.analyze))
    print(f"Report: {report_path}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
