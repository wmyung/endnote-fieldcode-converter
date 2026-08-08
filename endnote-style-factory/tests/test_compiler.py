from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path

from endnote_style_factory.compiler import compile_style
from endnote_style_factory.ens.finalize import NativeVerification
from endnote_style_factory.ens.style import EnsStyleDocument
from endnote_style_factory.models import CompileRequest, JournalStyleSpec


def test_blueprint_only_creates_stylepack(spec, tmp_path):
    result = compile_style(
        CompileRequest(spec=spec, mode="blueprint_only", output_dir=str(tmp_path))
    )
    assert result.success and not result.blocked
    assert any(item.kind == "stylepack" for item in result.artifacts)
    assert not any(item.kind.startswith("endnote_") and item.kind != "endnote_blueprint" for item in result.artifacts)


def test_missing_seed_is_blocked(spec, tmp_path):
    result = compile_style(CompileRequest(spec=spec, mode="draft", output_dir=str(tmp_path)))
    assert not result.success and result.blocked
    assert any(item.code == "SEED_STYLE_REQUIRED" for item in result.validation.findings)


def test_draft_compilation_creates_unverified_ens(spec, seed_path, tmp_path):
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="draft",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=False,
        )
    )
    assert result.success
    draft = next(item for item in result.artifacts if item.kind == "endnote_draft")
    assert Path(draft.path).is_file()
    assert not draft.verified


def test_strict_mock_native_verification(spec, seed_path, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "endnote_style_factory.compiler.finalize_with_endnote",
        lambda *args, **kwargs: NativeVerification(
            attempted=True,
            opened=True,
            resaved=True,
            platform="test",
            application="test-double",
            message="Injected native verification succeeded",
            details={"test_only": True},
        ),
    )
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="strict_native",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=True,
        )
    )
    assert result.success and not result.blocked
    style = next(item for item in result.artifacts if item.kind == "endnote_style")
    assert style.verified
    assert Path(style.path).suffix == ".ens"


def test_strict_native_failure_blocks_final(spec, seed_path, tmp_path, monkeypatch):
    # The build container is Linux, where native EndNote finalization is intentionally unsupported.
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="strict_native",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=True,
        )
    )
    if os.name != "nt" and __import__("platform").system() != "Darwin":
        assert not result.success and result.blocked
        assert any(item.code == "ENDNOTE_NATIVE_VERIFICATION_FAILED" for item in result.validation.findings)


def test_all_reported_hashes_match_files(spec, seed_path, tmp_path):
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="draft",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=False,
        )
    )
    for artifact in result.artifacts:
        digest = hashlib.sha256(Path(artifact.path).read_bytes()).hexdigest()
        assert digest == artifact.sha256


def test_stylepack_has_valid_crc(spec, seed_path, tmp_path):
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="draft",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=False,
        )
    )
    archive = Path(next(item.path for item in result.artifacts if item.kind == "stylepack"))
    with zipfile.ZipFile(archive) as handle:
        assert handle.testzip() is None
        names = set(handle.namelist())
        assert any(name.endswith(".draft.ens") for name in names)
        assert any(name.endswith(".validation.json") for name in names)


def test_strict_mode_cannot_disable_native_finalization(spec, seed_path, tmp_path):
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="strict_native",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=False,
        )
    )
    assert not result.success and result.blocked
    assert any(item.code == "ENDNOTE_NATIVE_VERIFICATION_REQUIRED" for item in result.validation.findings)


def test_native_resave_semantic_change_is_rejected(spec, seed_path, tmp_path, monkeypatch):
    def alter_title(path, **kwargs):
        document = EnsStyleDocument.from_file(path)
        document.set_title("Unexpected title after native save")
        document.write(path)
        return NativeVerification(
            attempted=True,
            opened=True,
            resaved=True,
            platform="test",
            application="test-double",
            message="Injected native save with semantic mutation",
            details={"test_only": True},
        )

    monkeypatch.setattr("endnote_style_factory.compiler.finalize_with_endnote", alter_title)
    result = compile_style(
        CompileRequest(
            spec=spec,
            mode="strict_native",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=True,
        )
    )
    assert not result.success and result.blocked
    assert any(item.code == "ENDNOTE_RESAVE_VERIFICATION_FAILED" for item in result.validation.findings)


def test_strict_backend_blocks_silently_unsupported_feature(spec, seed_path, tmp_path):
    value = spec.model_dump(mode="json")
    value["citation"]["disambiguate_add_names"] = True
    altered = JournalStyleSpec.model_validate(value)
    result = compile_style(
        CompileRequest(
            spec=altered,
            mode="strict_native",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
        )
    )
    assert not result.success and result.blocked
    assert any(item.code == "ENS_DISAMBIGUATION_OPTION_UNSUPPORTED" for item in result.validation.findings)


def test_draft_backend_warns_but_does_not_claim_verification(spec, seed_path, tmp_path):
    value = spec.model_dump(mode="json")
    value["citation"]["disambiguate_add_names"] = True
    altered = JournalStyleSpec.model_validate(value)
    result = compile_style(
        CompileRequest(
            spec=altered,
            mode="draft",
            seed_ens_path=str(seed_path),
            output_dir=str(tmp_path),
            finalize_with_endnote=False,
        )
    )
    assert result.success and not result.blocked
    assert any(item.code == "ENS_DISAMBIGUATION_OPTION_UNSUPPORTED" for item in result.validation.findings)
    assert not any(item.verified for item in result.artifacts if item.kind.startswith("endnote_"))
