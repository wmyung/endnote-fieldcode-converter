from __future__ import annotations

import pytest

from endnote_style_factory.models import ManualOverrideSet
from endnote_style_factory.overrides import OverrideError, apply_overrides, canonical_spec_sha256


def test_manual_override_replaces_existing_value(spec):
    mapping = ManualOverrideSet(
        source_spec_sha256=canonical_spec_sha256(spec),
        overrides=[
            {
                "path": "/citation/multiple_citation_delimiter",
                "value": "; ",
                "reason": "The journal example uses semicolons",
                "evidence_note": "Confirmed in the supplied reference instruction",
            }
        ],
    )
    updated = apply_overrides(spec, mapping)
    assert updated.citation.multiple_citation_delimiter == "; "
    assert any("Manual override" in item for item in updated.assumptions)


def test_manual_override_hash_mismatch_is_rejected(spec):
    mapping = ManualOverrideSet(
        source_spec_sha256="0" * 64,
        overrides=[
            {
                "path": "/citation/multiple_citation_delimiter",
                "value": "; ",
                "reason": "test",
                "evidence_note": "test",
            }
        ],
    )
    with pytest.raises(OverrideError, match="does not match"):
        apply_overrides(spec, mapping)


def test_manual_override_cannot_create_unknown_path(spec):
    mapping = ManualOverrideSet(
        overrides=[
            {
                "path": "/citation/not_a_real_field",
                "value": "x",
                "reason": "test",
                "evidence_note": "test",
            }
        ]
    )
    with pytest.raises(OverrideError, match="does not exist"):
        apply_overrides(spec, mapping)
