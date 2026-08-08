from __future__ import annotations

import argparse
import base64
import copy
import dataclasses
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, Iterator, List, Mapping, MutableMapping, Optional, Sequence, Tuple

from lxml import etree

TOOL_VERSION = "2.1.0"
SUPPORTED_LIBRARY_FORMATS = ("xml", "enw", "ris")

NS_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_XML = "http://www.w3.org/XML/1998/namespace"
W = "{%s}" % NS_W
XML_SPACE = "{%s}space" % NS_XML

STORY_PART_RE = re.compile(
    r"^word/(?:document|header\d*|footer\d*|footnotes|endnotes|comments(?:Extended|Extensible|Ids)?|glossary/document)\.xml$",
    re.I,
)

REFERENCE_HEADINGS = {
    "reference",
    "references",
    "bibliography",
    "literature cited",
    "works cited",
    "참고문헌",
    "참고 문헌",
    "인용문헌",
    "문헌",
}
STOP_HEADINGS = {
    "acknowledgement",
    "acknowledgements",
    "acknowledgment",
    "acknowledgments",
    "author contributions",
    "funding",
    "conflict of interest",
    "conflicts of interest",
    "competing interests",
    "declarations",
    "supplementary material",
    "supplemental material",
    "tables",
    "figures",
    "figure legends",
    "disclosures",
    "감사의 글",
    "이해상충",
    "연구비",
    "부록",
}
LIKELY_POST_REFERENCE_BOUNDARY_RE = re.compile(
    r"(?i)^\s*(?:table|tables|figure|figures|supplement(?:ary)?|appendix|appendices|"
    r"acknowledg(?:e?ment|ements)?|funding|conflict|declaration|disclosure|variable)\b"
)

REF_NUMBERED_RE = re.compile(
    r"^\s*(?:\[\s*(\d+)\s*\]|\(\s*(\d+)\s*\)|(\d+)\s*[.)]|(\d+)\s+)\s*(.+?)\s*$",
    re.S,
)
DOI_RE = re.compile(r"(?i)\b(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)?(10\.\d{4,9}/[-._;()/:A-Z0-9]+)")
PMID_RE = re.compile(r"(?i)\bPMID\s*[: ]\s*(\d{5,9})\b")
URL_RE = re.compile(r"(?i)\bhttps?://[^\s<>]+")
YEAR_RE = re.compile(r"\b((?:18|19|20)\d{2}[a-z]?)\b", re.I)

NUMERIC_CITATION_RE = re.compile(
    r"(?P<open>[\[\(［（])\s*(?P<body>\d+(?:\s*[-–—−]\s*\d+)?(?:\s*[,;，；]\s*\d+(?:\s*[-–—−]\s*\d+)?)*)\s*(?P<close>[\]\)］）])"
)
TEMP_CITATION_RE = re.compile(r"\{[^{}]{0,240}?#\s*(\d+)\s*\}")
PAREN_CONTENT_RE = re.compile(r"[\(（]([^()（）]{1,360})[\)）]")
NARRATIVE_RE = re.compile(
    r"(?P<authors>(?:[A-ZÀ-ÖØ-Þ가-힣][\wÀ-ÖØ-öø-ÿ'’\-]+)(?:\s+(?:et\s+al\.?|and|&|및|등|외)\s*(?:[A-ZÀ-ÖØ-Þ가-힣][\wÀ-ÖØ-öø-ÿ'’\-]+)?)?)\s*[\(（](?P<year>(?:18|19|20)\d{2}[a-z]?)[\)）]"
)
YEAR_IN_SEGMENT_RE = re.compile(r"\b((?:18|19|20)\d{2}[a-z]?)\b", re.I)

OPENING_ZERO_TAGS = {
    W + "bookmarkStart",
    W + "commentRangeStart",
    W + "moveFromRangeStart",
    W + "moveToRangeStart",
    W + "permStart",
}
CLOSING_ZERO_TAGS = {
    W + "bookmarkEnd",
    W + "commentRangeEnd",
    W + "moveFromRangeEnd",
    W + "moveToRangeEnd",
    W + "permEnd",
}
PROPERTY_TAGS = {
    W + "rPr",
    W + "pPr",
    W + "sdtPr",
    W + "sdtEndPr",
    W + "tblPr",
    W + "tblGrid",
    W + "trPr",
    W + "tcPr",
}
VISIBLE_SINGLETONS = {
    W + "tab": "\t",
    W + "br": "\n",
    W + "cr": "\n",
    W + "noBreakHyphen": "‑",
    W + "softHyphen": "\u00ad",
}
DESCENDABLE_INLINE = {
    W + "hyperlink",
    W + "ins",
    W + "smartTag",
    W + "customXml",
    W + "moveTo",
    W + "sdtContent",
}
UNSAFE_SPLIT_TAGS = {W + "sdt"}


class ConversionError(RuntimeError):
    pass


class UnsafeBoundaryError(ConversionError):
    pass


@dataclass
class Author:
    family: str = ""
    given: str = ""

    def display(self) -> str:
        if self.family and self.given:
            return f"{self.family}, {self.given}"
        return self.family or self.given


@dataclass
class Reference:
    id: str
    rec_number: int
    number: Optional[int] = None
    ref_type: str = "journal_article"
    authors: List[Author] = field(default_factory=list)
    title: str = ""
    container_title: str = ""
    book_title: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    place: str = ""
    doi: str = ""
    pmid: str = ""
    url: str = ""
    raw_text: str = ""
    source: str = "document"
    parse_confidence: str = "fallback"

    def first_author_key(self) -> str:
        return normalize_name(self.authors[0].family if self.authors else "")

    def second_author_key(self) -> str:
        return normalize_name(self.authors[1].family if len(self.authors) > 1 else "")

    def year_key(self) -> str:
        return normalize_year(self.year)

    def to_report(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "number": self.number,
            "rec_number": self.rec_number,
            "type": self.ref_type,
            "authors": [dataclasses.asdict(a) for a in self.authors],
            "title": self.title,
            "container_title": self.container_title,
            "book_title": self.book_title,
            "year": self.year,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "publisher": self.publisher,
            "place": self.place,
            "doi": self.doi,
            "pmid": self.pmid,
            "url": self.url,
            "raw_text": self.raw_text,
            "source": self.source,
            "parse_confidence": self.parse_confidence,
        }


@dataclass
class TextAtom:
    element: etree._Element
    start: int
    end: int
    text: str
    protected: bool
    superscript: bool
    style_fingerprint: str


@dataclass
class CitationCandidate:
    part: str
    paragraph_index: int
    paragraph_text: str
    start: int
    end: int
    text: str
    kind: str
    reference_ids: List[str] = field(default_factory=list)
    numbers: List[int] = field(default_factory=list)
    status: str = "pending"
    reason: str = ""
    suggestions: List[str] = field(default_factory=list)

    def key(self) -> Tuple[str, int, int, int]:
        return (self.part, self.paragraph_index, self.start, self.end)

    def to_report(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class ReferenceSection:
    heading_index: int
    start_index: int
    end_index: int
    heading_text: str
    paragraph_indices: List[int]
    numbered: bool


@dataclass
class ConversionOptions:
    input_path: str
    output_path: Optional[str] = None
    report_path: Optional[str] = None
    metadata_paths: List[str] = field(default_factory=list)
    mapping_path: Optional[str] = None
    strict: bool = True
    analyze_only: bool = False
    force: bool = False
    in_place: bool = False
    backup: bool = True
    citation_mode: str = "auto"
    bibliography_field: bool = True
    convert_unknown_numeric: bool = False
    references_heading: Optional[str] = None
    export_library_files: bool = True
    library_formats: List[str] = field(default_factory=lambda: list(SUPPORTED_LIBRARY_FORMATS))
    library_base_path: Optional[str] = None
    create_bundle: bool = True
    bundle_path: Optional[str] = None


@dataclass
class ConversionResult:
    success: bool
    output_path: Optional[str]
    report_path: str
    report: Dict[str, Any]
    library_paths: Dict[str, str] = field(default_factory=dict)
    bundle_path: Optional[str] = None


@dataclass
class PackageMember:
    info: zipfile.ZipInfo
    data: bytes


class DocxPackage:
    def __init__(self, path: str):
        self.path = path
        self.members: List[PackageMember] = []
        try:
            with zipfile.ZipFile(path, "r") as zin:
                bad = zin.testzip()
                if bad:
                    raise ConversionError(f"DOCX ZIP member CRC failure: {bad}")
                for info in zin.infolist():
                    self.members.append(PackageMember(copy.copy(info), zin.read(info.filename)))
        except zipfile.BadZipFile as exc:
            raise ConversionError("Input is not a valid DOCX/ZIP package") from exc
        if not any(m.info.filename == "word/document.xml" for m in self.members):
            raise ConversionError("word/document.xml is missing; the input is not a valid DOCX")

    def data_map(self) -> Dict[str, bytes]:
        return {m.info.filename: m.data for m in self.members}

    def has_digital_signature(self) -> bool:
        return any(m.info.filename.casefold().startswith("_xmlsignatures/") for m in self.members)

    def write(self, path: str, replacements: Mapping[str, bytes]) -> None:
        with zipfile.ZipFile(path, "w") as zout:
            for member in self.members:
                info = copy.copy(member.info)
                data = replacements.get(info.filename, member.data)
                zout.writestr(info, data)


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_unicode(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def normalize_name(text: str) -> str:
    text = normalize_unicode(text).casefold()
    text = re.sub(r"\bet\s+al\.?\b|\b(and|with)\b|[&및등외]", " ", text)
    text = re.sub(r"[^0-9a-z가-힣]+", "", text)
    return text


def normalize_year(text: str) -> str:
    m = YEAR_RE.search(text or "")
    return m.group(1).lower() if m else ""


def normalize_title(text: str) -> str:
    text = normalize_unicode(text).casefold()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^0-9a-z가-힣]+", " ", text)
    return normalize_space(text)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_xml(data: bytes, name: str) -> etree._Element:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False, remove_blank_text=False)
    try:
        return etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise ConversionError(f"Invalid XML in {name}: {exc}") from exc


def serialize_xml(root: etree._Element) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def is_story_part(name: str, data: bytes) -> bool:
    if not STORY_PART_RE.match(name):
        return False
    return b"<w:p" in data or b":p" in data


def story_parts(package: DocxPackage) -> Dict[str, etree._Element]:
    roots: Dict[str, etree._Element] = {}
    for member in package.members:
        if is_story_part(member.info.filename, member.data):
            roots[member.info.filename] = parse_xml(member.data, member.info.filename)
    if "word/document.xml" not in roots:
        roots["word/document.xml"] = parse_xml(package.data_map()["word/document.xml"], "word/document.xml")
    return roots


def element_ancestor(el: etree._Element, tag: str) -> Optional[etree._Element]:
    cur = el.getparent()
    while cur is not None:
        if cur.tag == tag:
            return cur
        cur = cur.getparent()
    return None


def run_for_element(el: etree._Element) -> Optional[etree._Element]:
    cur: Optional[etree._Element] = el
    while cur is not None:
        if cur.tag == W + "r":
            return cur
        cur = cur.getparent()
    return None


def is_hidden_or_deleted(el: etree._Element) -> bool:
    cur: Optional[etree._Element] = el
    while cur is not None:
        if cur.tag in {W + "del", W + "moveFrom"}:
            return True
        if cur.tag == W + "r":
            rpr = cur.find(W + "rPr")
            if rpr is not None and (rpr.find(W + "vanish") is not None or rpr.find(W + "webHidden") is not None):
                return True
        cur = cur.getparent()
    return False


def canonical_rpr(run: Optional[etree._Element]) -> str:
    if run is None:
        return ""
    rpr = run.find(W + "rPr")
    if rpr is None:
        return ""
    return etree.tostring(rpr, method="c14n", with_comments=False).decode("utf-8")


def run_is_superscript(run: Optional[etree._Element]) -> bool:
    if run is None:
        return False
    rpr = run.find(W + "rPr")
    if rpr is None:
        return False
    vert = rpr.find(W + "vertAlign")
    return vert is not None and vert.get(W + "val", "") == "superscript"


def paragraph_atoms(p: etree._Element, initial_field_depth: int = 0) -> Tuple[str, List[TextAtom]]:
    atoms: List[TextAtom] = []
    pieces: List[str] = []
    cursor = 0
    field_depth = max(0, initial_field_depth)
    for el in p.iter():
        if el is not p and element_ancestor(el, W + "p") is not p:
            # Text-box paragraphs are nested in the anchor paragraph in OOXML
            # but form an independent Word text story.
            continue
        if is_hidden_or_deleted(el):
            continue
        if el.tag == W + "fldChar":
            kind = el.get(W + "fldCharType", "")
            if kind == "begin":
                field_depth += 1
            elif kind == "end":
                field_depth = max(0, field_depth - 1)
            continue
        text = ""
        if el.tag == W + "t":
            text = el.text or ""
        elif el.tag in VISIBLE_SINGLETONS:
            text = VISIBLE_SINGLETONS[el.tag]
        if not text:
            continue
        run = run_for_element(el)
        atom = TextAtom(
            element=el,
            start=cursor,
            end=cursor + len(text),
            text=text,
            protected=field_depth > 0,
            superscript=run_is_superscript(run),
            style_fingerprint=canonical_rpr(run),
        )
        atoms.append(atom)
        pieces.append(text)
        cursor += len(text)
    return "".join(pieces), atoms




def paragraph_initial_field_depths(root: etree._Element) -> Dict[int, int]:
    """Return the field nesting depth at the start of every paragraph.

    Word fields can legally begin in one paragraph and end in another (for
    example a TOC or bibliography).  Candidate detection must therefore not
    assume that every paragraph starts outside a field.
    """
    depths: Dict[int, int] = {}
    depth = 0
    for event, el in etree.iterwalk(root, events=("start", "end")):
        if event != "start":
            continue
        if el.tag == W + "p":
            depths[id(el)] = depth
            continue
        if el.tag != W + "fldChar" or is_hidden_or_deleted(el):
            continue
        kind = el.get(W + "fldCharType", "")
        if kind == "begin":
            depth += 1
        elif kind == "end":
            depth = max(0, depth - 1)
    return depths


def paragraph_visible_text(p: etree._Element) -> str:
    return paragraph_atoms(p)[0]


def paragraph_style_digest(p: etree._Element) -> str:
    text, atoms = paragraph_atoms(p)
    h = hashlib.sha256()
    h.update(text.encode("utf-8"))
    for atom in atoms:
        for ch in atom.text:
            h.update(b"\x1e")
            h.update(ch.encode("utf-8"))
            h.update(b"\x1f")
            h.update(atom.style_fingerprint.encode("utf-8"))
    return h.hexdigest()


def part_snapshot(root: etree._Element) -> Dict[str, Any]:
    paragraphs = list(root.iter(W + "p"))
    return {
        "texts": [paragraph_visible_text(p) for p in paragraphs],
        "style_digests": [paragraph_style_digest(p) for p in paragraphs],
        "paragraph_count": len(paragraphs),
    }


def paragraph_is_heading(p: etree._Element) -> bool:
    ppr = p.find(W + "pPr")
    if ppr is None:
        return False
    pstyle = ppr.find(W + "pStyle")
    if pstyle is None:
        return False
    val = (pstyle.get(W + "val") or "").casefold()
    return val.startswith("heading") or val.startswith("제목")


def locate_reference_section(
    document_root: etree._Element,
    mapping: Mapping[str, Any],
    explicit_heading: Optional[str] = None,
) -> Optional[ReferenceSection]:
    paragraphs = list(document_root.iter(W + "p"))
    ref_cfg = mapping.get("reference_section", {}) if isinstance(mapping, Mapping) else {}
    if isinstance(ref_cfg, Mapping) and "heading_paragraph_index" in ref_cfg:
        idx = int(ref_cfg["heading_paragraph_index"])
        if idx < 0 or idx >= len(paragraphs):
            raise ConversionError("manual mapping reference_section.heading_paragraph_index is out of range")
        end_idx = int(ref_cfg.get("end_paragraph_index", len(paragraphs) - 1))
        start_idx = int(ref_cfg.get("start_paragraph_index", idx + 1))
        return ReferenceSection(idx, start_idx, end_idx, paragraph_visible_text(paragraphs[idx]), list(range(start_idx, end_idx + 1)), True)

    headings = set(REFERENCE_HEADINGS)
    if explicit_heading:
        headings.add(normalize_space(explicit_heading).casefold())
    heading_idx: Optional[int] = None
    heading_text = ""
    for i, p in enumerate(paragraphs):
        text = normalize_space(paragraph_visible_text(p))
        if normalize_unicode(text).casefold() in headings:
            heading_idx = i
            heading_text = text
            break
    if heading_idx is None:
        return None

    end_idx = len(paragraphs) - 1
    saw_numbered_reference = False
    for i in range(heading_idx + 1, len(paragraphs)):
        text = normalize_space(paragraph_visible_text(paragraphs[i]))
        low = normalize_unicode(text).casefold()
        if low in STOP_HEADINGS or (
            saw_numbered_reference and text and LIKELY_POST_REFERENCE_BOUNDARY_RE.match(text)
        ) or (text and paragraph_is_heading(paragraphs[i]) and not REF_NUMBERED_RE.match(text)):
            end_idx = i - 1
            break
        if REF_NUMBERED_RE.match(text):
            saw_numbered_reference = True
    start_idx = heading_idx + 1
    while start_idx <= end_idx and not normalize_space(paragraph_visible_text(paragraphs[start_idx])):
        start_idx += 1
    indices = [i for i in range(start_idx, end_idx + 1) if normalize_space(paragraph_visible_text(paragraphs[i]))]
    if not indices:
        return ReferenceSection(heading_idx, start_idx, end_idx, heading_text, [], False)
    numbered = any(REF_NUMBERED_RE.match(normalize_space(paragraph_visible_text(paragraphs[i]))) for i in indices[:5])
    return ReferenceSection(heading_idx, start_idx, end_idx, heading_text, indices, numbered)


def parse_author_name(token: str) -> Optional[Author]:
    token = normalize_space(token.strip(" ,.;"))
    token = re.sub(r"(?i)\bet\s+al\.?$|\s+등$|\s+외$", "", token).strip(" ,.;")
    if not token:
        return None
    if "," in token:
        family, given = token.split(",", 1)
        return Author(normalize_space(family), normalize_space(given).strip(" ."))
    parts = token.split()
    if len(parts) == 1:
        return Author(parts[0], "")
    trailing: List[str] = []
    while parts and re.fullmatch(r"[A-Z][A-Z.\-]*", parts[-1]):
        trailing.insert(0, parts.pop())
    if trailing and parts:
        return Author(" ".join(parts), " ".join(trailing).replace(".", ""))
    if re.fullmatch(r"[가-힣]{2,4}", token):
        return Author(token, "")
    return Author(" ".join(parts[:-1]), parts[-1])


def parse_authors(raw: str) -> List[Author]:
    raw = normalize_space(raw)
    raw = re.sub(r"(?i)\bet\s+al\.?", "", raw)
    raw = raw.replace(" and ", "; ").replace(" & ", "; ").replace(" 및 ", "; ")
    tokens: List[str]
    if ";" in raw:
        tokens = [t for t in raw.split(";") if normalize_space(t)]
    else:
        # Vancouver lists are normally comma-separated surname+initial groups.
        tokens = [t for t in re.split(r",\s*(?=[A-ZÀ-ÖØ-Þ가-힣][^,]{0,45}(?:\s+[A-Z]{1,4}\.?)(?:,|$))", raw) if normalize_space(t)]
        if len(tokens) == 1:
            tokens = [t for t in re.split(r"\s*,\s*", raw) if normalize_space(t)]
    authors: List[Author] = []
    for token in tokens:
        a = parse_author_name(token)
        if a:
            authors.append(a)
    return authors[:200]


def split_sentences_reference(text: str) -> List[str]:
    protected = re.sub(r"(?i)doi\s*:", "doi@@", text)
    parts = re.split(r"\.\s+(?=[A-ZÀ-ÖØ-Þ가-힣0-9])", protected)
    return [normalize_space(p.replace("doi@@", "doi:")) for p in parts if normalize_space(p)]


def parse_reference_text(number: Optional[int], raw: str, rec_number: int, source: str = "document") -> Reference:
    raw = normalize_space(raw)
    ref = Reference(id=f"ref-{number if number is not None else rec_number}", number=number, rec_number=rec_number, raw_text=raw, source=source)
    doi = DOI_RE.search(raw)
    if doi:
        ref.doi = doi.group(1).rstrip(".,;)")
    pmid = PMID_RE.search(raw)
    if pmid:
        ref.pmid = pmid.group(1)
    url = URL_RE.search(raw)
    if url:
        ref.url = url.group(0).rstrip(".,;)")
    year_match = YEAR_RE.search(raw)
    if year_match:
        ref.year = year_match.group(1)

    # APA-like: Authors (Year). Title. Journal, volume(issue), pages.
    apa = re.match(r"^(.+?)\s*\(((?:18|19|20)\d{2}[a-z]?)\)\.\s*(.+)$", raw, re.I)
    if apa:
        ref.authors = parse_authors(apa.group(1))
        ref.year = apa.group(2)
        rest = apa.group(3)
        parts = split_sentences_reference(rest)
        if parts:
            ref.title = parts[0]
        if len(parts) > 1:
            ref.container_title = parts[1].split(",")[0].strip(" .,;")
        vm = re.search(r",\s*(\d+)\s*(?:\(([^)]+)\))?\s*,\s*([A-Za-z0-9eE\-–—]+)", rest)
        if vm:
            ref.volume, ref.issue, ref.pages = vm.group(1), vm.group(2) or "", vm.group(3).replace("–", "-").replace("—", "-")
        ref.parse_confidence = "high" if ref.authors and ref.title else "medium"
        return ref

    parts = split_sentences_reference(raw)
    if parts:
        ref.authors = parse_authors(parts[0])
    if len(parts) >= 2:
        ref.title = parts[1]
    if len(parts) >= 3:
        before_year = raw[: year_match.start()] if year_match else raw
        pre_parts = split_sentences_reference(before_year)
        if len(pre_parts) >= 3:
            ref.container_title = pre_parts[-1].strip(" .,;")
        else:
            ref.container_title = parts[2].strip(" .,;")

    if year_match:
        after = raw[year_match.end() :]
        vm = re.search(r";\s*([^\s:;(,]+)\s*(?:\(([^)]+)\))?\s*:?\s*([A-Za-z0-9eE\-–—]+)?", after)
        if vm:
            ref.volume = vm.group(1) or ""
            ref.issue = vm.group(2) or ""
            ref.pages = (vm.group(3) or "").replace("–", "-").replace("—", "-")
        else:
            pm = re.search(r"[:;,]\s*([A-Za-z0-9eE]+\s*[-–—]\s*[A-Za-z0-9eE]+)", after)
            if pm:
                ref.pages = re.sub(r"\s*[-–—]\s*", "-", pm.group(1))

    book = re.search(r"(?i)\b(?:In|In:)\s+(.+?)\.\s*([^.;]+)[;,.]\s*((?:18|19|20)\d{2})", raw)
    if book:
        ref.ref_type = "book_section"
        ref.book_title = book.group(1)
        ref.publisher = book.group(2)
        ref.year = book.group(3)
    elif not ref.container_title and re.search(r"(?i)\b(ed\.|edition|press|publisher)\b", raw):
        ref.ref_type = "book"

    if not ref.title:
        ref.title = raw
        ref.ref_type = "generic"
        ref.parse_confidence = "fallback"
    elif ref.authors and ref.year:
        ref.parse_confidence = "high"
    else:
        ref.parse_confidence = "medium"
    return ref


def parse_document_references(document_root: etree._Element, section: Optional[ReferenceSection]) -> Tuple[List[Reference], List[int]]:
    if section is None or not section.paragraph_indices:
        return [], []
    paragraphs = list(document_root.iter(W + "p"))
    refs_raw: List[Tuple[Optional[int], str, List[int]]] = []
    current_num: Optional[int] = None
    current_text: List[str] = []
    current_paras: List[int] = []

    def flush() -> None:
        nonlocal current_num, current_text, current_paras
        if current_text:
            refs_raw.append((current_num, normalize_space(" ".join(current_text)), list(current_paras)))
        current_num = None
        current_text = []
        current_paras = []

    for idx in section.paragraph_indices:
        text = normalize_space(paragraph_visible_text(paragraphs[idx]))
        if not text:
            continue
        m = REF_NUMBERED_RE.match(text)
        if m:
            flush()
            current_num = int(next(g for g in m.groups()[:4] if g is not None))
            current_text = [m.group(5)]
            current_paras = [idx]
        elif section.numbered and current_text:
            current_text.append(text)
            current_paras.append(idx)
        elif not section.numbered:
            flush()
            current_num = None
            current_text = [text]
            current_paras = [idx]
            flush()
    flush()

    refs: List[Reference] = []
    used_numbers: set[int] = set()
    next_rec = 1
    for pos, (num, raw, _) in enumerate(refs_raw, start=1):
        if num is not None and num in used_numbers:
            # Duplicate numbering is retained but assigned an internal unique record number.
            rec = max(next_rec, num + 100000)
        else:
            rec = num if num is not None else next_rec
        used_numbers.add(num) if num is not None else None
        next_rec = max(next_rec + 1, rec + 1)
        ref = parse_reference_text(num if num is not None else pos, raw, rec)
        if num is None:
            ref.number = pos
            ref.id = f"ref-{pos}"
        refs.append(ref)
    return refs, section.paragraph_indices


def _prefixed_int(values: Sequence[str], label: str) -> Optional[int]:
    """Return an integer only from an explicit converter-owned metadata marker.

    Native EndNote/RIS record identifiers and accession numbers are not document
    bibliography numbers.  Requiring a labelled marker prevents an unrelated
    external record with ID 1 or PMID 1 from being matched to printed citation [1].
    """
    pattern = re.compile(rf"^{re.escape(label)}\s*:\s*(\d+)\s*$", re.I)
    for value in values:
        match = pattern.match(normalize_space(value))
        if match:
            return int(match.group(1))
    return None


def _strip_prefixed_text(value: str, label: str) -> str:
    normalized = normalize_space(value)
    prefix = label + ":"
    if normalized.casefold().startswith(prefix.casefold()):
        return normalize_space(normalized[len(prefix) :])
    return normalized


def parse_ris(text: str, source: str) -> List[Reference]:
    records: List[Dict[str, List[str]]] = []
    cur: Dict[str, List[str]] = {}
    last_tag = ""
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s*-\s?(.*)$", line.rstrip())
        if m:
            tag, value = m.group(1), m.group(2).strip()
            if tag == "TY" and cur:
                records.append(cur)
                cur = {}
            cur.setdefault(tag, []).append(value)
            last_tag = tag
            if tag == "ER":
                records.append(cur)
                cur = {}
                last_tag = ""
        elif line.startswith(" ") and last_tag and cur.get(last_tag):
            cur[last_tag][-1] += " " + line.strip()
    if cur:
        records.append(cur)
    out: List[Reference] = []
    for i, d in enumerate(records, 1):
        ty = (d.get("TY") or ["GEN"])[0]
        ref_type = {
            "JOUR": "journal_article",
            "BOOK": "book",
            "CHAP": "book_section",
            "CPAPER": "conference_paper",
            "CONF": "conference_paper",
            "ELEC": "webpage",
        }.get(ty, "generic")
        authors = [parse_author_name(a) for a in d.get("AU", []) + d.get("A1", [])]
        authors = [a for a in authors if a]
        sp = (d.get("SP") or [""])[0]
        ep = (d.get("EP") or [""])[0]
        pages = sp + (("-" + ep) if sp and ep else "")
        notes = d.get("N1", [])
        number = _prefixed_int(notes, "Document reference number")
        rec = _prefixed_int(notes, "Source record number") or i
        raw = (d.get("N2") or d.get("AB") or [""])[0]
        raw = _strip_prefixed_text(raw, "Original reference")
        out.append(
            Reference(
                id=(d.get("ID") or [f"ext-{i}"])[0] or f"ext-{i}",
                rec_number=rec,
                number=number,
                ref_type=ref_type,
                authors=authors,
                title=(d.get("TI") or d.get("T1") or [""])[0],
                container_title=(d.get("JO") or d.get("JF") or d.get("T2") or [""])[0],
                year=normalize_year((d.get("PY") or d.get("Y1") or [""])[0]),
                volume=(d.get("VL") or [""])[0],
                issue=(d.get("IS") or [""])[0],
                pages=pages,
                publisher=(d.get("PB") or [""])[0],
                doi=_normalize_doi((d.get("DO") or [""])[0]),
                pmid=(d.get("AN") or [""])[0],
                url=(d.get("UR") or [""])[0],
                raw_text=raw,
                source=source,
                parse_confidence="high",
            )
        )
    return out


def parse_enw(text: str, source: str) -> List[Reference]:
    records: List[Dict[str, List[str]]] = []
    cur: Dict[str, List[str]] = {}
    for line in text.splitlines():
        m = re.match(r"^%([0-9A-Z])\s+(.*)$", line.rstrip())
        if not m:
            if not line.strip() and cur:
                records.append(cur)
                cur = {}
            continue
        cur.setdefault(m.group(1), []).append(m.group(2).strip())
    if cur:
        records.append(cur)
    out: List[Reference] = []
    for i, d in enumerate(records, 1):
        typ = (d.get("0") or ["Generic"])[0].casefold()
        ref_type = "journal_article" if "journal" in typ else "book_section" if "section" in typ or "chapter" in typ else "book" if "book" in typ else "generic"
        authors = [parse_author_name(v) for v in d.get("A", [])]
        authors = [a for a in authors if a]
        number = _prefixed_int(d.get("2", []), "Document reference number")
        rec_number = _prefixed_int(d.get("1", []), "Source record number") or i
        raw = (d.get("Z") or [""])[0]
        raw = _strip_prefixed_text(raw, "Original reference")
        out.append(
            Reference(
                id=(d.get("F") or [f"ext-{i}"])[0],
                rec_number=rec_number,
                number=number,
                ref_type=ref_type,
                authors=authors,
                title=(d.get("T") or [""])[0],
                container_title=(d.get("J") or d.get("B") or [""])[0],
                year=normalize_year((d.get("D") or [""])[0]),
                volume=(d.get("V") or [""])[0],
                issue=(d.get("N") or [""])[0],
                pages=(d.get("P") or [""])[0],
                publisher=(d.get("I") or [""])[0],
                doi=_normalize_doi((d.get("R") or [""])[0]),
                pmid=(d.get("M") or [""])[0],
                url=(d.get("U") or [""])[0],
                raw_text=raw,
                source=source,
                parse_confidence="high",
            )
        )
    return out



def _xml_local_name(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _xml_child(node: etree._Element, *names: str) -> Optional[etree._Element]:
    wanted = set(names)
    for child in node:
        if _xml_local_name(child.tag) in wanted:
            return child
    return None


def _xml_descendant(node: etree._Element, *path: str) -> Optional[etree._Element]:
    cur: Optional[etree._Element] = node
    for name in path:
        if cur is None:
            return None
        cur = _xml_child(cur, name)
    return cur


def _xml_text(node: Optional[etree._Element]) -> str:
    if node is None:
        return ""
    return normalize_space("".join(node.itertext()))


def _reference_type_from_endnote(name: str, code: str = "") -> str:
    key = normalize_space(name).casefold().replace("-", " ")
    if key in {"journal article", "electronic article", "magazine article", "newspaper article"} or code == "17":
        return "journal_article"
    if key in {"book section", "electronic book section"} or code == "5":
        return "book_section"
    if key in {"book", "edited book", "electronic book"} or code == "6":
        return "book"
    if key in {"conference paper", "conference proceeding"} or code == "47":
        return "conference_paper"
    if key in {"web page", "blog", "online database"} or code == "12":
        return "webpage"
    return "generic"


def parse_endnote_xml(text: str, source: str) -> List[Reference]:
    """Parse EndNote Generated XML or traveling-library XML into Reference objects."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False, remove_blank_text=False)
    try:
        root = etree.fromstring(text.encode("utf-8"), parser)
    except etree.XMLSyntaxError as exc:
        raise ConversionError(f"Invalid EndNote XML in {source}: {exc}") from exc

    records = [node for node in root.iter() if _xml_local_name(node.tag) == "record"]
    out: List[Reference] = []
    for i, record in enumerate(records, 1):
        rec_number = _safe_int(_xml_text(_xml_child(record, "rec-number"))) or i
        ref_type_node = _xml_child(record, "ref-type")
        ref_type_name = ref_type_node.get("name", "") if ref_type_node is not None else ""
        ref_type_code = _xml_text(ref_type_node)
        authors_node = _xml_descendant(record, "contributors", "authors")
        authors: List[Author] = []
        if authors_node is not None:
            for author_node in authors_node:
                if _xml_local_name(author_node.tag) != "author":
                    continue
                parsed = parse_author_name(_xml_text(author_node))
                if parsed:
                    authors.append(parsed)
        titles = _xml_child(record, "titles")
        title = _xml_text(_xml_child(titles, "title")) if titles is not None else ""
        secondary = _xml_text(_xml_child(titles, "secondary-title")) if titles is not None else ""
        book_title = _xml_text(_xml_child(titles, "book-title")) if titles is not None else ""
        periodical = _xml_text(_xml_descendant(record, "periodical", "full-title"))
        urls = _xml_descendant(record, "urls", "related-urls")
        url = ""
        if urls is not None:
            for child in urls:
                if _xml_local_name(child.tag) == "url":
                    url = _xml_text(child)
                    if url:
                        break
        year = _xml_text(_xml_descendant(record, "dates", "year"))
        label = _xml_text(_xml_child(record, "label"))
        accession = _xml_text(_xml_child(record, "accession-num", "accession-number"))
        raw = _xml_text(_xml_child(record, "custom1"))
        raw = _strip_prefixed_text(raw, "Original reference")
        number = _prefixed_int(
            [_xml_text(_xml_child(record, "custom2"))],
            "Document reference number",
        )
        out.append(
            Reference(
                id=label or f"xml-{rec_number}",
                rec_number=rec_number,
                number=number,
                ref_type=_reference_type_from_endnote(ref_type_name, ref_type_code),
                authors=authors,
                title=title,
                container_title=secondary or periodical,
                book_title=book_title,
                year=normalize_year(year),
                volume=_xml_text(_xml_child(record, "volume")),
                issue=_xml_text(_xml_child(record, "number")),
                pages=_xml_text(_xml_child(record, "pages")),
                publisher=_xml_text(_xml_child(record, "publisher")),
                place=_xml_text(_xml_child(record, "pub-location")),
                doi=_normalize_doi(_xml_text(_xml_child(record, "electronic-resource-num"))),
                pmid=accession if accession.isdigit() else "",
                url=url,
                raw_text=raw,
                source=source,
                parse_confidence="high",
            )
        )
    return out

def _bibtex_fields(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    i = 0
    while i < len(body):
        m = re.search(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", body[i:])
        if not m:
            break
        key = m.group(1).casefold()
        j = i + m.end()
        if j >= len(body):
            break
        if body[j] in "{\"":
            opener = body[j]
            closer = "}" if opener == "{" else "\""
            depth = 0
            k = j + 1
            while k < len(body):
                ch = body[k]
                if opener == "{" and ch == "{":
                    depth += 1
                elif ch == closer:
                    if depth == 0:
                        break
                    depth -= 1
                k += 1
            value = body[j + 1 : k]
            i = k + 1
        else:
            k = body.find(",", j)
            if k < 0:
                k = len(body)
            value = body[j:k]
            i = k + 1
        fields[key] = normalize_space(value.replace("{", "").replace("}", ""))
    return fields


def parse_bibtex(text: str, source: str) -> List[Reference]:
    out: List[Reference] = []
    pos = 0
    while True:
        m = re.search(r"@([A-Za-z]+)\s*\{\s*([^,]+),", text[pos:])
        if not m:
            break
        typ, key = m.group(1).casefold(), m.group(2).strip()
        body_start = pos + m.end()
        depth = 1
        i = body_start
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[body_start : i - 1]
        d = _bibtex_fields(body)
        authors = [parse_author_name(a) for a in re.split(r"\s+and\s+", d.get("author", ""), flags=re.I)]
        authors = [a for a in authors if a]
        number = _safe_int(d.get("number", "")) if not d.get("journal") else None
        ref_type = "journal_article" if typ in {"article"} else "book_section" if typ in {"inbook", "incollection", "inproceedings"} else "book" if typ in {"book", "manual"} else "generic"
        out.append(
            Reference(
                id=key,
                rec_number=len(out) + 1,
                number=number,
                ref_type=ref_type,
                authors=authors,
                title=d.get("title", ""),
                container_title=d.get("journal", d.get("booktitle", "")),
                book_title=d.get("booktitle", ""),
                year=normalize_year(d.get("year", "")),
                volume=d.get("volume", ""),
                issue=d.get("number", ""),
                pages=d.get("pages", "").replace("--", "-"),
                publisher=d.get("publisher", ""),
                place=d.get("address", ""),
                doi=_normalize_doi(d.get("doi", "")),
                url=d.get("url", ""),
                source=source,
                parse_confidence="high",
            )
        )
        pos = i
    return out


def _json_authors(item: Mapping[str, Any]) -> List[Author]:
    out: List[Author] = []
    for a in item.get("author", item.get("authors", [])) or []:
        if isinstance(a, Mapping):
            out.append(Author(str(a.get("family", a.get("last", ""))), str(a.get("given", a.get("first", "")))))
        elif isinstance(a, str):
            parsed = parse_author_name(a)
            if parsed:
                out.append(parsed)
    return out


def _json_year(item: Mapping[str, Any]) -> str:
    issued = item.get("issued")
    if isinstance(issued, Mapping):
        parts = issued.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            return str(parts[0][0])
    return normalize_year(str(item.get("year", item.get("date", ""))))


def parse_json_metadata(text: str, source: str) -> List[Reference]:
    obj = json.loads(text)
    if isinstance(obj, Mapping) and "items" in obj:
        items = obj["items"]
    elif isinstance(obj, list):
        items = obj
    elif isinstance(obj, Mapping):
        items = [obj]
    else:
        raise ConversionError(f"Unsupported JSON metadata structure in {source}")
    out: List[Reference] = []
    for i, item in enumerate(items, 1):
        if not isinstance(item, Mapping):
            continue
        num = _safe_int(item.get("number"))
        rid = str(item.get("id", item.get("citation-key", f"ext-{i}")))
        typ = str(item.get("type", item.get("ref_type", "article-journal"))).casefold()
        ref_type = "journal_article" if "article" in typ else "book_section" if "chapter" in typ else "book" if "book" in typ else "generic"
        out.append(
            Reference(
                id=rid,
                rec_number=_safe_int(item.get("rec_number")) or num or i,
                number=num,
                ref_type=ref_type,
                authors=_json_authors(item),
                title=str(item.get("title", "")),
                container_title=str(item.get("container-title", item.get("container_title", item.get("journal", "")))),
                book_title=str(item.get("collection-title", item.get("book_title", ""))),
                year=_json_year(item),
                volume=str(item.get("volume", "")),
                issue=str(item.get("issue", "")),
                pages=str(item.get("page", item.get("pages", ""))),
                publisher=str(item.get("publisher", "")),
                place=str(item.get("publisher-place", item.get("place", ""))),
                doi=_normalize_doi(str(item.get("DOI", item.get("doi", "")))),
                pmid=str(item.get("PMID", item.get("pmid", ""))),
                url=str(item.get("URL", item.get("url", ""))),
                raw_text=str(item.get("raw_text", "")),
                source=source,
                parse_confidence="high",
            )
        )
    return out


def parse_metadata_file(path: str) -> List[Reference]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        raise ConversionError(f"Could not read metadata file: {path}") from exc
    suffix = Path(path).suffix.casefold()
    if suffix in {".ris"}:
        return parse_ris(text, path)
    if suffix in {".enw", ".endnote"}:
        return parse_enw(text, path)
    if suffix in {".bib", ".bibtex"}:
        return parse_bibtex(text, path)
    if suffix in {".json", ".csljson"}:
        return parse_json_metadata(text, path)
    if suffix in {".xml"}:
        return parse_endnote_xml(text, path)
    if re.search(r"(?m)^TY\s+-", text):
        return parse_ris(text, path)
    if re.search(r"(?m)^%0\s+", text):
        return parse_enw(text, path)
    if re.search(r"@\w+\s*\{", text):
        return parse_bibtex(text, path)
    if re.search(r"<\s*(?:xml|EndNote)\b", text, re.I):
        return parse_endnote_xml(text, path)
    try:
        return parse_json_metadata(text, path)
    except Exception as exc:
        raise ConversionError(f"Could not determine metadata format: {path}") from exc


def _safe_int(value: Any) -> Optional[int]:
    try:
        if value is None or str(value).strip() == "":
            return None
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _normalize_doi(value: str) -> str:
    m = DOI_RE.search(value or "")
    return m.group(1).rstrip(".,;)") if m else ""


def reference_similarity(a: Reference, b: Reference) -> float:
    if a.doi and b.doi and a.doi.casefold() == b.doi.casefold():
        return 1.0
    if a.pmid and b.pmid and a.pmid == b.pmid:
        return 1.0
    ta, tb = normalize_title(a.title), normalize_title(b.title)
    title_score = difflib.SequenceMatcher(None, ta, tb).ratio() if ta and tb else 0.0
    author_bonus = 0.08 if a.first_author_key() and a.first_author_key() == b.first_author_key() else 0.0
    year_bonus = 0.06 if a.year_key() and a.year_key() == b.year_key() else 0.0
    return min(1.0, title_score + author_bonus + year_bonus)


def merge_reference(base: Reference, extra: Reference) -> Reference:
    merged = copy.deepcopy(base)
    for attr in (
        "ref_type",
        "title",
        "container_title",
        "book_title",
        "year",
        "volume",
        "issue",
        "pages",
        "publisher",
        "place",
        "doi",
        "pmid",
        "url",
    ):
        val = getattr(extra, attr)
        if val and (not getattr(merged, attr) or attr in {"title", "container_title"} and extra.parse_confidence == "high"):
            setattr(merged, attr, val)
    if extra.authors:
        merged.authors = copy.deepcopy(extra.authors)
    if not merged.raw_text and extra.raw_text:
        merged.raw_text = extra.raw_text
    merged.source = merged.source + "+" + extra.source
    if extra.parse_confidence == "high":
        merged.parse_confidence = "high"
    return merged


def merge_external_metadata(document_refs: List[Reference], external_refs: List[Reference]) -> Tuple[List[Reference], List[Dict[str, Any]]]:
    refs = [copy.deepcopy(r) for r in document_refs]
    events: List[Dict[str, Any]] = []
    used_external: set[int] = set()
    for i, base in enumerate(refs):
        candidates: List[Tuple[float, int, Reference]] = []
        for j, ext in enumerate(external_refs):
            score = reference_similarity(base, ext)
            if base.number is not None and ext.number is not None and base.number == ext.number:
                score = max(score, 0.95)
            if score >= 0.78:
                candidates.append((score, j, ext))
        candidates.sort(key=lambda x: x[0], reverse=True)
        if candidates and (len(candidates) == 1 or candidates[0][0] - candidates[1][0] >= 0.06):
            score, j, ext = candidates[0]
            refs[i] = merge_reference(base, ext)
            used_external.add(j)
            events.append({"document_reference": base.id, "external_reference": ext.id, "score": round(score, 4), "status": "merged"})
        elif candidates:
            events.append({"document_reference": base.id, "status": "ambiguous", "candidates": [{"id": x[2].id, "score": round(x[0], 4)} for x in candidates[:5]]})
    if not refs:
        refs = [copy.deepcopy(r) for r in external_refs]
    return refs, events


def reference_from_mapping(item: Mapping[str, Any], fallback_index: int) -> Reference:
    authors = _json_authors(item)
    number = _safe_int(item.get("number"))
    rec = _safe_int(item.get("rec_number")) or number or fallback_index
    rid = str(item.get("id", f"manual-{fallback_index}"))
    return Reference(
        id=rid,
        rec_number=rec,
        number=number,
        ref_type=str(item.get("type", item.get("ref_type", "generic"))),
        authors=authors,
        title=str(item.get("title", "")),
        container_title=str(item.get("container_title", item.get("container-title", item.get("journal", "")))),
        book_title=str(item.get("book_title", "")),
        year=normalize_year(str(item.get("year", ""))),
        volume=str(item.get("volume", "")),
        issue=str(item.get("issue", "")),
        pages=str(item.get("pages", item.get("page", ""))),
        publisher=str(item.get("publisher", "")),
        place=str(item.get("place", "")),
        doi=_normalize_doi(str(item.get("doi", item.get("DOI", "")))),
        pmid=str(item.get("pmid", item.get("PMID", ""))),
        url=str(item.get("url", item.get("URL", ""))),
        raw_text=str(item.get("raw_text", "")),
        source="manual_mapping",
        parse_confidence="high",
    )


def apply_reference_overrides(refs: List[Reference], mapping: Mapping[str, Any]) -> List[Reference]:
    overrides = mapping.get("reference_overrides", []) if isinstance(mapping, Mapping) else []
    result = [copy.deepcopy(r) for r in refs]
    for i, item in enumerate(overrides, 1):
        if not isinstance(item, Mapping):
            continue
        manual = reference_from_mapping(item, i)
        match_idx: Optional[int] = None
        for j, ref in enumerate(result):
            if manual.id and manual.id == ref.id:
                match_idx = j
                break
            if manual.number is not None and manual.number == ref.number:
                match_idx = j
                break
            if manual.doi and manual.doi.casefold() == ref.doi.casefold():
                match_idx = j
                break
        if match_idx is None:
            result.append(manual)
        else:
            merged = merge_reference(result[match_idx], manual)
            merged.id = manual.id or merged.id
            merged.number = manual.number if manual.number is not None else merged.number
            merged.rec_number = manual.rec_number or merged.rec_number
            result[match_idx] = merged
    return result


class ReferenceIndex:
    def __init__(self, refs: Sequence[Reference]):
        self.refs = list(refs)
        self.by_id = {r.id: r for r in refs}
        self.by_number: Dict[int, List[Reference]] = {}
        self.by_rec: Dict[int, List[Reference]] = {}
        self.by_author_year: Dict[Tuple[str, str], List[Reference]] = {}
        for r in refs:
            if r.number is not None:
                self.by_number.setdefault(r.number, []).append(r)
            self.by_rec.setdefault(r.rec_number, []).append(r)
            if r.first_author_key() and r.year_key():
                self.by_author_year.setdefault((r.first_author_key(), r.year_key()), []).append(r)

    def resolve_ids(self, ids: Sequence[Any]) -> Tuple[List[Reference], str]:
        out: List[Reference] = []
        for ident in ids:
            ref: Optional[Reference] = None
            if isinstance(ident, int) or (isinstance(ident, str) and ident.isdigit()):
                num = int(ident)
                matches = self.by_number.get(num, []) or self.by_rec.get(num, [])
                if len(matches) == 1:
                    ref = matches[0]
                elif len(matches) > 1:
                    return [], f"reference identifier {ident} is ambiguous"
            else:
                ref = self.by_id.get(str(ident))
            if ref is None:
                return [], f"reference identifier not found: {ident}"
            if ref.id not in {x.id for x in out}:
                out.append(ref)
        return out, ""

    def resolve_numbers(self, numbers: Sequence[int], allow_unknown: bool = False) -> Tuple[List[Reference], str]:
        out: List[Reference] = []
        for n in numbers:
            matches = self.by_number.get(n, [])
            if len(matches) == 1:
                out.append(matches[0])
            elif len(matches) > 1:
                return [], f"reference number {n} is duplicated"
            elif allow_unknown:
                placeholder = Reference(
                    id=f"placeholder-{n}", rec_number=n, number=n, ref_type="generic", title=f"Unresolved reference {n}", raw_text=f"[{n}]", source="placeholder"
                )
                out.append(placeholder)
            else:
                return [], f"reference number not found: {n}"
        return out, ""

    def resolve_author_year(self, author_text: str, year: str) -> Tuple[List[Reference], str, List[str]]:
        first, second = author_keys_from_citation(author_text)
        year_key = normalize_year(year)
        candidates = self.by_author_year.get((first, year_key), []) if first and year_key else []
        if second and len(candidates) > 1:
            narrowed = [r for r in candidates if r.second_author_key() == second]
            if narrowed:
                candidates = narrowed
        if len(candidates) == 1:
            return [candidates[0]], "", []
        if not candidates:
            return [], f"no reference matched author/year: {author_text} {year}", self.suggest(author_text, year)
        return [], f"ambiguous author/year: {author_text} {year}", [r.id for r in candidates]

    def suggest(self, author_text: str, year: str) -> List[str]:
        first, _ = author_keys_from_citation(author_text)
        y = normalize_year(year)
        scored: List[Tuple[float, str]] = []
        for r in self.refs:
            score = difflib.SequenceMatcher(None, first, r.first_author_key()).ratio() if first and r.first_author_key() else 0.0
            if y and r.year_key() == y:
                score += 0.35
            if score >= 0.45:
                scored.append((score, r.id))
        return [rid for _, rid in sorted(scored, reverse=True)[:5]]


def author_keys_from_citation(text: str) -> Tuple[str, str]:
    cleaned = normalize_unicode(text)
    cleaned = re.sub(r"(?i)\bet\s+al\.?|\bwith\b|\s+등|\s+외", "", cleaned)
    parts = re.split(r"(?i)\s+(?:and|&)\s+|\s+및\s+|,", cleaned)
    parts = [normalize_name(p) for p in parts if normalize_name(p)]
    return (parts[0] if parts else "", parts[1] if len(parts) > 1 else "")


def expand_numbers(body: str) -> List[int]:
    body = normalize_unicode(body).replace("；", ";").replace("，", ",")
    body = re.sub(r"[–—−]", "-", body)
    nums: List[int] = []
    for piece in re.split(r"[,;]", body):
        piece = piece.strip()
        if not piece:
            continue
        if "-" in piece:
            left, right = [x.strip() for x in piece.split("-", 1)]
            if left.isdigit() and right.isdigit():
                a, b = int(left), int(right)
                if a <= b and b - a <= 500:
                    nums.extend(range(a, b + 1))
                else:
                    nums.extend([a, b])
        elif piece.isdigit():
            nums.append(int(piece))
    seen: set[int] = set()
    return [n for n in nums if not (n in seen or seen.add(n))]


def range_is_protected(atoms: Sequence[TextAtom], start: int, end: int) -> bool:
    return any(a.protected and a.start < end and a.end > start for a in atoms)


def range_is_superscript(atoms: Sequence[TextAtom], start: int, end: int, text: str) -> bool:
    covered = 0
    for atom in atoms:
        lo, hi = max(start, atom.start), min(end, atom.end)
        if lo >= hi:
            continue
        segment = text[lo:hi]
        if any(not ch.isspace() and ch not in ",;，；-–—−" for ch in segment) and not atom.superscript:
            return False
        if any(ch.isdigit() for ch in segment):
            if not atom.superscript:
                return False
            covered += sum(ch.isdigit() for ch in segment)
    return covered > 0


def manual_override_for_candidate(
    mapping: Mapping[str, Any], part: str, paragraph_index: int, text: str, start: int, end: int
) -> Optional[Mapping[str, Any]]:
    overrides = mapping.get("citation_overrides", []) if isinstance(mapping, Mapping) else []
    for item in overrides:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("part", part)) != part:
            continue
        if _safe_int(item.get("paragraph_index")) not in {None, paragraph_index}:
            continue
        exact = str(item.get("exact_text", item.get("text", "")))
        if exact and exact != text[start:end]:
            continue
        item_start = _safe_int(item.get("start"))
        item_end = _safe_int(item.get("end"))
        if item_start is not None and item_start != start:
            continue
        if item_end is not None and item_end != end:
            continue
        return item
    global_map = mapping.get("global_text_mappings", {}) if isinstance(mapping, Mapping) else {}
    if isinstance(global_map, Mapping) and text[start:end] in global_map:
        return {"reference_ids": global_map[text[start:end]]}
    return None


def looks_like_author_year_group(content: str, index: ReferenceIndex) -> bool:
    """Conservatively distinguish citations from ordinary year parentheticals."""
    segments = [normalize_space(x) for x in re.split(r"[;；]", content) if normalize_space(x)]
    if not segments:
        return False
    known_first_authors = {key[0] for key in index.by_author_year}
    for segment in segments:
        ym = YEAR_IN_SEGMENT_RE.search(segment)
        if not ym:
            return False
        author_text = segment[: ym.start()].strip(" ,")
        if not author_text or len(author_text) > 160:
            return False
        first, _ = author_keys_from_citation(author_text)
        known = bool(first and first in known_first_authors)
        comma_year = bool(re.search(r",\s*(?:18|19|20)\d{2}[a-z]?\b", segment, re.I))
        connector = bool(re.search(r"(?i)\bet\s+al\.?\b|\b(?:and|with)\b|&|\s(?:등|외)\b", author_text))
        compact_name = bool(
            re.match(r"^[A-ZÀ-ÖØ-Þ가-힣]", author_text)
            and len(re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ가-힣]+", author_text)) <= 10
            and not re.search(r"[=:]", author_text)
        )
        if not (known or connector or (comma_year and compact_name)):
            return False
    return True


def looks_like_narrative_author(author_text: str, index: ReferenceIndex, suggestions: Sequence[str]) -> bool:
    first, _ = author_keys_from_citation(author_text)
    known = any(key[0] == first for key in index.by_author_year) if first else False
    connector = bool(re.search(r"(?i)\bet\s+al\.?\b|\b(?:and|with)\b|&|\s(?:등|외)\b", author_text))
    return known or connector or bool(suggestions)


def resolve_author_year_group(content: str, index: ReferenceIndex) -> Tuple[List[Reference], str, List[str]]:
    refs: List[Reference] = []
    suggestions: List[str] = []
    for segment in re.split(r"[;；]", content):
        segment = normalize_space(segment)
        ym = YEAR_IN_SEGMENT_RE.search(segment)
        if not ym:
            return [], f"author-year segment has no year: {segment}", suggestions
        author_text = segment[: ym.start()].strip(" ,")
        if not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ가-힣]", author_text):
            return [], f"author-year segment has no recognizable author: {segment}", suggestions
        matched, reason, sugg = index.resolve_author_year(author_text, ym.group(1))
        if not matched:
            suggestions.extend(sugg)
            return [], reason, sorted(set(suggestions))
        for r in matched:
            if r.id not in {x.id for x in refs}:
                refs.append(r)
    return refs, "", sorted(set(suggestions))


def detect_candidates_in_paragraph(
    part: str,
    paragraph_index: int,
    p: etree._Element,
    index: ReferenceIndex,
    mapping: Mapping[str, Any],
    citation_mode: str,
    allow_unknown_numeric: bool,
    initial_field_depth: int = 0,
) -> List[CitationCandidate]:
    text, atoms = paragraph_atoms(p, initial_field_depth=initial_field_depth)
    if not text:
        return []
    candidates: List[CitationCandidate] = []

    def add(start: int, end: int, kind: str, refs: Sequence[Reference], numbers: Sequence[int] = (), reason: str = "", suggestions: Sequence[str] = ()) -> None:
        if start >= end or range_is_protected(atoms, start, end):
            return
        c = CitationCandidate(part, paragraph_index, text, start, end, text[start:end], kind)
        c.reference_ids = [r.id for r in refs]
        c.numbers = list(numbers)
        c.status = "resolved" if refs else "unresolved"
        c.reason = reason
        c.suggestions = list(suggestions)
        manual = manual_override_for_candidate(mapping, part, paragraph_index, text, start, end)
        if manual is not None:
            ids = manual.get("reference_ids", manual.get("references", []))
            if not isinstance(ids, list):
                ids = [ids]
            manual_refs, manual_reason = index.resolve_ids(ids)
            if manual_refs:
                c.reference_ids = [r.id for r in manual_refs]
                c.status = "resolved"
                c.reason = "resolved by manual mapping"
            else:
                c.status = "unresolved"
                c.reason = manual_reason
        candidates.append(c)

    mode_allows = lambda kind: citation_mode in {"auto", "all"} or citation_mode == kind or (citation_mode == "numeric" and kind in {"numeric", "superscript"})

    if mode_allows("temporary"):
        for m in TEMP_CITATION_RE.finditer(text):
            rec = int(m.group(1))
            refs, reason = index.resolve_ids([rec])
            add(m.start(), m.end(), "temporary", refs, [rec], reason)

    if mode_allows("numeric") or mode_allows("superscript"):
        for m in NUMERIC_CITATION_RE.finditer(text):
            pairs = {"[": "]", "(": ")", "［": "］", "（": "）"}
            if pairs.get(m.group("open")) != m.group("close"):
                continue
            nums = expand_numbers(m.group("body"))
            if not nums:
                continue
            refs, reason = index.resolve_numbers(nums, allow_unknown_numeric)
            # Unresolved numeric ranges in prose and table cells are commonly
            # measurements (for example "range, 0-7" or "38 (34-46)"), not
            # citations.  Do not let those block an otherwise valid conversion.
            if not refs and re.search(r"[-–—−]", m.group("body")):
                prefix = text[max(0, m.start() - 36):m.start()]
                looks_like_measurement = (
                    0 in nums
                    or m.start() <= 16 and re.match(r"\s*\d", text)
                    or re.search(r"(?i)(?:range|mean|median|iqr|sd|se|ci|confidence interval)\s*[,=:]?\s*$", prefix)
                )
                if looks_like_measurement:
                    continue
            kind = "superscript" if range_is_superscript(atoms, m.start(), m.end(), text) else "numeric"
            if kind == "numeric" and not mode_allows("numeric"):
                continue
            add(m.start(), m.end(), kind, refs, nums, reason)

        # Bare superscript citations without brackets.
        sup_re = re.compile(r"(?<!\d)(\d+(?:\s*[-–—−]\s*\d+)?(?:\s*[,;，；]\s*\d+(?:\s*[-–—−]\s*\d+)?)*)")
        for m in sup_re.finditer(text):
            if not range_is_superscript(atoms, m.start(), m.end(), text):
                continue
            nums = expand_numbers(m.group(1))
            refs, reason = index.resolve_numbers(nums, allow_unknown_numeric)
            # Word often stores adjacent superscript citations in separate runs
            # (for example a hyperlink run followed by an inserted run).  The
            # visible text then looks like "11" although it means citations 1
            # and 1.  Recover the atom-level citations when the combined number
            # cannot resolve but each numeric atom resolves independently.
            if not refs:
                split_atoms = [
                    atom
                    for atom in atoms
                    if atom.superscript
                    and atom.start >= m.start()
                    and atom.end <= m.end()
                    and re.fullmatch(r"\d{1,4}", atom.text or "")
                ]
                split_refs = []
                for atom in split_atoms:
                    atom_nums = expand_numbers(atom.text)
                    atom_refs, atom_reason = index.resolve_numbers(atom_nums, allow_unknown_numeric)
                    if len(atom_nums) != 1 or not atom_refs:
                        split_refs = []
                        break
                    split_refs.append((atom, atom_refs, atom_nums, atom_reason))
                split_text = "".join(item[0].text for item in split_refs)
                if len(split_refs) > 1 and split_text == m.group(1).replace(" ", ""):
                    for atom, atom_refs, atom_nums, atom_reason in split_refs:
                        add(atom.start, atom.end, "superscript", atom_refs, atom_nums, atom_reason)
                    continue
            add(m.start(), m.end(), "superscript", refs, nums, reason)

    if mode_allows("author-year"):
        for m in PAREN_CONTENT_RE.finditer(text):
            content = m.group(1)
            if not YEAR_IN_SEGMENT_RE.search(content) or not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ가-힣]", content):
                continue
            if not looks_like_author_year_group(content, index):
                continue
            refs, reason, suggestions = resolve_author_year_group(content, index)
            add(m.start(), m.end(), "author-year", refs, reason=reason, suggestions=suggestions)
        for m in NARRATIVE_RE.finditer(text):
            refs, reason, suggestions = index.resolve_author_year(m.group("authors"), m.group("year"))
            if not refs and not looks_like_narrative_author(m.group("authors"), index, suggestions):
                continue
            add(m.start(), m.end(), "author-year", refs, reason=reason, suggestions=suggestions)

    # Explicit manual ranges can add a citation that no detector recognized.
    for item in mapping.get("citation_overrides", []) if isinstance(mapping, Mapping) else []:
        if not isinstance(item, Mapping) or str(item.get("part", part)) != part:
            continue
        if _safe_int(item.get("paragraph_index")) != paragraph_index:
            continue
        start, end = _safe_int(item.get("start")), _safe_int(item.get("end"))
        exact = str(item.get("exact_text", item.get("text", "")))
        if start is None and exact:
            occurrence = _safe_int(item.get("occurrence")) or 1
            found = -1
            pos = 0
            for _ in range(occurrence):
                found = text.find(exact, pos)
                if found < 0:
                    break
                pos = found + len(exact)
            if found >= 0:
                start, end = found, found + len(exact)
        if start is None or end is None or start < 0 or end > len(text) or start >= end:
            continue
        if any(c.start == start and c.end == end for c in candidates):
            continue
        ids = item.get("reference_ids", item.get("references", []))
        if not isinstance(ids, list):
            ids = [ids]
        refs, reason = index.resolve_ids(ids)
        add(start, end, "manual", refs, reason=reason)

    # Resolve overlaps by priority, then longest range. Temporary/manual and EndNote-like groups win.
    priority = {"manual": 100, "temporary": 90, "author-year": 80, "numeric": 70, "superscript": 60}
    selected: List[CitationCandidate] = []
    for c in sorted(candidates, key=lambda x: (-priority.get(x.kind, 0), -(x.end - x.start), x.start)):
        if any(c.start < s.end and c.end > s.start for s in selected):
            continue
        selected.append(c)
    ordered = sorted(selected, key=lambda x: x.start)
    coalesced: List[CitationCandidate] = []
    for candidate in ordered:
        if coalesced:
            previous = coalesced[-1]
            if (
                previous.end == candidate.start
                and previous.kind == candidate.kind
                and previous.reference_ids == candidate.reference_ids
                and previous.text == candidate.text
            ):
                previous.end = candidate.end
                previous.text = previous.paragraph_text[previous.start:previous.end]
                continue
        coalesced.append(candidate)
    return coalesced


def _clone_shallow(node: etree._Element) -> etree._Element:
    new = etree.Element(node.tag, attrib=dict(node.attrib))
    new.text = node.text if not len(node) else None
    new.tail = None
    return new


def _visible_leaf_text(node: etree._Element) -> Optional[str]:
    if is_hidden_or_deleted(node):
        return None
    if node.tag == W + "t":
        return node.text or ""
    return VISIBLE_SINGLETONS.get(node.tag)


def node_visible_length(node: etree._Element) -> int:
    if is_hidden_or_deleted(node):
        return 0
    if node.tag == W + "p":
        # A nested paragraph belongs to a text box and is handled separately.
        return 0
    if node.tag == W + "t":
        return len(node.text or "")
    if node.tag in VISIBLE_SINGLETONS:
        return 1
    return sum(node_visible_length(ch) for ch in node)


def _zero_region(node: etree._Element, cursor: int, start: int, end: int) -> int:
    # 0 before, 1 selected, 2 after.
    fld_type = node.get(W + "fldCharType", "") if node.tag == W + "fldChar" else ""
    closing = node.tag in CLOSING_ZERO_TAGS or fld_type == "end"
    opening = node.tag in OPENING_ZERO_TAGS or fld_type in {"begin", "separate"}
    if cursor < start:
        return 0
    if cursor > end:
        return 2
    if cursor == start and closing:
        return 0
    if cursor == end and opening:
        return 2
    if cursor == end and not closing:
        return 2
    return 1


def _partition_element(
    node: etree._Element, cursor: int, start: int, end: int
) -> Tuple[Optional[etree._Element], Optional[etree._Element], Optional[etree._Element], int]:
    if is_hidden_or_deleted(node):
        region = _zero_region(node, cursor, start, end)
        vals: List[Optional[etree._Element]] = [None, None, None]
        vals[region] = copy.deepcopy(node)
        return vals[0], vals[1], vals[2], cursor

    if node.tag == W + "t":
        text = node.text or ""
        a, b = cursor, cursor + len(text)
        cuts = [max(a, min(b, start)), max(a, min(b, end))]
        pieces = [text[: cuts[0] - a], text[cuts[0] - a : cuts[1] - a], text[cuts[1] - a :]]
        out: List[Optional[etree._Element]] = []
        for piece in pieces:
            if piece == "":
                out.append(None)
            else:
                n = _clone_shallow(node)
                n.text = piece
                if piece[0].isspace() or piece[-1].isspace():
                    n.set(XML_SPACE, "preserve")
                out.append(n)
        return out[0], out[1], out[2], b

    if node.tag in VISIBLE_SINGLETONS:
        region = 0 if cursor < start else 1 if cursor < end else 2
        vals: List[Optional[etree._Element]] = [None, None, None]
        vals[region] = copy.deepcopy(node)
        return vals[0], vals[1], vals[2], cursor + 1

    if node.tag == W + "p":
        region = _zero_region(node, cursor, start, end)
        vals: List[Optional[etree._Element]] = [None, None, None]
        vals[region] = copy.deepcopy(node)
        return vals[0], vals[1], vals[2], cursor

    if not len(node):
        region = _zero_region(node, cursor, start, end)
        vals = [None, None, None]
        vals[region] = copy.deepcopy(node)
        return vals[0], vals[1], vals[2], cursor

    property_children = [ch for ch in node if ch.tag in PROPERTY_TAGS]
    region_children: List[List[etree._Element]] = [[], [], []]
    had_nonproperty = False
    cur = cursor
    for child in node:
        if child.tag in PROPERTY_TAGS:
            continue
        had_nonproperty = True
        b, s, a, cur = _partition_element(child, cur, start, end)
        if b is not None:
            region_children[0].append(b)
        if s is not None:
            region_children[1].append(s)
        if a is not None:
            region_children[2].append(a)

    nonempty = [bool(chs) for chs in region_children]
    if node.tag in UNSAFE_SPLIT_TAGS and sum(nonempty) > 1:
        raise UnsafeBoundaryError("citation boundary would split a Word content control")

    out_nodes: List[Optional[etree._Element]] = [None, None, None]
    for region, children in enumerate(region_children):
        if not children:
            continue
        clone = _clone_shallow(node)
        clone.text = node.text
        for prop in property_children:
            clone.append(copy.deepcopy(prop))
        for child in children:
            clone.append(child)
        out_nodes[region] = clone

    if not had_nonproperty:
        region = _zero_region(node, cursor, start, end)
        out_nodes[region] = copy.deepcopy(node)
    return out_nodes[0], out_nodes[1], out_nodes[2], cur


def _content_children(container: etree._Element) -> List[etree._Element]:
    return [ch for ch in container if ch.tag not in PROPERTY_TAGS]


def _descend_target(child: etree._Element) -> Optional[etree._Element]:
    if child.tag in DESCENDABLE_INLINE:
        return child
    if child.tag == W + "sdt":
        return child.find(W + "sdtContent")
    return None


def wrap_range_with_nodes(
    container: etree._Element,
    start: int,
    end: int,
    prefix_nodes: Sequence[etree._Element],
    suffix_nodes: Sequence[etree._Element],
) -> None:
    total = sum(node_visible_length(ch) for ch in _content_children(container))
    if start < 0 or end > total or start >= end:
        raise UnsafeBoundaryError(f"invalid citation range {start}:{end} for container length {total}")

    cursor = 0
    for child in _content_children(container):
        length = node_visible_length(child)
        child_start, child_end = cursor, cursor + length
        if length and start >= child_start and end <= child_end:
            target = _descend_target(child)
            if target is not None:
                wrap_range_with_nodes(target, start - child_start, end - child_start, prefix_nodes, suffix_nodes)
                return
        cursor = child_end

    before: List[etree._Element] = []
    selected: List[etree._Element] = []
    after: List[etree._Element] = []
    cur = 0
    for child in _content_children(container):
        b, s, a, cur = _partition_element(child, cur, start, end)
        if b is not None:
            before.append(b)
        if s is not None:
            selected.append(s)
        if a is not None:
            after.append(a)
    if not selected:
        raise UnsafeBoundaryError("citation range did not select visible Word content")

    props = [copy.deepcopy(ch) for ch in container if ch.tag in PROPERTY_TAGS]
    for ch in list(container):
        container.remove(ch)
    for prop in props:
        container.append(prop)
    for ch in before:
        container.append(ch)
    for n in prefix_nodes:
        container.append(copy.deepcopy(n))
    for ch in selected:
        container.append(ch)
    for n in suffix_nodes:
        container.append(copy.deepcopy(n))
    for ch in after:
        container.append(ch)


def make_run() -> etree._Element:
    return etree.Element(W + "r")


def make_fldchar_run(kind: str, flddata: Optional[str] = None) -> etree._Element:
    run = make_run()
    fld = etree.SubElement(run, W + "fldChar")
    fld.set(W + "fldCharType", kind)
    if flddata is not None:
        data = etree.SubElement(fld, W + "fldData")
        data.set(XML_SPACE, "preserve")
        data.text = flddata
    return run


def make_instr_run(text: str) -> etree._Element:
    run = make_run()
    instr = etree.SubElement(run, W + "instrText")
    instr.set(XML_SPACE, "preserve")
    instr.text = text
    return run


def endnote_ref_type(ref: Reference) -> Tuple[str, str]:
    typ = ref.ref_type.casefold().replace("-", "_")
    if typ in {"journal_article", "article_journal", "article"}:
        return "Journal Article", "17"
    if typ in {"book_section", "chapter"}:
        return "Book Section", "5"
    if typ == "book":
        return "Book", "6"
    if typ in {"conference_paper", "proceedings_article"}:
        return "Conference Paper", "47"
    if typ in {"webpage", "web_page"}:
        return "Web Page", "12"
    return "Unpublished Work", "34"


def subelement_text(parent: etree._Element, tag: str, value: str) -> Optional[etree._Element]:
    if not value:
        return None
    el = etree.SubElement(parent, tag)
    el.text = value
    return el


def build_record_element(
    ref: Reference,
    db_id: str,
    timestamp: str,
    *,
    include_library_metadata: bool = False,
    database_name: str = "Generated EndNote Library.enl",
) -> etree._Element:
    """Build one EndNote XML ``record`` in canonical field order.

    EndNote Generated XML uses an ordered record content model.  Only fields
    represented by :class:`Reference` are emitted, but their order follows the
    EndNote export order so the standalone XML is accepted by strict importers
    as well as EndNote itself.  ``database`` and ``source-app`` are included for
    standalone library exports and omitted from compact traveling-library
    payloads embedded in Word fields.
    """
    record = etree.Element("record")
    if include_library_metadata:
        database = etree.SubElement(
            record,
            "database",
            name=database_name,
            path=database_name,
        )
        database.text = database_name
        source_app = etree.SubElement(
            record,
            "source-app",
            name="EndNote Field Code Converter",
            version=TOOL_VERSION,
        )
        source_app.text = "EndNote Field Code Converter"

    subelement_text(record, "rec-number", str(ref.rec_number))
    foreign = etree.SubElement(record, "foreign-keys")
    key_attributes = {"app": "EN", "db-id": db_id}
    # Word traveling-library records normally include a timestamp. Standalone
    # EndNote Generated XML exports normally do not, so omit it there for closer
    # compatibility with EndNote's exported XML structure.
    if not include_library_metadata:
        key_attributes["timestamp"] = timestamp
    key = etree.SubElement(foreign, "key", **key_attributes)
    key.text = str(ref.rec_number)
    name, code = endnote_ref_type(ref)
    rt = etree.SubElement(record, "ref-type", name=name)
    rt.text = code

    if ref.authors:
        contributors = etree.SubElement(record, "contributors")
        authors = etree.SubElement(contributors, "authors")
        for author in ref.authors:
            subelement_text(authors, "author", author.display())

    titles = etree.SubElement(record, "titles")
    subelement_text(titles, "title", ref.title or ref.raw_text or f"Reference {ref.number or ref.rec_number}")
    container = ref.container_title or ref.book_title
    subelement_text(titles, "secondary-title", container)
    if container:
        periodical = etree.SubElement(record, "periodical")
        subelement_text(periodical, "full-title", container)

    subelement_text(record, "pages", ref.pages)
    subelement_text(record, "volume", ref.volume)
    subelement_text(record, "number", ref.issue)
    if ref.year:
        dates = etree.SubElement(record, "dates")
        subelement_text(dates, "year", ref.year)
    subelement_text(record, "pub-location", ref.place)
    subelement_text(record, "publisher", ref.publisher)
    subelement_text(record, "accession-num", ref.pmid)
    subelement_text(record, "electronic-resource-num", ref.doi)
    subelement_text(record, "label", ref.id)
    if ref.url:
        urls = etree.SubElement(record, "urls")
        related = etree.SubElement(urls, "related-urls")
        subelement_text(related, "url", ref.url)
    if ref.raw_text:
        subelement_text(record, "custom1", "Original reference: " + ref.raw_text)
    if ref.number is not None:
        subelement_text(record, "custom2", f"Document reference number: {ref.number}")
    return record


def build_endnote_payload(refs: Sequence[Reference], display: str, document_hash: str, timestamp: str) -> str:
    root = etree.Element("EndNote")
    db_id = hashlib.sha256((document_hash + "|endnote-fieldcode-converter").encode("utf-8")).hexdigest()[:44]
    for i, ref in enumerate(refs):
        cite = etree.SubElement(root, "Cite")
        if ref.authors:
            subelement_text(cite, "Author", ref.authors[0].family or ref.authors[0].display())
        subelement_text(cite, "Year", ref.year)
        subelement_text(cite, "RecNum", str(ref.rec_number))
        if i == 0:
            subelement_text(cite, "DisplayText", display)
        cite.append(build_record_element(ref, db_id, timestamp))
    return etree.tostring(root, encoding="unicode", with_tail=False)



def build_endnote_library_xml(refs: Sequence[Reference], document_hash: str, timestamp: str) -> bytes:
    """Create an EndNote Generated XML transfer file.

    EndNote's native .enl/.Data library is proprietary and version-dependent.  The
    generated XML is the documented cross-version transfer format that EndNote can
    import into a newly created or existing library.
    """
    root = etree.Element("xml")
    records = etree.SubElement(root, "records")
    db_id = hashlib.sha256((document_hash + "|endnote-library-export").encode("utf-8")).hexdigest()[:44]
    database_name = "Generated EndNote Library.enl"
    for ref in refs:
        records.append(
            build_record_element(
                ref,
                db_id,
                timestamp,
                include_library_metadata=True,
                database_name=database_name,
            )
        )
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def _single_line(value: str) -> str:
    return normalize_space((value or "").replace("\r", " ").replace("\n", " "))


def build_endnote_import_text(refs: Sequence[Reference]) -> bytes:
    """Create UTF-8 EndNote Import tagged text with an .enw extension."""
    lines: List[str] = []
    for ref in refs:
        type_name, _ = endnote_ref_type(ref)
        lines.append(f"%0 {type_name}")
        for author in ref.authors:
            lines.append(f"%A {_single_line(author.display())}")
        if ref.year:
            lines.append(f"%D {_single_line(ref.year)}")
        title = ref.title or ref.raw_text or f"Reference {ref.number or ref.rec_number}"
        lines.append(f"%T {_single_line(title)}")
        container = ref.container_title or ref.book_title
        if container:
            tag = "%B" if ref.ref_type in {"book", "book_section"} else "%J"
            lines.append(f"{tag} {_single_line(container)}")
        if ref.volume:
            lines.append(f"%V {_single_line(ref.volume)}")
        if ref.issue:
            lines.append(f"%N {_single_line(ref.issue)}")
        if ref.pages:
            lines.append(f"%P {_single_line(ref.pages)}")
        if ref.publisher:
            lines.append(f"%I {_single_line(ref.publisher)}")
        if ref.place:
            lines.append(f"%C {_single_line(ref.place)}")
        if ref.doi:
            lines.append(f"%R {_single_line(ref.doi)}")
        if ref.url:
            lines.append(f"%U {_single_line(ref.url)}")
        if ref.pmid:
            lines.append(f"%M {_single_line(ref.pmid)}")
        lines.append(f"%F {_single_line(ref.id)}")
        lines.append(f"%1 Source record number: {ref.rec_number}")
        if ref.number is not None:
            lines.append(f"%2 Document reference number: {ref.number}")
        if ref.raw_text:
            lines.append(f"%Z Original reference: {_single_line(ref.raw_text)}")
        lines.append("")
    text = "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    return text.encode("utf-8-sig")


def _ris_type(ref: Reference) -> str:
    typ = ref.ref_type.casefold().replace("-", "_")
    if typ in {"journal_article", "article_journal", "article"}:
        return "JOUR"
    if typ == "book":
        return "BOOK"
    if typ in {"book_section", "chapter"}:
        return "CHAP"
    if typ in {"conference_paper", "proceedings_article"}:
        return "CPAPER"
    if typ in {"webpage", "web_page"}:
        return "ELEC"
    return "GEN"


def _split_ris_pages(pages: str) -> Tuple[str, str]:
    value = _single_line(pages).replace("–", "-").replace("—", "-")
    match = re.match(r"^([^\s-]+)\s*-\s*([^\s-]+)$", value)
    if match:
        return match.group(1), match.group(2)
    return value, ""


def build_ris_library(refs: Sequence[Reference]) -> bytes:
    """Create a UTF-8 RIS fallback export."""
    lines: List[str] = []
    for ref in refs:
        lines.append(f"TY  - {_ris_type(ref)}")
        lines.append(f"ID  - {_single_line(ref.id)}")
        for author in ref.authors:
            lines.append(f"AU  - {_single_line(author.display())}")
        if ref.year:
            lines.append(f"PY  - {_single_line(ref.year)}")
        title = ref.title or ref.raw_text or f"Reference {ref.number or ref.rec_number}"
        lines.append(f"TI  - {_single_line(title)}")
        container = ref.container_title or ref.book_title
        if container:
            tag = "T2" if ref.ref_type in {"book", "book_section"} else "JO"
            lines.append(f"{tag}  - {_single_line(container)}")
        if ref.volume:
            lines.append(f"VL  - {_single_line(ref.volume)}")
        if ref.issue:
            lines.append(f"IS  - {_single_line(ref.issue)}")
        if ref.pages:
            sp, ep = _split_ris_pages(ref.pages)
            lines.append(f"SP  - {sp}")
            if ep:
                lines.append(f"EP  - {ep}")
        if ref.publisher:
            lines.append(f"PB  - {_single_line(ref.publisher)}")
        if ref.place:
            lines.append(f"CY  - {_single_line(ref.place)}")
        if ref.doi:
            lines.append(f"DO  - {_single_line(ref.doi)}")
        if ref.url:
            lines.append(f"UR  - {_single_line(ref.url)}")
        if ref.pmid:
            lines.append(f"AN  - {_single_line(ref.pmid)}")
        lines.append(f"N1  - Source record number: {ref.rec_number}")
        if ref.number is not None:
            lines.append(f"N1  - Document reference number: {ref.number}")
        if ref.raw_text:
            lines.append(f"N2  - Original reference: {_single_line(ref.raw_text)}")
        lines.append("ER  -")
        lines.append("")
    text = "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    return text.encode("utf-8-sig")


def build_library_artifacts(
    refs: Sequence[Reference],
    formats: Sequence[str],
    document_hash: str,
    timestamp: str,
) -> Dict[str, bytes]:
    artifacts: Dict[str, bytes] = {}
    for fmt in formats:
        if fmt == "xml":
            artifacts[fmt] = build_endnote_library_xml(refs, document_hash, timestamp)
        elif fmt == "enw":
            artifacts[fmt] = build_endnote_import_text(refs)
        elif fmt == "ris":
            artifacts[fmt] = build_ris_library(refs)
        else:
            raise ConversionError(f"Unsupported library export format: {fmt}")
    return artifacts


def _validate_parsed_library_refs(parsed: Sequence[Reference], expected: Sequence[Reference], fmt: str) -> List[str]:
    errors: List[str] = []
    if len(parsed) != len(expected):
        errors.append(f"record count mismatch: expected {len(expected)}, got {len(parsed)}")
        return errors
    for pos, (actual, wanted) in enumerate(zip(parsed, expected), 1):
        if wanted.title and normalize_title(actual.title) != normalize_title(wanted.title):
            errors.append(f"record {pos} title mismatch")
        if wanted.year and normalize_year(actual.year) != normalize_year(wanted.year):
            errors.append(f"record {pos} year mismatch")
        if wanted.doi and _normalize_doi(actual.doi) != _normalize_doi(wanted.doi):
            errors.append(f"record {pos} DOI mismatch")
        if wanted.pmid and actual.pmid != wanted.pmid:
            errors.append(f"record {pos} PMID mismatch")
        if wanted.number is not None and actual.number != wanted.number:
            errors.append(f"record {pos} document-reference-number mismatch")
        if wanted.authors and actual.authors and actual.first_author_key() != wanted.first_author_key():
            errors.append(f"record {pos} first-author mismatch")
    return errors


def validate_library_artifacts(artifacts: Mapping[str, bytes], refs: Sequence[Reference]) -> Dict[str, Any]:
    reports: Dict[str, Any] = {}
    overall = True
    for fmt, data in artifacts.items():
        try:
            text = data.decode("utf-8-sig")
            if fmt == "xml":
                parsed = parse_endnote_xml(text, "generated-library.xml")
            elif fmt == "enw":
                parsed = parse_enw(text, "generated-library.enw")
            elif fmt == "ris":
                parsed = parse_ris(text, "generated-library.ris")
            else:
                raise ConversionError(f"Unsupported validation format: {fmt}")
            errors = _validate_parsed_library_refs(parsed, refs, fmt)
            ok = not errors
            reports[fmt] = {
                "ok": ok,
                "records": len(parsed),
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "errors": errors,
            }
        except Exception as exc:
            ok = False
            reports[fmt] = {
                "ok": False,
                "records": 0,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "errors": [str(exc)],
            }
        overall = overall and ok
    return {"ok": overall, "formats": reports, "expected_records": len(refs)}


def endnote_import_guide_ko(library_names: Mapping[str, str]) -> bytes:
    xml_name = library_names.get("xml", "생성되지 않음")
    enw_name = library_names.get("enw", "생성되지 않음")
    ris_name = library_names.get("ris", "생성되지 않음")
    text = f"""EndNote 라이브러리 가져오기 안내

1. 권장 파일
- {xml_name}: 주 라이브러리 이전 파일입니다. EndNote에서 "File > Import > File"을 선택하고 Import Option을 "EndNote Generated XML"로 지정하십시오.
- {enw_name}: EndNote Import 형식입니다. EndNote가 설치된 환경에서는 직접 열거나 "EndNote Import" 필터로 가져올 수 있습니다.
- {ris_name}: 다른 서지관리 프로그램과의 호환을 위한 RIS 대체 파일입니다. Import Option은 "Reference Manager (RIS)"를 사용하십시오.

2. 네이티브 EndNote 라이브러리 만들기
EndNote에서 "File > New"로 빈 라이브러리를 만든 다음 위 XML 파일을 가져오십시오. EndNote가 네이티브 .enl 파일과 같은 이름의 .Data 폴더를 생성합니다. 두 항목은 항상 함께 보관해야 합니다.

3. Word 원고와 연결 확인
동봉된 변환 DOCX를 Microsoft Word에서 열고 EndNote 탭의 "Update Citations and Bibliography"를 실행하십시오. 필요한 경우 "Export Traveling Library"로 문서 내 레코드를 새 라이브러리에 다시 회수할 수 있습니다.

4. 주의
이 패키지는 네이티브 .enl 파일을 위조하지 않습니다. .enl/.Data는 EndNote 버전별 데이터베이스 형식이므로 EndNote 자체에서 생성해야 합니다. XML, ENW, RIS에는 PDF 첨부파일이 포함되지 않습니다.
"""
    return text.encode("utf-8")

def encode_flddata(xml_text: str) -> str:
    encoded = base64.encodebytes(xml_text.encode("utf-8")).decode("ascii")
    return encoded.rstrip("\n")


def citation_field_nodes(refs: Sequence[Reference], display: str, document_hash: str, timestamp: str) -> Tuple[List[etree._Element], List[etree._Element]]:
    payload = build_endnote_payload(refs, display, document_hash, timestamp)
    data = encode_flddata(payload)
    prefix = [
        make_fldchar_run("begin", data),
        make_instr_run(" ADDIN EN.CITE "),
        make_fldchar_run("begin", data),
        make_instr_run(" ADDIN EN.CITE.DATA "),
        make_fldchar_run("end"),
        make_fldchar_run("separate"),
    ]
    suffix = [make_fldchar_run("end")]
    return prefix, suffix


def bibliography_scope(paragraph: etree._Element) -> Optional[etree._Element]:
    """Find the nearest container in which a multi-paragraph field can safely span."""
    cur = paragraph.getparent()
    while cur is not None:
        if cur.tag in {W + "tc", W + "txbxContent", W + "sdtContent", W + "body"}:
            return cur
        cur = cur.getparent()
    return None


def insert_bibliography_field(document_root: etree._Element, section: ReferenceSection) -> Tuple[bool, str]:
    instrs = [el.text or "" for el in document_root.iter(W + "instrText")]
    if any("ADDIN EN.REFLIST" in text for text in instrs):
        return False, "an ADDIN EN.REFLIST field already exists"
    paragraphs = list(document_root.iter(W + "p"))
    if not section.paragraph_indices:
        return False, "the reference section has no non-empty reference paragraphs"
    refs = [paragraphs[i] for i in section.paragraph_indices if 0 <= i < len(paragraphs)]
    if len(refs) != len(section.paragraph_indices):
        return False, "a reference paragraph index became invalid"
    scopes = [bibliography_scope(p) for p in refs]
    first_scope = scopes[0] if scopes else None
    if first_scope is None or any(scope is not first_scope for scope in scopes):
        return False, "reference paragraphs cross table cells or other incompatible Word containers"
    first = refs[0]
    last = refs[-1]
    first_props = [ch for ch in first if ch.tag == W + "pPr"]
    insert_at = 1 if first_props else 0
    for node in [make_fldchar_run("begin"), make_instr_run(" ADDIN EN.REFLIST "), make_fldchar_run("separate")]:
        first.insert(insert_at, node)
        insert_at += 1
    last.append(make_fldchar_run("end"))
    return True, "inserted"


def field_sequence_validation(root: etree._Element, part: str) -> Dict[str, Any]:
    stack: List[Dict[str, Any]] = []
    begins = separates = ends = 0
    errors: List[str] = []
    for el in root.iter():
        if el.tag != W + "fldChar":
            continue
        kind = el.get(W + "fldCharType", "")
        if kind == "begin":
            begins += 1
            stack.append({"separate": False})
        elif kind == "separate":
            separates += 1
            if not stack:
                errors.append("field separator without begin")
            else:
                stack[-1]["separate"] = True
        elif kind == "end":
            ends += 1
            if not stack:
                errors.append("field end without begin")
            else:
                stack.pop()
    if stack:
        errors.append(f"{len(stack)} unclosed field(s)")
    return {"part": part, "begin": begins, "separate": separates, "end": ends, "balanced": not errors and begins == ends, "errors": errors}


def validate_flddata(root: etree._Element, part: str) -> Dict[str, Any]:
    total = 0
    endnote_total = 0
    endnote_valid = 0
    non_endnote_total = 0
    invalid_endnote = 0
    records = 0
    errors: List[str] = []
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    for fld in root.iter(W + "fldData"):
        total += 1
        text = "".join((fld.text or "").split())
        try:
            decoded = base64.b64decode(text, validate=True)
        except Exception:
            # w:fldData is a general Word mechanism; unrelated custom fields
            # are preserved but are not interpreted as EndNote payloads.
            non_endnote_total += 1
            continue
        try:
            payload = etree.fromstring(decoded, parser)
        except Exception as exc:
            if b"EndNote" in decoded:
                invalid_endnote += 1
                errors.append(f"invalid EndNote fldData #{total}: XML parse failed: {exc}")
            else:
                non_endnote_total += 1
            continue
        if payload.tag != "EndNote":
            non_endnote_total += 1
            continue
        endnote_total += 1
        try:
            cites = payload.findall("Cite")
            if not cites:
                raise ValueError("missing Cite")
            for cite in cites:
                record = cite.find("record")
                if cite.find("RecNum") is None or record is None:
                    raise ValueError("missing RecNum or record")
                if record.find("rec-number") is None or record.find("foreign-keys/key") is None:
                    raise ValueError("record is missing rec-number or foreign key")
                if record.find("ref-type") is None or record.find("titles/title") is None:
                    raise ValueError("record is missing ref-type or title")
            records += len(cites)
            endnote_valid += 1
        except Exception as exc:
            invalid_endnote += 1
            errors.append(f"invalid EndNote fldData #{total}: {exc}")
    return {
        "part": part,
        "flddata_total": total,
        "endnote_flddata_total": endnote_total,
        "endnote_flddata_valid": endnote_valid,
        "non_endnote_flddata_total": non_endnote_total,
        "invalid_endnote_flddata": invalid_endnote,
        "records": records,
        "errors": errors,
    }


def generated_field_count(root: etree._Element) -> Dict[str, int]:
    instr = [el.text or "" for el in root.iter(W + "instrText")]
    return {
        "cite": sum(1 for t in instr if t.strip() == "ADDIN EN.CITE"),
        "cite_data": sum(1 for t in instr if t.strip() == "ADDIN EN.CITE.DATA"),
        "reflist": sum(1 for t in instr if t.strip() == "ADDIN EN.REFLIST"),
    }


def validate_staged_docx(
    staged_path: str,
    original_package: DocxPackage,
    original_snapshots: Mapping[str, Dict[str, Any]],
    changed_parts: Sequence[str],
    expected_new_citations: int,
    expected_bibliography_inserted: bool,
) -> Dict[str, Any]:
    staged_package = DocxPackage(staged_path)
    staged_map = staged_package.data_map()
    original_map = original_package.data_map()
    unchanged_errors: List[str] = []
    changed_set = set(changed_parts)
    for name, data in original_map.items():
        if name not in changed_set and staged_map.get(name) != data:
            unchanged_errors.append(name)

    original_roots = story_parts(original_package)
    roots = story_parts(staged_package)
    snapshot_errors: List[str] = []
    style_errors: List[str] = []
    field_reports: List[Dict[str, Any]] = []
    data_reports: List[Dict[str, Any]] = []
    original_field_reports: Dict[str, Dict[str, Any]] = {}
    original_data_reports: Dict[str, Dict[str, Any]] = {}
    counts = {"cite": 0, "cite_data": 0, "reflist": 0}
    original_counts = {"cite": 0, "cite_data": 0, "reflist": 0}

    for part, root in original_roots.items():
        original_field_reports[part] = field_sequence_validation(root, part)
        original_data_reports[part] = validate_flddata(root, part)
        c = generated_field_count(root)
        for key in original_counts:
            original_counts[key] += c[key]

    for part, root in roots.items():
        if part in original_snapshots:
            snap = part_snapshot(root)
            orig = original_snapshots[part]
            if snap["texts"] != orig["texts"]:
                snapshot_errors.append(part)
            if snap["style_digests"] != orig["style_digests"]:
                style_errors.append(part)
        fr = field_sequence_validation(root, part)
        dr = validate_flddata(root, part)
        field_reports.append(fr)
        data_reports.append(dr)
        c = generated_field_count(root)
        for key in counts:
            counts[key] += c[key]

    field_error_regressions: List[Dict[str, Any]] = []
    for report in field_reports:
        original = original_field_reports.get(report["part"], {"errors": []})
        if report["errors"] != original.get("errors", []):
            field_error_regressions.append(
                {"part": report["part"], "before": original.get("errors", []), "after": report["errors"]}
            )

    original_endnote_total = sum(r["endnote_flddata_total"] for r in original_data_reports.values())
    staged_endnote_total = sum(r["endnote_flddata_total"] for r in data_reports)
    original_invalid_endnote = sum(r["invalid_endnote_flddata"] for r in original_data_reports.values())
    staged_invalid_endnote = sum(r["invalid_endnote_flddata"] for r in data_reports)
    expected_counts = {
        "cite": original_counts["cite"] + expected_new_citations,
        "cite_data": original_counts["cite_data"] + expected_new_citations,
        "reflist": original_counts["reflist"] + (1 if expected_bibliography_inserted else 0),
    }
    expected_endnote_total = original_endnote_total + expected_new_citations * 2
    count_errors = {key: {"expected": expected_counts[key], "actual": counts[key]} for key in counts if counts[key] != expected_counts[key]}

    ok = (
        not unchanged_errors
        and not snapshot_errors
        and not style_errors
        and not field_error_regressions
        and not count_errors
        and staged_endnote_total == expected_endnote_total
        and staged_invalid_endnote == original_invalid_endnote
    )
    return {
        "ok": ok,
        "unchanged_member_payload_errors": unchanged_errors,
        "visible_text_errors": snapshot_errors,
        "character_style_errors": style_errors,
        "field_sequences": field_reports,
        "field_error_regressions": field_error_regressions,
        "field_data": data_reports,
        "field_counts_before": original_counts,
        "field_counts": counts,
        "expected_field_counts": expected_counts,
        "field_count_errors": count_errors,
        "endnote_flddata_before": original_endnote_total,
        "endnote_flddata_after": staged_endnote_total,
        "expected_endnote_flddata": expected_endnote_total,
        "invalid_endnote_flddata_before": original_invalid_endnote,
        "invalid_endnote_flddata_after": staged_invalid_endnote,
        "expected_new_citations": expected_new_citations,
        "expected_bibliography_inserted": expected_bibliography_inserted,
    }


def validate_mapping_structure(obj: Mapping[str, Any]) -> None:
    allowed = {"version", "reference_section", "reference_overrides", "citation_overrides", "global_text_mappings"}
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise ConversionError(f"Manual mapping has unsupported top-level key(s): {', '.join(unknown)}")
    if obj.get("version") != 1:
        raise ConversionError("Manual mapping version must be the integer 1")

    section = obj.get("reference_section", {})
    if not isinstance(section, Mapping):
        raise ConversionError("reference_section must be a JSON object")
    for key in ("heading_paragraph_index", "start_paragraph_index", "end_paragraph_index"):
        if key in section and (_safe_int(section[key]) is None or int(section[key]) < 0):
            raise ConversionError(f"reference_section.{key} must be a non-negative integer")
    if "start_paragraph_index" in section and "end_paragraph_index" in section:
        if int(section["start_paragraph_index"]) > int(section["end_paragraph_index"]):
            raise ConversionError("reference_section start_paragraph_index must not exceed end_paragraph_index")

    refs = obj.get("reference_overrides", [])
    if not isinstance(refs, list):
        raise ConversionError("reference_overrides must be a JSON array")
    for i, item in enumerate(refs):
        if not isinstance(item, Mapping):
            raise ConversionError(f"reference_overrides[{i}] must be a JSON object")
        if not normalize_space(str(item.get("id", ""))):
            raise ConversionError(f"reference_overrides[{i}].id is required")
        for key in ("number", "rec_number"):
            if key in item and (_safe_int(item[key]) is None or int(item[key]) < 1):
                raise ConversionError(f"reference_overrides[{i}].{key} must be a positive integer")
        if "authors" in item and not isinstance(item["authors"], list):
            raise ConversionError(f"reference_overrides[{i}].authors must be a JSON array")

    citations = obj.get("citation_overrides", [])
    if not isinstance(citations, list):
        raise ConversionError("citation_overrides must be a JSON array")
    for i, item in enumerate(citations):
        if not isinstance(item, Mapping):
            raise ConversionError(f"citation_overrides[{i}] must be a JSON object")
        part = str(item.get("part", ""))
        if not re.match(r"^word/.+\.xml$", part):
            raise ConversionError(f"citation_overrides[{i}].part must name a word/*.xml story part")
        pidx = _safe_int(item.get("paragraph_index"))
        if pidx is None or pidx < 0:
            raise ConversionError(f"citation_overrides[{i}].paragraph_index must be a non-negative integer")
        ids = item.get("reference_ids", item.get("references"))
        if not isinstance(ids, list) or not ids:
            raise ConversionError(f"citation_overrides[{i}].reference_ids must be a non-empty array")
        start, end = _safe_int(item.get("start")), _safe_int(item.get("end"))
        exact = str(item.get("exact_text", item.get("text", "")))
        if start is None and not exact:
            raise ConversionError(f"citation_overrides[{i}] requires start/end or exact_text")
        if start is not None:
            if end is None or start < 0 or end <= start:
                raise ConversionError(f"citation_overrides[{i}] has an invalid start/end range")
        occurrence = _safe_int(item.get("occurrence"))
        if "occurrence" in item and (occurrence is None or occurrence < 1):
            raise ConversionError(f"citation_overrides[{i}].occurrence must be a positive integer")

    global_map = obj.get("global_text_mappings", {})
    if not isinstance(global_map, Mapping):
        raise ConversionError("global_text_mappings must be a JSON object")
    for key, ids in global_map.items():
        if not str(key) or not isinstance(ids, list) or not ids:
            raise ConversionError("Every global_text_mappings entry must have non-empty text and a non-empty identifier array")


def load_mapping(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {}
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise ConversionError(f"Could not read manual mapping JSON: {path}") from exc
    if not isinstance(obj, dict):
        raise ConversionError("Manual mapping must be a JSON object")
    # Version-less mappings from the original handover are interpreted as v1.
    obj.setdefault("version", 1)
    validate_mapping_structure(obj)
    return obj


def citation_template(unresolved: Sequence[CitationCandidate]) -> Dict[str, Any]:
    return {
        "version": 1,
        "citation_overrides": [
            {
                "part": c.part,
                "paragraph_index": c.paragraph_index,
                "start": c.start,
                "end": c.end,
                "exact_text": c.text,
                "reference_ids": c.suggestions[:1],
            }
            for c in unresolved
        ],
        "reference_overrides": [],
    }


def report_path_for(options: ConversionOptions, output_path: str) -> str:
    return options.report_path or str(Path(output_path).with_suffix(Path(output_path).suffix + ".report.json"))


def write_json_atomic(path: str, obj: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(temp_path, target)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def ensure_output_policy(options: ConversionOptions, output_path: str) -> Tuple[str, Optional[str]]:
    input_abs = os.path.abspath(options.input_path)
    output_abs = os.path.abspath(output_path)
    backup_path: Optional[str] = None
    if options.analyze_only:
        return output_abs, None
    if input_abs == output_abs:
        if not options.in_place:
            raise ConversionError("Refusing to overwrite the input without --in-place")
        if options.backup:
            backup_path = output_path + ".pre-endnote.bak"
            if os.path.exists(backup_path) and not options.force:
                raise ConversionError(f"Backup already exists: {backup_path}; use --force to replace it")
    elif os.path.exists(output_path) and not options.force:
        raise ConversionError(f"Output already exists: {output_path}; use --force to replace it")
    return output_abs, backup_path


def default_output(input_path: str) -> str:
    p = Path(input_path)
    return str(p.with_name(p.stem + "_EndNote" + p.suffix))


def ensure_report_policy(options: ConversionOptions, report_path: str, input_path: str, output_path: str) -> str:
    report_abs = os.path.abspath(report_path)
    if report_abs in {os.path.abspath(input_path), os.path.abspath(output_path)}:
        raise ConversionError("Report path must be different from the input and output DOCX paths")
    if os.path.exists(report_abs) and not options.force:
        raise ConversionError(f"Report already exists: {report_abs}; use --force to replace it")
    return report_abs



def normalize_library_formats(values: Sequence[str]) -> List[str]:
    requested = [str(v).strip().casefold() for v in values if str(v).strip()]
    if not requested or "all" in requested:
        return list(SUPPORTED_LIBRARY_FORMATS)
    unknown = sorted(set(requested) - set(SUPPORTED_LIBRARY_FORMATS))
    if unknown:
        raise ConversionError(f"Unsupported library export format(s): {', '.join(unknown)}")
    return [fmt for fmt in SUPPORTED_LIBRARY_FORMATS if fmt in requested]


def default_library_base(output_path: str) -> str:
    p = Path(output_path)
    return str(p.with_name(p.stem + "_Library"))


def default_bundle_path(output_path: str) -> str:
    p = Path(output_path)
    return str(p.with_name(p.stem + "_Package.zip"))


def artifact_output_plan(
    options: ConversionOptions,
    input_path: str,
    output_path: str,
    report_path: str,
    backup_path: Optional[str],
) -> Dict[str, Any]:
    formats = normalize_library_formats(options.library_formats) if options.export_library_files else []
    library_paths: Dict[str, str] = {}
    if formats:
        base = os.path.abspath(options.library_base_path or default_library_base(output_path))
        suffix = Path(base).suffix.casefold()
        if suffix in {".enl", ".enlx", ".enlp"}:
            raise ConversionError(
                "--library-base cannot target a native .enl/.enlx/.enlp file. "
                "The converter generates EndNote XML/ENW/RIS transfer files; create the native library inside EndNote."
            )
        if suffix in {".xml", ".enw", ".ris"}:
            base = str(Path(base).with_suffix(""))
        library_paths = {fmt: base + "." + fmt for fmt in formats}

    bundle_path = None
    if options.create_bundle:
        bundle_path = os.path.abspath(options.bundle_path or default_bundle_path(output_path))
        if Path(bundle_path).suffix.casefold() != ".zip":
            raise ConversionError("Bundle filename must end in .zip")
    elif options.bundle_path:
        raise ConversionError("--bundle cannot be combined with --no-bundle")

    named_paths: Dict[str, str] = {
        "input": os.path.abspath(input_path),
        "output": os.path.abspath(output_path),
        "report": os.path.abspath(report_path),
    }
    if backup_path:
        named_paths["backup"] = os.path.abspath(backup_path)
    for fmt, path in library_paths.items():
        named_paths[f"library_{fmt}"] = os.path.abspath(path)
    if bundle_path:
        named_paths["bundle"] = os.path.abspath(bundle_path)

    by_path: Dict[str, List[str]] = {}
    for label, path in named_paths.items():
        by_path.setdefault(os.path.normcase(path), []).append(label)
    collisions = {path: labels for path, labels in by_path.items() if len(labels) > 1}
    allowed_in_place = options.in_place and os.path.normcase(os.path.abspath(input_path)) == os.path.normcase(os.path.abspath(output_path))
    if allowed_in_place:
        key = os.path.normcase(os.path.abspath(input_path))
        if set(collisions.get(key, [])) == {"input", "output"}:
            collisions.pop(key, None)
    if collisions:
        detail = "; ".join(", ".join(labels) for labels in collisions.values())
        raise ConversionError(f"Output artifact paths must be distinct; collision among: {detail}")

    if not options.analyze_only:
        for label, path in named_paths.items():
            if label in {"input", "output", "report", "backup"}:
                continue
            if os.path.exists(path) and not options.force:
                raise ConversionError(f"{label.replace('_', ' ').title()} already exists: {path}; use --force to replace it")

    return {
        "formats": formats,
        "library_paths": library_paths,
        "bundle_path": bundle_path,
    }


def stage_bytes(final_path: str, data: bytes, suffix: str = ".staging") -> str:
    target = Path(final_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=target.name + ".", suffix=suffix, dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        return temp_path
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def stage_json(final_path: str, obj: Mapping[str, Any]) -> str:
    payload = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return stage_bytes(final_path, payload, suffix=".staging.json")


def copy_atomic(source_path: str, target_path: str) -> None:
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=target.name + ".", suffix=".copying", dir=str(target.parent))
    os.close(fd)
    try:
        shutil.copy2(source_path, temp_path)
        os.replace(temp_path, target_path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def commit_staged_files(pairs: Sequence[Tuple[str, str]]) -> None:
    """Commit multiple adjacent staging files with rollback of replaced outputs."""
    rollbacks: Dict[str, Optional[str]] = {}
    committed: List[str] = []
    try:
        for staged, final in pairs:
            if not staged or not os.path.exists(staged):
                raise ConversionError(f"Missing staging artifact for {final}")
            Path(final).parent.mkdir(parents=True, exist_ok=True)
            rollback: Optional[str] = None
            if os.path.exists(final):
                fd, rollback = tempfile.mkstemp(
                    prefix=Path(final).name + ".",
                    suffix=".rollback",
                    dir=str(Path(final).parent),
                )
                os.close(fd)
                os.remove(rollback)
                os.replace(final, rollback)
            rollbacks[final] = rollback
            os.replace(staged, final)
            committed.append(final)
    except Exception:
        for final in reversed(committed):
            try:
                if os.path.exists(final):
                    os.remove(final)
            except OSError:
                pass
            rollback = rollbacks.get(final)
            if rollback and os.path.exists(rollback):
                os.replace(rollback, final)
        for final, rollback in rollbacks.items():
            if final not in committed and rollback and os.path.exists(rollback):
                os.replace(rollback, final)
        raise
    else:
        for rollback in rollbacks.values():
            if rollback and os.path.exists(rollback):
                os.remove(rollback)


def _bundle_zipinfo(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


def build_bundle_staging(
    bundle_path: str,
    file_entries: Sequence[Tuple[str, str, str]],
    byte_entries: Mapping[str, Tuple[bytes, str]],
    record_count: int,
) -> Tuple[str, Dict[str, Any]]:
    payloads: Dict[str, Tuple[bytes, str]] = {}
    for archive_name, source_path, purpose in file_entries:
        if archive_name in payloads:
            raise ConversionError(f"Duplicate bundle member name: {archive_name}")
        payloads[archive_name] = (Path(source_path).read_bytes(), purpose)
    for archive_name, item in byte_entries.items():
        if archive_name in payloads:
            raise ConversionError(f"Duplicate bundle member name: {archive_name}")
        payloads[archive_name] = item

    manifest_files = []
    for name in sorted(payloads):
        data, purpose = payloads[name]
        manifest_files.append(
            {
                "name": name,
                "purpose": purpose,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    manifest = {
        "schema_version": 1,
        "tool_version": TOOL_VERSION,
        "reference_records": record_count,
        "native_endnote_library_generated": False,
        "native_library_note": "Import the EndNote XML into EndNote to create the native .enl and .Data pair.",
        "files": manifest_files,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sums_bytes = (
        "".join(f"{item['sha256']}  {item['name']}\n" for item in manifest_files)
    ).encode("utf-8")

    target = Path(bundle_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, staged = tempfile.mkstemp(prefix=target.name + ".", suffix=".staging.zip", dir=str(target.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zout:
            for name in sorted(payloads):
                zout.writestr(_bundle_zipinfo(name), payloads[name][0])
            zout.writestr(_bundle_zipinfo("PACKAGE_MANIFEST.json"), manifest_bytes)
            zout.writestr(_bundle_zipinfo("SHA256SUMS.txt"), sums_bytes)
        return staged, manifest
    except Exception:
        if os.path.exists(staged):
            os.remove(staged)
        raise


def validate_bundle_zip(path: str, expected_records: int) -> Dict[str, Any]:
    errors: List[str] = []
    checked = 0
    try:
        with zipfile.ZipFile(path, "r") as zin:
            bad = zin.testzip()
            if bad:
                errors.append(f"CRC failure: {bad}")
            names = zin.namelist()
            if len(names) != len(set(names)):
                errors.append("duplicate ZIP member names")
            for name in names:
                normalized = name.replace("\\", "/")
                if (
                    not normalized
                    or normalized.startswith("/")
                    or re.match(r"^[A-Za-z]:/", normalized)
                    or ".." in PurePosixPath(normalized).parts
                ):
                    errors.append(f"unsafe ZIP member path: {name}")
            native_members = [
                name for name in names if Path(name).suffix.casefold() in {".enl", ".enlx", ".enlp"}
            ]
            if native_members:
                errors.append("bundle contains an unsupported fabricated native EndNote library")
            if "PACKAGE_MANIFEST.json" not in names:
                errors.append("PACKAGE_MANIFEST.json missing")
                manifest: Mapping[str, Any] = {}
            else:
                manifest = json.loads(zin.read("PACKAGE_MANIFEST.json").decode("utf-8"))
            if "SHA256SUMS.txt" not in names:
                errors.append("SHA256SUMS.txt missing")
            if manifest.get("reference_records") != expected_records:
                errors.append("manifest reference count mismatch")
            if manifest.get("native_endnote_library_generated") is not False:
                errors.append("manifest native-library flag must be false")

            manifest_items = manifest.get("files", [])
            if not isinstance(manifest_items, list):
                errors.append("manifest files must be an array")
                manifest_items = []
            manifest_names: List[str] = []
            expected_sums: Dict[str, str] = {}
            for item in manifest_items:
                if not isinstance(item, Mapping):
                    errors.append("manifest file entry must be an object")
                    continue
                name = str(item.get("name", ""))
                manifest_names.append(name)
                if name not in names:
                    errors.append(f"manifest member missing: {name}")
                    continue
                data = zin.read(name)
                if len(data) != item.get("bytes"):
                    errors.append(f"size mismatch: {name}")
                actual_hash = hashlib.sha256(data).hexdigest()
                expected_hash = str(item.get("sha256", ""))
                expected_sums[name] = expected_hash
                if actual_hash != expected_hash:
                    errors.append(f"SHA-256 mismatch: {name}")
                checked += 1

            if len(manifest_names) != len(set(manifest_names)):
                errors.append("duplicate manifest file names")
            allowed_names = set(manifest_names) | {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt"}
            extra_names = sorted(set(names) - allowed_names)
            if extra_names:
                errors.append("unmanifested ZIP members: " + ", ".join(extra_names))

            if "SHA256SUMS.txt" in names:
                parsed_sums: Dict[str, str] = {}
                for line_no, line in enumerate(
                    zin.read("SHA256SUMS.txt").decode("utf-8").splitlines(), 1
                ):
                    if not line.strip():
                        continue
                    match = re.match(r"^([0-9a-fA-F]{64})  (.+)$", line)
                    if not match:
                        errors.append(f"invalid SHA256SUMS line {line_no}")
                        continue
                    digest, name = match.group(1).lower(), match.group(2)
                    if name in parsed_sums:
                        errors.append(f"duplicate SHA256SUMS entry: {name}")
                    parsed_sums[name] = digest
                if parsed_sums != expected_sums:
                    errors.append("SHA256SUMS.txt does not exactly match PACKAGE_MANIFEST.json")
    except Exception as exc:
        errors.append(str(exc))
    return {
        "ok": not errors,
        "checked_manifest_members": checked,
        "expected_records": expected_records,
        "errors": errors,
        "bytes": os.path.getsize(path) if os.path.exists(path) else 0,
        "sha256": sha256_file(path) if os.path.exists(path) else "",
    }

def analyze_or_convert(options: ConversionOptions) -> ConversionResult:
    started = time.time()
    input_path = os.path.abspath(options.input_path)
    if not os.path.isfile(input_path):
        raise ConversionError(f"Input file not found: {input_path}")
    if Path(input_path).suffix.casefold() != ".docx":
        raise ConversionError("Input filename must end in .docx")
    output_path = os.path.abspath(options.output_path or default_output(input_path))
    if Path(output_path).suffix.casefold() != ".docx":
        raise ConversionError("Output filename must end in .docx")
    output_path, backup_path = ensure_output_policy(options, output_path)
    report_path = ensure_report_policy(options, report_path_for(options, output_path), input_path, output_path)
    artifact_plan = artifact_output_plan(options, input_path, output_path, report_path, backup_path)

    package = DocxPackage(input_path)
    if package.has_digital_signature():
        raise ConversionError(
            "The DOCX contains an XML digital signature. Converting it would invalidate the signature; use an unsigned working copy."
        )
    roots = story_parts(package)
    snapshots = {name: part_snapshot(root) for name, root in roots.items()}
    input_hash = sha256_file(input_path)
    timestamp = str(int(os.path.getmtime(input_path)))
    mapping = load_mapping(options.mapping_path)

    document_root = roots["word/document.xml"]
    section = locate_reference_section(document_root, mapping, options.references_heading)
    doc_refs, reference_para_indices = parse_document_references(document_root, section)
    external_refs: List[Reference] = []
    for path in options.metadata_paths:
        external_refs.extend(parse_metadata_file(path))
    refs, merge_events = merge_external_metadata(doc_refs, external_refs)
    refs = apply_reference_overrides(refs, mapping)

    # Ensure deterministic unique IDs and record numbers.
    seen_ids: set[str] = set()
    seen_rec: set[int] = set()
    next_rec = max([r.rec_number for r in refs] + [0]) + 1
    for i, ref in enumerate(refs, 1):
        if not ref.id or ref.id in seen_ids:
            ref.id = f"ref-{ref.number or i}-{i}"
        seen_ids.add(ref.id)
        if ref.rec_number in seen_rec:
            ref.rec_number = next_rec
            next_rec += 1
        seen_rec.add(ref.rec_number)
    index = ReferenceIndex(refs)

    all_candidates: List[CitationCandidate] = []
    reference_set = set(reference_para_indices)
    for part, root in roots.items():
        paragraphs = list(root.iter(W + "p"))
        initial_depths = paragraph_initial_field_depths(root)
        for p_idx, p in enumerate(paragraphs):
            if part == "word/document.xml" and p_idx in reference_set:
                continue
            all_candidates.extend(
                detect_candidates_in_paragraph(
                    part,
                    p_idx,
                    p,
                    index,
                    mapping,
                    options.citation_mode,
                    options.convert_unknown_numeric,
                    initial_field_depth=initial_depths.get(id(p), 0),
                )
            )

    unresolved = [c for c in all_candidates if c.status != "resolved"]
    resolved = [c for c in all_candidates if c.status == "resolved"]
    existing_counts = {"cite": 0, "cite_data": 0, "reflist": 0}
    for root in roots.values():
        c = generated_field_count(root)
        for k in existing_counts:
            existing_counts[k] += c[k]

    report: Dict[str, Any] = {
        "schema_version": 2,
        "tool_version": TOOL_VERSION,
        "input": input_path,
        "input_sha256": input_hash,
        "output": None if options.analyze_only else output_path,
        "strict": options.strict,
        "citation_mode": options.citation_mode,
        "reference_section": dataclasses.asdict(section) if section else None,
        "references": [r.to_report() for r in refs],
        "metadata_merge_events": merge_events,
        "citations": [c.to_report() for c in all_candidates],
        "summary": {
            "references": len(refs),
            "citation_candidates": len(all_candidates),
            "resolved_citations": len(resolved),
            "unresolved_citations": len(unresolved),
            "existing_endnote_citations": existing_counts["cite"],
            "existing_endnote_bibliographies": existing_counts["reflist"],
            "library_export_formats": list(artifact_plan["formats"]),
        },
        "manual_mapping_template": citation_template(unresolved),
        "validation": None,
        "library_exports": {
            "enabled": bool(artifact_plan["formats"]),
            "formats": list(artifact_plan["formats"]),
            "paths": dict(artifact_plan["library_paths"]),
            "validation": None,
            "native_endnote_library_generated": False,
            "native_library_creation": "Import the generated EndNote XML into EndNote to create the native .enl and .Data pair.",
        },
        "bundle": {
            "enabled": bool(artifact_plan["bundle_path"]),
            "path": artifact_plan["bundle_path"],
            "validation": None,
        },
        "warnings": [],
        "elapsed_seconds": None,
    }

    if not refs:
        report["warnings"].append(
            "No structured references were found. Provide external metadata or reference_overrides in a mapping JSON."
        )
    if section is None:
        report["warnings"].append(
            "No references heading was found; bibliography field insertion is unavailable unless reference_section is specified in mapping JSON."
        )
    if unresolved and options.strict:
        report["status"] = "blocked_unresolved_citations"
        report["elapsed_seconds"] = round(time.time() - started, 3)
        write_json_atomic(report_path, report)
        return ConversionResult(False, None, report_path, report)

    if options.analyze_only:
        report["status"] = "analysis_complete"
        report["elapsed_seconds"] = round(time.time() - started, 3)
        write_json_atomic(report_path, report)
        return ConversionResult(True, None, report_path, report)

    changed_parts: set[str] = set()
    inserted = 0
    insertion_failures: List[CitationCandidate] = []
    by_part_para: Dict[Tuple[str, int], List[CitationCandidate]] = {}
    for c in resolved:
        by_part_para.setdefault((c.part, c.paragraph_index), []).append(c)
    for (part, p_idx), candidates in by_part_para.items():
        root = roots[part]
        paragraphs = list(root.iter(W + "p"))
        if p_idx >= len(paragraphs):
            for c in candidates:
                c.status = "unresolved"
                c.reason = "paragraph index changed before insertion"
                insertion_failures.append(c)
            continue
        p = paragraphs[p_idx]
        original_xml = etree.tostring(p)
        local_inserted = 0
        try:
            for c in sorted(candidates, key=lambda x: x.start, reverse=True):
                matched_refs, reason = index.resolve_ids(c.reference_ids)
                if not matched_refs:
                    raise UnsafeBoundaryError(reason)
                prefix, suffix = citation_field_nodes(matched_refs, c.text, input_hash, timestamp)
                wrap_range_with_nodes(p, c.start, c.end, prefix, suffix)
                c.status = "converted"
                local_inserted += 1
            inserted += local_inserted
            changed_parts.add(part)
        except Exception as exc:
            replacement = etree.fromstring(original_xml)
            parent = p.getparent()
            if parent is not None:
                parent.replace(p, replacement)
            for c in candidates:
                c.status = "unresolved"
                c.reason = f"safe OOXML insertion failed and paragraph was rolled back: {exc}"
                insertion_failures.append(c)

    if insertion_failures and options.strict:
        report["citations"] = [c.to_report() for c in all_candidates]
        report["summary"]["unresolved_citations"] = len(unresolved) + len(insertion_failures)
        report["manual_mapping_template"] = citation_template(unresolved + insertion_failures)
        report["status"] = "blocked_unsafe_ooxml_boundary"
        report["elapsed_seconds"] = round(time.time() - started, 3)
        write_json_atomic(report_path, report)
        return ConversionResult(False, None, report_path, report)

    bibliography_inserted = False
    bibliography_reason = "disabled by option" if not options.bibliography_field else "reference section unavailable"
    if options.bibliography_field and section and section.paragraph_indices:
        bibliography_inserted, bibliography_reason = insert_bibliography_field(document_root, section)
        if bibliography_inserted:
            changed_parts.add("word/document.xml")
        elif "already exists" not in bibliography_reason:
            report["warnings"].append(f"Bibliography field was not inserted: {bibliography_reason}.")

    replacements = {part: serialize_xml(roots[part]) for part in changed_parts}
    out_dir = os.path.dirname(output_path) or "."
    os.makedirs(out_dir, exist_ok=True)
    fd, staged_docx = tempfile.mkstemp(prefix=Path(output_path).name + ".", suffix=".staging.docx", dir=out_dir)
    os.close(fd)
    staged_paths: List[str] = [staged_docx]
    staged_library: Dict[str, str] = {}
    staged_report = ""
    staged_bundle = ""

    try:
        package.write(staged_docx, replacements)
        validation = validate_staged_docx(
            staged_docx,
            package,
            snapshots,
            sorted(changed_parts),
            inserted,
            bibliography_inserted,
        )
        report["validation"] = validation
        if not validation["ok"]:
            report["status"] = "validation_failed"
            report["elapsed_seconds"] = round(time.time() - started, 3)
            write_json_atomic(report_path, report)
            return ConversionResult(False, None, report_path, report)

        # Reopen and parse after validation to catch disk/package faults.
        reopened = DocxPackage(staged_docx)
        _ = story_parts(reopened)

        library_bytes: Dict[str, bytes] = {}
        if artifact_plan["formats"]:
            library_bytes = build_library_artifacts(refs, artifact_plan["formats"], input_hash, timestamp)
            library_validation = validate_library_artifacts(library_bytes, refs)
            report["library_exports"]["validation"] = library_validation
            if not library_validation["ok"]:
                report["status"] = "library_validation_failed"
                report["elapsed_seconds"] = round(time.time() - started, 3)
                write_json_atomic(report_path, report)
                return ConversionResult(False, None, report_path, report)
            for fmt, data in library_bytes.items():
                staged = stage_bytes(artifact_plan["library_paths"][fmt], data, suffix=f".staging.{fmt}")
                staged_library[fmt] = staged
                staged_paths.append(staged)
        else:
            report["library_exports"]["validation"] = {"ok": True, "formats": {}, "expected_records": len(refs)}

        report["citations"] = [c.to_report() for c in all_candidates]
        final_unresolved = sum(c.status == "unresolved" for c in all_candidates)
        report["summary"].update(
            {
                "converted_citations": inserted,
                "unresolved_citations": final_unresolved,
                "skipped_unresolved_citations": final_unresolved if not options.strict else 0,
                "bibliography_field_inserted": bibliography_inserted,
                "bibliography_field_reason": bibliography_reason,
                "changed_story_parts": sorted(changed_parts),
                "backup": backup_path,
                "library_records": len(refs),
                "library_files_created": len(staged_library),
                "bundle_created": bool(artifact_plan["bundle_path"]),
            }
        )
        report["status"] = "converted"
        report["output"] = output_path
        report["output_sha256"] = sha256_file(staged_docx)
        report["library_exports"]["sha256"] = {
            fmt: sha256_file(staged) for fmt, staged in staged_library.items()
        }
        report["elapsed_seconds"] = round(time.time() - started, 3)

        staged_report = stage_json(report_path, report)
        staged_paths.append(staged_report)

        if artifact_plan["bundle_path"]:
            guide_names = {fmt: Path(path).name for fmt, path in artifact_plan["library_paths"].items()}
            guide = endnote_import_guide_ko(guide_names)
            file_entries: List[Tuple[str, str, str]] = [
                (Path(output_path).name, staged_docx, "EndNote-field DOCX manuscript"),
                (Path(report_path).name, staged_report, "conversion and validation report"),
            ]
            for fmt in artifact_plan["formats"]:
                file_entries.append(
                    (
                        Path(artifact_plan["library_paths"][fmt]).name,
                        staged_library[fmt],
                        f"EndNote library transfer file ({fmt.upper()})",
                    )
                )
            byte_entries = {
                "ENDNOTE_IMPORT_GUIDE_KO.txt": (guide, "Korean EndNote import instructions"),
            }

            staged_bundle, _ = build_bundle_staging(
                artifact_plan["bundle_path"], file_entries, byte_entries, len(refs)
            )
            staged_paths.append(staged_bundle)
            first_bundle_validation = validate_bundle_zip(staged_bundle, len(refs))
            if not first_bundle_validation["ok"]:
                report["bundle"]["validation"] = first_bundle_validation
                report["status"] = "bundle_validation_failed"
                report["elapsed_seconds"] = round(time.time() - started, 3)
                write_json_atomic(report_path, report)
                return ConversionResult(False, None, report_path, report)

            # Store a stable validation summary in the report, then rebuild the
            # bundle so the report inside the ZIP matches the committed report.
            report["bundle"]["validation"] = {
                "ok": True,
                "checked_manifest_members": first_bundle_validation["checked_manifest_members"],
                "expected_records": first_bundle_validation["expected_records"],
                "errors": [],
            }
            if os.path.exists(staged_report):
                os.remove(staged_report)
            staged_report = stage_json(report_path, report)
            staged_paths.append(staged_report)
            if os.path.exists(staged_bundle):
                os.remove(staged_bundle)
            staged_bundle, _ = build_bundle_staging(
                artifact_plan["bundle_path"], file_entries[:1]
                + [(Path(report_path).name, staged_report, "conversion and validation report")]
                + file_entries[2:],
                byte_entries,
                len(refs),
            )
            staged_paths.append(staged_bundle)
            final_bundle_validation = validate_bundle_zip(staged_bundle, len(refs))
            if not final_bundle_validation["ok"]:
                report["status"] = "bundle_validation_failed"
                report["bundle"]["validation"] = final_bundle_validation
                report["elapsed_seconds"] = round(time.time() - started, 3)
                write_json_atomic(report_path, report)
                return ConversionResult(False, None, report_path, report)

        if backup_path:
            copy_atomic(input_path, backup_path)

        commit_pairs: List[Tuple[str, str]] = [(staged_docx, output_path)]
        for fmt in artifact_plan["formats"]:
            commit_pairs.append((staged_library[fmt], artifact_plan["library_paths"][fmt]))
        commit_pairs.append((staged_report, report_path))
        if artifact_plan["bundle_path"]:
            commit_pairs.append((staged_bundle, artifact_plan["bundle_path"]))
        commit_staged_files(commit_pairs)

        return ConversionResult(
            True,
            output_path,
            report_path,
            report,
            dict(artifact_plan["library_paths"]),
            artifact_plan["bundle_path"],
        )
    finally:
        for path in staged_paths:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Preservation-first DOCX-to-EndNote conversion with library transfer files and a verified download bundle."
    )
    parser.add_argument("input_pos", nargs="?", help="Input DOCX")
    parser.add_argument("-i", "--input", dest="input_opt", help="Input DOCX")
    parser.add_argument("-o", "--output", help="Output DOCX; default: *_EndNote.docx")
    parser.add_argument("--report", help="JSON report path; default: <output>.report.json")
    parser.add_argument("--metadata", action="append", default=[], help="RIS, ENW, EndNote XML, BibTeX, CSL-JSON, or JSON metadata; repeatable")
    parser.add_argument("--mapping", help="Manual mapping JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--strict", action="store_true", default=True, help="Do not write DOCX when any citation remains unresolved (default)")
    mode.add_argument("--lenient", action="store_true", help="Skip unresolved citations and write the rest")
    parser.add_argument("--analyze-only", "--dry-run", action="store_true", help="Analyze and write only the JSON report")
    parser.add_argument("--force", action="store_true", help="Replace an existing output/report/backup")
    parser.add_argument("--in-place", action="store_true", help="Allow output to equal input")
    parser.add_argument("--no-backup", action="store_true", help="Do not create .pre-endnote.bak for in-place conversion")
    parser.add_argument(
        "--citation-mode",
        choices=["auto", "all", "numeric", "superscript", "author-year", "temporary"],
        default="auto",
    )
    parser.add_argument("--no-bibliography-field", action="store_true", help="Do not wrap the reference list in ADDIN EN.REFLIST")
    parser.add_argument("--convert-unknown-citations", action="store_true", help="Create placeholder records for unknown numeric citations; use only after review")
    parser.add_argument("--references-heading", help="Additional exact references heading")
    parser.add_argument(
        "--library-format",
        action="append",
        choices=["all", "xml", "enw", "ris"],
        default=[],
        help="Library transfer format; repeatable. Default: all (XML, ENW, RIS)",
    )
    parser.add_argument(
        "--library-base",
        help="Base path for library transfer files, without extension; default: <output_stem>_Library",
    )
    parser.add_argument(
        "--no-library-export",
        action="store_true",
        help="Do not create EndNote XML, ENW, or RIS library transfer files",
    )
    parser.add_argument(
        "--bundle",
        dest="bundle_path",
        help="Package ZIP path; default: <output_stem>_Package.zip",
    )
    parser.add_argument(
        "--no-bundle",
        action="store_true",
        help="Do not create the verified package ZIP",
    )
    # Compatibility flags retained from the original script.
    parser.add_argument("--skip-crossref", "--offline", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--keep-reference-text", action="store_true", help=argparse.SUPPRESS)
    return parser


def cli(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    input_path = args.input_opt or args.input_pos
    if not input_path:
        parser.error("an input DOCX is required")
    options = ConversionOptions(
        input_path=input_path,
        output_path=args.output,
        report_path=args.report,
        metadata_paths=list(args.metadata),
        mapping_path=args.mapping,
        strict=not args.lenient,
        analyze_only=args.analyze_only,
        force=args.force,
        in_place=args.in_place,
        backup=not args.no_backup,
        citation_mode=args.citation_mode,
        bibliography_field=not args.no_bibliography_field,
        convert_unknown_numeric=args.convert_unknown_citations,
        references_heading=args.references_heading,
        export_library_files=not args.no_library_export,
        library_formats=normalize_library_formats(args.library_format),
        library_base_path=args.library_base,
        create_bundle=not args.no_bundle,
        bundle_path=args.bundle_path,
    )
    try:
        result = analyze_or_convert(options)
    except ConversionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "success": result.success,
                "output": result.output_path,
                "report": result.report_path,
                "library_files": result.library_paths,
                "bundle": result.bundle_path,
                "status": result.report.get("status"),
            },
            ensure_ascii=False,
        )
    )
    return 0 if result.success else 1
