from __future__ import annotations

from enum import Enum
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, use_enum_values=True)


class SourceKind(str, Enum):
    URL = "url"
    TEXT = "text"
    HTML = "html"
    FILE = "file"


class LLMProvider(str, Enum):
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    MOCK = "mock"


class CitationMode(str, Enum):
    NUMERIC = "numeric"
    AUTHOR_DATE = "author_date"
    NOTE = "note"
    LABEL = "label"
    UNKNOWN = "unknown"


class SortDirection(str, Enum):
    ASC = "ascending"
    DESC = "descending"


class ReferenceType(str, Enum):
    GENERIC = "generic"
    JOURNAL_ARTICLE = "journal_article"
    BOOK = "book"
    BOOK_SECTION = "book_section"
    EDITED_BOOK = "edited_book"
    CONFERENCE_PAPER = "conference_paper"
    CONFERENCE_PROCEEDINGS = "conference_proceedings"
    THESIS = "thesis"
    REPORT = "report"
    WEB_PAGE = "web_page"
    NEWSPAPER_ARTICLE = "newspaper_article"
    MAGAZINE_ARTICLE = "magazine_article"
    PREPRINT = "preprint"
    DATASET = "dataset"
    SOFTWARE = "software"
    PATENT = "patent"
    LEGAL_CASE = "legal_case"
    BILL = "bill"
    MANUSCRIPT = "manuscript"
    PERSONAL_COMMUNICATION = "personal_communication"


class EndNoteField(str, Enum):
    REFERENCE_TYPE = "Reference Type"
    AUTHOR = "Author"
    YEAR = "Year"
    TITLE = "Title"
    PAGES = "Pages"
    SECONDARY_TITLE = "Secondary Title"
    JOURNAL = "Journal"
    BOOK_TITLE = "Book Title"
    VOLUME = "Volume"
    ISSUE = "Issue"
    NUMBER = "Number"
    NUMBER_OF_VOLUMES = "Number of Volumes"
    SECONDARY_AUTHOR = "Secondary Author"
    EDITOR = "Editor"
    PLACE_PUBLISHED = "Place Published"
    PUBLISHER = "Publisher"
    SUBSIDIARY_AUTHOR = "Subsidiary Author"
    TRANSLATOR = "Translator"
    EDITION = "Edition"
    TYPE_OF_WORK = "Type of Work"
    DATE = "Date"
    ABSTRACT = "Abstract"
    LABEL = "Label"
    URL = "URL"
    TERTIARY_TITLE = "Tertiary Title"
    TERTIARY_AUTHOR = "Tertiary Author"
    NOTES = "Notes"
    ISBN = "ISBN/ISSN"
    SHORT_TITLE = "Short Title"
    SECTION = "Section"
    DOI = "DOI"
    ACCESS_DATE = "Access Date"
    CITATION_NUMBER = "Bibliography Number"
    CITATION = "Citation"
    LOCATOR = "Pages Cited"
    RECORD_NUMBER = "Record Number"


class FontStyle(str, Enum):
    NORMAL = "normal"
    ITALIC = "italic"
    BOLD = "bold"
    BOLD_ITALIC = "bold_italic"
    UNDERLINE = "underline"
    SUPERSCRIPT = "superscript"
    SUBSCRIPT = "subscript"


class TextCase(str, Enum):
    AS_IS = "as_is"
    SENTENCE = "sentence"
    TITLE = "title"
    LOWER = "lower"
    UPPER = "upper"
    SMALL_CAPS = "small_caps"


class EvidenceSpan(StrictModel):
    source_id: str = "source-1"
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=1200)
    supports: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def validate_order(self) -> "EvidenceSpan":
        if self.line_end < self.line_start:
            raise ValueError("line_end must be greater than or equal to line_start")
        return self


class Provenance(StrictModel):
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    inference: bool = False
    note: str | None = Field(default=None, max_length=800)


class SourceDocument(StrictModel):
    source_id: str
    kind: SourceKind
    title: str | None = None
    url: str | None = None
    retrieved_at: str
    sha256: str
    mime_type: str
    text: str
    lines: list[str]
    metadata: dict[str, Any] = Field(default_factory=dict)


def _is_local_llm_host(hostname: str) -> bool:
    """Return True for loopback, private literals, and explicit local hostnames.

    The check is deliberately syntactic and does not perform DNS resolution. This keeps
    configuration deterministic and avoids turning model validation into a network call.
    """

    host = hostname.casefold().rstrip(".")
    if host in {"localhost", "host.docker.internal", "gateway.docker.internal"}:
        return True
    if host.endswith((".localhost", ".local", ".home.arpa")):
        return True
    try:
        address = ip_address(host.split("%", 1)[0])
    except ValueError:
        # A single DNS label is commonly used for a Docker/Podman service, for example
        # http://ollama:11434. Public DNS names require an explicit opt-in below.
        return "." not in host and bool(host)
    return address.is_loopback or address.is_private or address.is_link_local


class LLMConfig(StrictModel):
    provider: LLMProvider = LLMProvider.OLLAMA
    base_url: str = "http://127.0.0.1:11434"
    model: str = ""
    api_key: str | None = None
    timeout_seconds: float = Field(default=180.0, ge=5, le=1800)
    temperature: float = Field(default=0.0, ge=0, le=1)
    max_context_chars: int = Field(default=48_000, ge=4_000, le=500_000)
    verify_tls: bool = True
    allow_remote_endpoint: bool = False

    @field_validator("base_url")
    @classmethod
    def normalize_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("base_url must use http or https")
        if not parsed.hostname:
            raise ValueError("base_url must include a hostname")
        if parsed.username or parsed.password:
            raise ValueError("base_url must not contain credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("base_url must not contain a query or fragment")
        return normalized

    @model_validator(mode="after")
    def require_local_endpoint_by_default(self) -> "LLMConfig":
        hostname = urlsplit(self.base_url).hostname or ""
        if not self.allow_remote_endpoint and not _is_local_llm_host(hostname):
            raise ValueError(
                "Public or non-local LLM endpoint blocked. Use localhost/private network, "
                "or set allow_remote_endpoint=true explicitly."
            )
        return self


class NameStyle(StrictModel):
    order: Literal["family_given", "given_family", "family_only"] = "family_given"
    initials: Literal["full", "spaced_with_periods", "compact_with_periods", "spaced", "compact", "none"] = "compact"
    name_part_separator: str = ", "
    name_delimiter: str = ", "
    last_name_delimiter: str = ", "
    conjunction: Literal["none", "and", "ampersand"] = "none"
    delimiter_precedes_last: Literal["always", "never", "contextual"] = "always"
    et_al_enabled: bool = False
    et_al_min_authors: int | None = Field(default=None, ge=1, le=999)
    et_al_use_first: int | None = Field(default=None, ge=1, le=999)
    et_al_text: str = "et al."
    et_al_italic: bool = False
    uppercase_family: bool = False
    provenance: Provenance = Field(default_factory=lambda: Provenance(confidence=0.0))

    @model_validator(mode="after")
    def validate_et_al(self) -> "NameStyle":
        if self.et_al_enabled and (self.et_al_min_authors is None or self.et_al_use_first is None):
            raise ValueError("et_al_min_authors and et_al_use_first are required when et_al_enabled")
        if (
            self.et_al_enabled
            and self.et_al_min_authors is not None
            and self.et_al_use_first is not None
            and self.et_al_use_first >= self.et_al_min_authors
        ):
            raise ValueError("et_al_use_first must be less than et_al_min_authors")
        return self


class SortKey(StrictModel):
    field: EndNoteField
    direction: SortDirection = SortDirection.ASC


class TemplateSegment(StrictModel):
    kind: Literal["field", "literal", "line_break"] = "field"
    field: EndNoteField | None = None
    text: str = ""
    prefix: str = ""
    suffix: str = ""
    font_style: FontStyle = FontStyle.NORMAL
    text_case: TextCase = TextCase.AS_IS
    conditional: bool = True
    singular_text: str | None = None
    plural_text: str | None = None
    provenance: Provenance = Field(default_factory=lambda: Provenance(confidence=0.0))

    @model_validator(mode="after")
    def validate_segment(self) -> "TemplateSegment":
        if self.kind == "field" and self.field is None:
            raise ValueError("field is required for field segments")
        if self.kind == "literal" and not self.text:
            raise ValueError("text is required for literal segments")
        if self.kind == "line_break" and (self.field is not None or self.text):
            raise ValueError("line_break segments cannot contain field or text")
        return self


class ReferenceTemplate(StrictModel):
    reference_type: ReferenceType
    segments: list[TemplateSegment] = Field(min_length=1)
    provenance: Provenance = Field(default_factory=lambda: Provenance(confidence=0.0))
    notes: list[str] = Field(default_factory=list)


class CitationStyle(StrictModel):
    mode: CitationMode = CitationMode.UNKNOWN
    segments: list[TemplateSegment] = Field(default_factory=list)
    multiple_citation_delimiter: str = ", "
    sort_keys: list[SortKey] = Field(default_factory=list)
    collapse_numeric_ranges: bool = False
    range_delimiter: str = "-"
    use_en_dash_for_ranges: bool = False
    disambiguate_add_names: bool = False
    disambiguate_add_initials: bool = False
    disambiguate_add_year_suffix: bool = False
    subsequent_citation_segments: list[TemplateSegment] = Field(default_factory=list)
    author_style: NameStyle = Field(default_factory=NameStyle)
    provenance: Provenance = Field(default_factory=lambda: Provenance(confidence=0.0))


class BibliographyStyle(StrictModel):
    sort_keys: list[SortKey] = Field(default_factory=list)
    numbered: bool = False
    number_segments: list[TemplateSegment] = Field(default_factory=list)
    hanging_indent: bool = False
    line_spacing: float = Field(default=1.0, ge=0.5, le=5.0)
    space_after_entry_points: float = Field(default=0.0, ge=0.0, le=72.0)
    title_case: TextCase = TextCase.AS_IS
    journal_name: Literal["full", "abbreviation_1", "abbreviation_2", "abbreviation_3"] = "full"
    author_style: NameStyle = Field(default_factory=NameStyle)
    editor_style: NameStyle = Field(default_factory=NameStyle)
    repeated_author: Literal["repeat", "omit", "dash"] = "repeat"
    repeated_author_text: str = "—"
    provenance: Provenance = Field(default_factory=lambda: Provenance(confidence=0.0))


class ExampleRecord(StrictModel):
    reference_type: ReferenceType
    fields: dict[str, Any]
    expected_text: str
    expected_html: str | None = None
    evidence: EvidenceSpan


class JournalMetadata(StrictModel):
    journal_name: str
    style_name: str
    publisher: str | None = None
    issn: list[str] = Field(default_factory=list)
    guideline_url: str | None = None
    version_date: str | None = None


class JournalStyleSpec(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    metadata: JournalMetadata
    citation: CitationStyle
    bibliography: BibliographyStyle
    templates: list[ReferenceTemplate] = Field(min_length=1)
    examples: list[ExampleRecord] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    source_hashes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def ensure_unique_templates(self) -> "JournalStyleSpec":
        types = [template.reference_type for template in self.templates]
        if len(types) != len(set(types)):
            raise ValueError("reference_type must be unique in templates")
        if ReferenceType.GENERIC.value not in types and ReferenceType.GENERIC not in types:
            # Pydantic may store enum values because use_enum_values=True.
            message = "Generic bibliography template is missing"
            if message not in self.unresolved:
                self.unresolved.append(message)
        return self


class ManualOverride(StrictModel):
    path: str = Field(pattern=r"^/")
    value: Any
    reason: str = Field(min_length=1, max_length=800)
    evidence_note: str = Field(min_length=1, max_length=1200)


class ManualOverrideSet(StrictModel):
    schema_version: Literal["1.0"] = "1.0"
    source_spec_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    overrides: list[ManualOverride] = Field(min_length=1)



class ValidationSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    BLOCKER = "blocker"


class ValidationFinding(StrictModel):
    code: str
    severity: ValidationSeverity
    message: str
    path: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ExampleComparison(StrictModel):
    reference_type: ReferenceType
    expected: str
    rendered: str
    normalized_exact: bool
    similarity: float = Field(ge=0, le=1)
    punctuation_exact: bool


class ValidationReport(StrictModel):
    passed: bool
    strict: bool
    score: float = Field(ge=0, le=1)
    findings: list[ValidationFinding] = Field(default_factory=list)
    comparisons: list[ExampleComparison] = Field(default_factory=list)
    generated_at: str


class CompileMode(str, Enum):
    STRICT_NATIVE = "strict_native"
    DRAFT = "draft"
    BLUEPRINT_ONLY = "blueprint_only"


class CompileRequest(StrictModel):
    spec: JournalStyleSpec
    seed_ens_path: str | None = None
    output_dir: str | None = None
    mode: CompileMode = CompileMode.STRICT_NATIVE
    finalize_with_endnote: bool = True
    endnote_executable: str | None = None


class CompileArtifact(StrictModel):
    kind: str
    path: str
    sha256: str
    verified: bool = False
    note: str | None = None


class CompileResult(StrictModel):
    success: bool
    blocked: bool
    message: str
    validation: ValidationReport
    artifacts: list[CompileArtifact] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)


class IngestRequest(StrictModel):
    kind: SourceKind
    url: str | None = None
    text: str | None = None
    title: str | None = None

    @model_validator(mode="after")
    def validate_payload(self) -> "IngestRequest":
        if self.kind == SourceKind.URL and not self.url:
            raise ValueError("url is required for URL ingestion")
        if self.kind in {SourceKind.TEXT, SourceKind.HTML} and not self.text:
            raise ValueError("text is required for text or HTML ingestion")
        return self


class ExtractRequest(StrictModel):
    document: SourceDocument
    llm: LLMConfig
    strict: bool = True
    journal_hint: str | None = None


class PreviewRequest(StrictModel):
    spec: JournalStyleSpec
    records: list[dict[str, Any]] = Field(default_factory=list)


class ProjectPaths(StrictModel):
    root: str
    source_json: str
    spec_json: str
    validation_json: str
    preview_html: str
    blueprint_json: str
    ens_path: str | None = None


def package_root() -> Path:
    return Path(__file__).resolve().parent
