from __future__ import annotations

import re
from collections import defaultdict

from pydantic import ValidationError

from .ingest import numbered_source_text
from .llm import LLMError, LocalLLMClient, build_llm_client
from .models import ExtractRequest, JournalStyleSpec, Provenance, SourceDocument
from .prompts import SYSTEM_PROMPT, extraction_prompt, repair_prompt

_RELEVANCE_TERMS = re.compile(
    r"(?:references?|bibliograph|citation|citing|reference list|journal title|doi|url|"
    r"author|et al\.?|volume|issue|pages?|numbered|superscript|Vancouver|AMA|APA|Harvard|"
    r"참고문헌|인용|저자|학술지|권|호|쪽|페이지|투고규정)",
    flags=re.IGNORECASE,
)
_EXAMPLE_HINT = re.compile(
    r"(?:\b(?:19|20)\d{2}\b.*(?:\bdoi\b|\bvol\b|\bpp?\.?\b|:\s*\d)|https?://|\bet al\.?)",
    flags=re.IGNORECASE,
)
_HEADING_HINT = re.compile(r"^(?:#{1,6}\s*)?(?:references?|bibliograph|citation|manuscript|style|참고문헌|인용)", re.I)


class ExtractionError(RuntimeError):
    pass


def select_relevant_lines(document: SourceDocument, max_chars: int) -> str:
    """Keep evidence line numbers while reducing long author-instruction pages."""
    all_text = numbered_source_text(document)
    if len(all_text) <= max_chars:
        return all_text

    selected: set[int] = set()
    for index, line in enumerate(document.lines, start=1):
        if _RELEVANCE_TERMS.search(line) or _EXAMPLE_HINT.search(line) or _HEADING_HINT.search(line):
            radius = 12 if _HEADING_HINT.search(line) else 5
            selected.update(range(max(1, index - radius), min(len(document.lines), index + radius) + 1))

    # Preserve the beginning for journal identity and overall instructions.
    selected.update(range(1, min(40, len(document.lines)) + 1))
    ordered = sorted(selected)
    blocks: list[str] = []
    previous = 0
    width = len(str(len(document.lines)))
    for index in ordered:
        if previous and index > previous + 1:
            blocks.append("[… omitted non-reference material …]")
        blocks.append(f"L{index:0{width}d}: {document.lines[index - 1]}")
        previous = index
    result = "\n".join(blocks)
    if len(result) > max_chars:
        # Deterministic truncation: retain first and last halves of the selected evidence.
        half = max_chars // 2
        result = result[:half] + "\n[… selected evidence truncated …]\n" + result[-half:]
    return result


def _verify_evidence(spec: JournalStyleSpec, document: SourceDocument) -> list[str]:
    problems: list[str] = []
    source_lines = document.lines

    def check_provenance(provenance: Provenance, path: str) -> None:
        for evidence in provenance.evidence:
            if evidence.source_id != document.source_id:
                problems.append(f"{path}: unknown source_id {evidence.source_id}")
                continue
            if evidence.line_start < 1 or evidence.line_end > len(source_lines):
                problems.append(f"{path}: evidence line range is outside the source")
                continue
            span = " ".join(source_lines[evidence.line_start - 1 : evidence.line_end])
            quote_norm = re.sub(r"\s+", " ", evidence.quote).strip().lower()
            span_norm = re.sub(r"\s+", " ", span).strip().lower()
            if quote_norm not in span_norm:
                problems.append(f"{path}: evidence quote does not occur in the cited lines")

    check_provenance(spec.citation.provenance, "citation")
    check_provenance(spec.bibliography.provenance, "bibliography")
    check_provenance(spec.citation.author_style.provenance, "citation.author_style")
    check_provenance(spec.bibliography.author_style.provenance, "bibliography.author_style")
    check_provenance(spec.bibliography.editor_style.provenance, "bibliography.editor_style")
    for template_index, template in enumerate(spec.templates):
        check_provenance(template.provenance, f"templates[{template_index}]")
        for segment_index, segment in enumerate(template.segments):
            check_provenance(
                segment.provenance,
                f"templates[{template_index}].segments[{segment_index}]",
            )
    for segment_index, segment in enumerate(spec.citation.segments):
        check_provenance(segment.provenance, f"citation.segments[{segment_index}]")
    for segment_index, segment in enumerate(spec.citation.subsequent_citation_segments):
        check_provenance(
            segment.provenance,
            f"citation.subsequent_citation_segments[{segment_index}]",
        )
    for segment_index, segment in enumerate(spec.bibliography.number_segments):
        check_provenance(
            segment.provenance,
            f"bibliography.number_segments[{segment_index}]",
        )
    for example_index, example in enumerate(spec.examples):
        evidence = example.evidence
        if evidence.source_id != document.source_id:
            problems.append(f"examples[{example_index}].evidence: unknown source_id {evidence.source_id}")
            continue
        if evidence.line_start < 1 or evidence.line_end > len(source_lines):
            problems.append(f"examples[{example_index}].evidence: evidence line range is outside the source")
            continue
        span = " ".join(source_lines[evidence.line_start - 1 : evidence.line_end])
        quote_norm = re.sub(r"\s+", " ", evidence.quote).strip().lower()
        span_norm = re.sub(r"\s+", " ", span).strip().lower()
        if quote_norm not in span_norm:
            problems.append(
                f"examples[{example_index}].evidence: evidence quote does not occur in the cited lines"
            )
    return problems


def extract_style_spec(
    request: ExtractRequest,
    *,
    client: LocalLLMClient | None = None,
) -> JournalStyleSpec:
    document = request.document
    selected = select_relevant_lines(document, request.llm.max_context_chars)
    client = client or build_llm_client(request.llm)
    schema = JournalStyleSpec.model_json_schema()
    try:
        raw = client.generate_json(
            system=SYSTEM_PROMPT,
            user=extraction_prompt(source_text=selected, journal_hint=request.journal_hint),
            schema=schema,
        )
        spec = JournalStyleSpec.model_validate(raw)
    except ValidationError as first_error:
        try:
            repaired = client.generate_json(
                system=SYSTEM_PROMPT,
                user=repair_prompt(invalid_json=str(raw), error_text=str(first_error)),
                schema=schema,
            )
            spec = JournalStyleSpec.model_validate(repaired)
        except (ValidationError, LLMError) as second_error:
            raise ExtractionError(f"Local model output failed schema validation: {second_error}") from second_error
    except LLMError as exc:
        raise ExtractionError(str(exc)) from exc

    if document.sha256 not in spec.source_hashes:
        spec.source_hashes.append(document.sha256)
    evidence_problems = _verify_evidence(spec, document)
    if evidence_problems:
        spec.unresolved.extend(problem for problem in evidence_problems if problem not in spec.unresolved)
        if request.strict:
            # Strict extraction does not throw away the work; the validator will block compilation.
            spec.assumptions.append("Evidence verification found issues; compilation is blocked until resolved.")
    return spec
