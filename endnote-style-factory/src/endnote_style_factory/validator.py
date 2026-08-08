from __future__ import annotations

import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Iterable

from .models import (
    CitationMode,
    EndNoteField,
    ExampleComparison,
    JournalStyleSpec,
    ReferenceType,
    ValidationFinding,
    ValidationReport,
    ValidationSeverity,
)
from .renderer import render_reference, render_segments


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip()


def _punctuation_signature(text: str) -> str:
    return "".join(char for char in _normalize(text) if not char.isalnum() and not char.isspace())


def _fields(segments) -> set[str]:
    return {str(segment.field) for segment in segments if segment.kind == "field" and segment.field}


def _append(
    findings: list[ValidationFinding],
    code: str,
    severity: ValidationSeverity,
    message: str,
    *,
    path: str | None = None,
    **details,
) -> None:
    findings.append(
        ValidationFinding(code=code, severity=severity, message=message, path=path, details=details)
    )


def _validate_provenance(spec: JournalStyleSpec, findings: list[ValidationFinding], strict: bool) -> None:
    objects: list[tuple[str, object]] = [
        ("citation", spec.citation.provenance),
        ("bibliography", spec.bibliography.provenance),
        ("citation.author_style", spec.citation.author_style.provenance),
        ("bibliography.author_style", spec.bibliography.author_style.provenance),
        ("bibliography.editor_style", spec.bibliography.editor_style.provenance),
    ]
    for index, template in enumerate(spec.templates):
        objects.append((f"templates[{index}]", template.provenance))
        for seg_index, segment in enumerate(template.segments):
            objects.append((f"templates[{index}].segments[{seg_index}]", segment.provenance))
    for seg_index, segment in enumerate(spec.citation.segments):
        objects.append((f"citation.segments[{seg_index}]", segment.provenance))
    for seg_index, segment in enumerate(spec.citation.subsequent_citation_segments):
        objects.append(
            (f"citation.subsequent_citation_segments[{seg_index}]", segment.provenance)
        )
    for seg_index, segment in enumerate(spec.bibliography.number_segments):
        objects.append((f"bibliography.number_segments[{seg_index}]", segment.provenance))

    for path, provenance in objects:
        if provenance.confidence < 0.70:
            severity = ValidationSeverity.ERROR if strict else ValidationSeverity.WARNING
            _append(
                findings,
                "LOW_CONFIDENCE",
                severity,
                f"Confidence is {provenance.confidence:.2f}; review this rule.",
                path=path,
            )
        if provenance.confidence > 0 and not provenance.evidence:
            severity = ValidationSeverity.ERROR if strict else ValidationSeverity.WARNING
            _append(
                findings,
                "MISSING_EVIDENCE",
                severity,
                "A claimed rule has no evidence span.",
                path=path,
            )


def _validate_templates(spec: JournalStyleSpec, findings: list[ValidationFinding], strict: bool) -> None:
    template_types = {str(template.reference_type) for template in spec.templates}
    if ReferenceType.GENERIC.value not in template_types:
        _append(
            findings,
            "GENERIC_TEMPLATE_MISSING",
            ValidationSeverity.BLOCKER,
            "EndNote requires a Generic bibliography template as the fallback.",
            path="templates",
        )
    for index, template in enumerate(spec.templates):
        fields = _fields(template.segments)
        if not fields:
            _append(
                findings,
                "EMPTY_TEMPLATE",
                ValidationSeverity.ERROR,
                "The template contains no EndNote fields.",
                path=f"templates[{index}]",
            )
        for segment_index, segment in enumerate(template.segments):
            if segment.kind == "literal" and segment.text.strip(" \t\n") in {".", ",", ";", ":", "(", ")"}:
                _append(
                    findings,
                    "UNCONDITIONAL_PUNCTUATION",
                    ValidationSeverity.WARNING,
                    "Standalone punctuation may remain when an adjacent field is empty; attach it as a field prefix or suffix.",
                    path=f"templates[{index}].segments[{segment_index}]",
                )
            if segment.kind == "field" and str(segment.field) == EndNoteField.DOI.value:
                prefix = segment.prefix.lower()
                if "doi" not in prefix and "https://doi.org/" not in prefix:
                    _append(
                        findings,
                        "DOI_PREFIX_UNRESOLVED",
                        ValidationSeverity.INFO,
                        "The DOI field has no explicit DOI label or resolver prefix.",
                        path=f"templates[{index}].segments[{segment_index}]",
                    )


def _validate_citation(spec: JournalStyleSpec, findings: list[ValidationFinding]) -> None:
    fields = _fields(spec.citation.segments)
    mode = str(spec.citation.mode)
    if not spec.citation.segments:
        _append(
            findings,
            "CITATION_TEMPLATE_MISSING",
            ValidationSeverity.BLOCKER,
            "The in-text citation template is missing.",
            path="citation.segments",
        )
        return
    if mode == CitationMode.NUMERIC.value and EndNoteField.CITATION_NUMBER.value not in fields:
        _append(
            findings,
            "NUMERIC_CITATION_WITHOUT_NUMBER",
            ValidationSeverity.BLOCKER,
            "Numeric citation mode requires the Bibliography Number field.",
            path="citation.segments",
        )
    if mode == CitationMode.AUTHOR_DATE.value:
        missing = {EndNoteField.AUTHOR.value, EndNoteField.YEAR.value} - fields
        if missing:
            _append(
                findings,
                "AUTHOR_DATE_FIELDS_MISSING",
                ValidationSeverity.BLOCKER,
                f"Author-date citations are missing: {', '.join(sorted(missing))}.",
                path="citation.segments",
            )
    if spec.citation.collapse_numeric_ranges and mode != CitationMode.NUMERIC.value:
        _append(
            findings,
            "RANGE_COLLAPSE_NONNUMERIC",
            ValidationSeverity.ERROR,
            "Numeric range collapsing is enabled for a non-numeric citation style.",
            path="citation.collapse_numeric_ranges",
        )


def _compare_examples(spec: JournalStyleSpec) -> list[ExampleComparison]:
    templates = {str(template.reference_type): template for template in spec.templates}
    comparisons: list[ExampleComparison] = []
    for example in spec.examples:
        template = templates.get(str(example.reference_type)) or templates.get(ReferenceType.GENERIC.value)
        if not template:
            continue
        rendered = render_reference(template, example.fields, spec.bibliography).plain
        expected_norm = _normalize(example.expected_text)
        rendered_norm = _normalize(rendered)
        comparisons.append(
            ExampleComparison(
                reference_type=example.reference_type,
                expected=example.expected_text,
                rendered=rendered,
                normalized_exact=expected_norm == rendered_norm,
                similarity=SequenceMatcher(None, expected_norm, rendered_norm).ratio(),
                punctuation_exact=_punctuation_signature(expected_norm)
                == _punctuation_signature(rendered_norm),
            )
        )
    return comparisons


def _validate_examples(
    comparisons: Iterable[ExampleComparison], findings: list[ValidationFinding], strict: bool
) -> None:
    for index, comparison in enumerate(comparisons):
        if comparison.normalized_exact:
            continue
        if comparison.similarity < 0.98 or not comparison.punctuation_exact:
            severity = ValidationSeverity.ERROR if strict else ValidationSeverity.WARNING
            _append(
                findings,
                "EXAMPLE_MISMATCH",
                severity,
                f"Rendered {comparison.reference_type} does not reproduce the supplied example.",
                path=f"examples[{index}]",
                similarity=comparison.similarity,
                expected=comparison.expected,
                rendered=comparison.rendered,
            )
        else:
            _append(
                findings,
                "EXAMPLE_WHITESPACE_OR_MINOR_MISMATCH",
                ValidationSeverity.WARNING,
                f"Rendered {comparison.reference_type} differs slightly from the example.",
                path=f"examples[{index}]",
                similarity=comparison.similarity,
            )


def _score(findings: list[ValidationFinding], comparisons: list[ExampleComparison]) -> float:
    penalties = {
        ValidationSeverity.INFO.value: 0.005,
        ValidationSeverity.WARNING.value: 0.03,
        ValidationSeverity.ERROR.value: 0.12,
        ValidationSeverity.BLOCKER.value: 0.35,
    }
    score = 1.0 - sum(penalties[str(finding.severity)] for finding in findings)
    if comparisons:
        score = (score * 0.6) + (sum(item.similarity for item in comparisons) / len(comparisons) * 0.4)
    return max(0.0, min(1.0, score))


def validate_style_spec(spec: JournalStyleSpec, *, strict: bool = True) -> ValidationReport:
    findings: list[ValidationFinding] = []
    if spec.unresolved:
        severity = ValidationSeverity.BLOCKER if strict else ValidationSeverity.WARNING
        for index, item in enumerate(spec.unresolved):
            _append(
                findings,
                "UNRESOLVED_RULE",
                severity,
                item,
                path=f"unresolved[{index}]",
            )
    _validate_provenance(spec, findings, strict)
    _validate_templates(spec, findings, strict)
    _validate_citation(spec, findings)
    comparisons = _compare_examples(spec)
    _validate_examples(comparisons, findings, strict)
    if not spec.examples:
        _append(
            findings,
            "NO_REFERENCE_EXAMPLES",
            ValidationSeverity.WARNING,
            "No source example was available for exact punctuation regression testing.",
            path="examples",
        )
    score = _score(findings, comparisons)
    blocking = any(
        str(finding.severity) in {ValidationSeverity.ERROR.value, ValidationSeverity.BLOCKER.value}
        for finding in findings
    )
    return ValidationReport(
        passed=not blocking and score >= (0.90 if strict else 0.75),
        strict=strict,
        score=score,
        findings=findings,
        comparisons=comparisons,
        generated_at=_utc_now(),
    )
