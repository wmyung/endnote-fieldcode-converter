from __future__ import annotations

import pytest

from endnote_style_factory.ens.binary import EnsFormatError
from endnote_style_factory.ens.style import EnsCompatibilityError, EnsStyleDocument
from endnote_style_factory.models import ReferenceType

from .helpers import synthetic_ens_bytes


def test_synthetic_seed_roundtrips_exactly():
    raw = synthetic_ens_bytes()
    document = EnsStyleDocument.from_bytes(raw)
    assert document.to_bytes() == raw
    assert document.roundtrip_exact()


def test_seed_inspection_decodes_mode_and_templates():
    inspection = EnsStyleDocument.from_bytes(synthetic_ens_bytes()).inspect()
    assert inspection.signature == "RSFTSTYL"
    assert inspection.citation_mode == "numeric"
    assert inspection.citation_fields == ["Bibliography Number"]
    assert inspection.reference_types == ["generic", "journal_article"]


def test_seed_patch_self_audits(spec):
    seed = EnsStyleDocument.from_bytes(synthetic_ens_bytes())
    patched, warnings = seed.patch(spec)
    inspection = patched.inspect()
    assert inspection.title == spec.metadata.style_name
    assert set(inspection.reference_types) == {str(item.reference_type) for item in spec.templates}
    assert inspection.citation_mode == "numeric"
    assert patched.semantic_mismatches(spec) == []
    assert any("Journal-name abbreviation" in item for item in warnings)


def test_patch_rejects_unverified_reference_type(spec):
    value = spec.model_dump(mode="json")
    value["templates"][1]["reference_type"] = ReferenceType.DATASET.value
    # Replace a different existing type so model uniqueness remains valid.
    from endnote_style_factory.models import JournalStyleSpec

    altered = JournalStyleSpec.model_validate(value)
    with pytest.raises(EnsCompatibilityError, match="no verified EndNote type code"):
        EnsStyleDocument.from_bytes(synthetic_ens_bytes()).patch(altered)


def test_bad_signature_is_rejected():
    raw = bytearray(synthetic_ens_bytes())
    raw[8:16] = b"NOTSTYLE"
    with pytest.raises(EnsFormatError, match="Unsupported EndNote style signature"):
        EnsStyleDocument.from_bytes(bytes(raw))


def test_truncated_style_is_rejected():
    with pytest.raises(EnsFormatError):
        EnsStyleDocument.from_bytes(b"short")
