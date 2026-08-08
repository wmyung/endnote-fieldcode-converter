from __future__ import annotations

from endnote_style_factory.models import EndNoteField
from endnote_style_factory.validator import validate_style_spec


def codes(report):
    return {item.code for item in report.findings}


def test_sample_strict_validation_passes(spec):
    report = validate_style_spec(spec, strict=True)
    assert report.passed
    assert report.score == 1.0
    assert all(item.normalized_exact for item in report.comparisons)


def test_unresolved_blocks_strict(spec):
    spec.unresolved.append("Confirm journal abbreviation source")
    report = validate_style_spec(spec, strict=True)
    assert not report.passed
    assert "UNRESOLVED_RULE" in codes(report)


def test_unresolved_is_warning_in_non_strict(spec):
    spec.unresolved.append("Confirm journal abbreviation source")
    report = validate_style_spec(spec, strict=False)
    assert report.passed
    assert next(item for item in report.findings if item.code == "UNRESOLVED_RULE").severity == "warning"


def test_numeric_citation_without_number_is_blocked(spec):
    spec.citation.segments[0].field = EndNoteField.AUTHOR
    report = validate_style_spec(spec, strict=True)
    assert not report.passed
    assert "NUMERIC_CITATION_WITHOUT_NUMBER" in codes(report)


def test_missing_evidence_is_error_in_strict(spec):
    spec.citation.provenance.evidence = []
    report = validate_style_spec(spec, strict=True)
    assert "MISSING_EVIDENCE" in codes(report)
    assert not report.passed


def test_example_mismatch_is_detected(spec):
    spec.examples[0].expected_text += " EXTRA"
    report = validate_style_spec(spec, strict=True)
    assert "EXAMPLE_MISMATCH" in codes(report)
    assert not report.passed


def test_no_examples_produces_warning(spec):
    spec.examples = []
    report = validate_style_spec(spec, strict=True)
    assert "NO_REFERENCE_EXAMPLES" in codes(report)


def test_validator_checks_editor_and_auxiliary_segment_provenance(spec):
    from endnote_style_factory.models import Provenance, TemplateSegment

    spec.bibliography.editor_style.provenance = Provenance(confidence=0.1)
    spec.citation.subsequent_citation_segments = [
        TemplateSegment(kind="literal", text="ibid.", provenance=Provenance(confidence=0.1))
    ]
    spec.bibliography.number_segments = [
        TemplateSegment(
            kind="field",
            field="Bibliography Number",
            suffix=". ",
            provenance=Provenance(confidence=0.1),
        )
    ]
    report = validate_style_spec(spec, strict=True)
    low_paths = {item.path for item in report.findings if item.code == "LOW_CONFIDENCE"}
    assert "bibliography.editor_style" in low_paths
    assert "citation.subsequent_citation_segments[0]" in low_paths
    assert "bibliography.number_segments[0]" in low_paths
