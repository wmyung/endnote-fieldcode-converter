from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Iterable

from .blueprint import build_endnote_blueprint
from .csl import generate_csl
from .ens.finalize import finalize_with_endnote
from .ens.style import EnsCompatibilityError, EnsFormatError, EnsStyleDocument
from .models import (
    CompileArtifact,
    CompileMode,
    CompileRequest,
    CompileResult,
    ValidationFinding,
    ValidationReport,
    ValidationSeverity,
)
from .preview import write_preview
from .validator import validate_style_spec


class CompilationError(RuntimeError):
    pass


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z가-힣._-]+", "-", value.strip()).strip("-._")
    return cleaned or "EndNote-Style"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> Path:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _artifact(kind: str, path: Path, *, verified: bool = False, note: str | None = None) -> CompileArtifact:
    return CompileArtifact(kind=kind, path=str(path), sha256=_sha256(path), verified=verified, note=note)


def _make_stylepack(output: Path, files: Iterable[Path]) -> Path:
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(set(files), key=lambda item: item.name.casefold()):
            if path.is_file() and path != output:
                archive.write(path, arcname=path.name)
    return output


def _base_artifacts(
    *,
    spec_path: Path,
    validation_path: Path,
    blueprint_path: Path,
    preview_path: Path,
    csl_path: Path,
    validation: ValidationReport,
) -> list[CompileArtifact]:
    return [
        _artifact("style_spec", spec_path, verified=validation.passed),
        _artifact("validation_report", validation_path, verified=validation.passed),
        _artifact("endnote_blueprint", blueprint_path),
        _artifact("preview", preview_path),
        _artifact("audit_csl", csl_path, note="Audit byproduct; EndNote does not consume CSL files"),
    ]


def _persist_validation(path: Path, validation: ValidationReport) -> None:
    _write_json(path, validation.model_dump(mode="json"))


def _extend_backend_validation(validation: ValidationReport, spec, *, strict: bool) -> None:
    """Record features the current binary backend cannot prove or encode.

    Draft mode keeps unsupported requests as warnings. Strict-native mode converts features
    that would be silently lost into blockers. Settings intentionally preserved from the seed
    remain warnings because EndNote acceptance does not prove their exact value.
    """

    hard_severity = ValidationSeverity.BLOCKER if strict else ValidationSeverity.WARNING
    additions: list[ValidationFinding] = []

    def add(code: str, message: str, path: str, *, seed_dependent: bool = False) -> None:
        additions.append(
            ValidationFinding(
                code=code,
                severity=ValidationSeverity.WARNING if seed_dependent else hard_severity,
                message=message,
                path=path,
            )
        )

    segment_groups = [("citation.segments", spec.citation.segments)]
    segment_groups += [
        (f"templates[{index}].segments", template.segments)
        for index, template in enumerate(spec.templates)
    ]
    segment_groups.append(("bibliography.number_segments", spec.bibliography.number_segments))
    for base_path, segments in segment_groups:
        for index, segment in enumerate(segments):
            if str(segment.text_case) != "as_is":
                add(
                    "ENS_SEGMENT_TEXT_CASE_UNSUPPORTED",
                    "Per-segment text case is not encoded by the verified .ens backend.",
                    f"{base_path}[{index}].text_case",
                )
            if segment.kind == "field" and not segment.conditional:
                add(
                    "ENS_UNCONDITIONAL_AFFIX_UNSUPPORTED",
                    "Unconditional field affixes cannot be represented by the verified .ens backend.",
                    f"{base_path}[{index}].conditional",
                )

    if spec.citation.subsequent_citation_segments:
        add(
            "ENS_SUBSEQUENT_CITATION_TEMPLATE_UNSUPPORTED",
            "A distinct subsequent-citation template is not encoded by the current backend.",
            "citation.subsequent_citation_segments",
        )
    for field in (
        "disambiguate_add_names",
        "disambiguate_add_initials",
        "disambiguate_add_year_suffix",
    ):
        if getattr(spec.citation, field):
            add(
                "ENS_DISAMBIGUATION_OPTION_UNSUPPORTED",
                f"Citation option {field} is not encoded by the current backend.",
                f"citation.{field}",
            )
    if spec.citation.collapse_numeric_ranges and (
        spec.citation.range_delimiter != "-" or spec.citation.use_en_dash_for_ranges
    ):
        add(
            "ENS_RANGE_DELIMITER_UNSUPPORTED",
            "Custom numeric-range delimiters are not encoded by the current backend.",
            "citation.range_delimiter",
        )
    if str(spec.bibliography.repeated_author) != "repeat":
        add(
            "ENS_REPEATED_AUTHOR_UNSUPPORTED",
            "Repeated-author omission or dash substitution is not encoded by the current backend.",
            "bibliography.repeated_author",
        )
    if str(spec.bibliography.title_case) not in {"as_is", "title", "sentence"}:
        add(
            "ENS_TITLE_CASE_UNSUPPORTED",
            "The requested global title-case mode is not encoded by the current backend.",
            "bibliography.title_case",
        )
    for base_path, name_style in (
        ("citation.author_style", spec.citation.author_style),
        ("bibliography.author_style", spec.bibliography.author_style),
        ("bibliography.editor_style", spec.bibliography.editor_style),
    ):
        if str(name_style.delimiter_precedes_last) == "contextual":
            add(
                "ENS_CONTEXTUAL_NAME_DELIMITER_UNSUPPORTED",
                "Context-dependent last-name delimiters are not encoded by the current backend.",
                f"{base_path}.delimiter_precedes_last",
            )
    for base_path, keys in (
        ("citation.sort_keys", spec.citation.sort_keys),
        ("bibliography.sort_keys", spec.bibliography.sort_keys),
    ):
        for index, key in enumerate(keys):
            if str(key.direction) != "ascending":
                add(
                    "ENS_DESCENDING_SORT_UNSUPPORTED",
                    "Descending sort keys are not encoded by the verified .ens backend.",
                    f"{base_path}[{index}].direction",
                )

    if spec.bibliography.journal_name != "full":
        add(
            "ENS_SEED_JOURNAL_ABBREVIATION_UNVERIFIED",
            "Journal-name abbreviation selection is preserved from the seed and must be confirmed in EndNote.",
            "bibliography.journal_name",
            seed_dependent=True,
        )
    if spec.bibliography.line_spacing != 1.0:
        add(
            "ENS_SEED_LINE_SPACING_UNVERIFIED",
            "Bibliography line spacing is preserved from the seed and must be confirmed in EndNote.",
            "bibliography.line_spacing",
            seed_dependent=True,
        )
    if spec.bibliography.space_after_entry_points != 0.0:
        add(
            "ENS_SEED_ENTRY_SPACING_UNVERIFIED",
            "Spacing after bibliography entries is preserved from the seed and must be confirmed in EndNote.",
            "bibliography.space_after_entry_points",
            seed_dependent=True,
        )

    if not additions:
        return
    validation.findings.extend(additions)
    penalty = sum(0.03 if str(item.severity) == ValidationSeverity.WARNING.value else 0.35 for item in additions)
    validation.score = max(0.0, validation.score - penalty)
    if any(
        str(item.severity) in {ValidationSeverity.ERROR.value, ValidationSeverity.BLOCKER.value}
        for item in additions
    ):
        validation.passed = False


def compile_style(request: CompileRequest) -> CompileResult:
    mode = str(request.mode)
    strict = mode == CompileMode.STRICT_NATIVE.value
    validation = validate_style_spec(request.spec, strict=strict)
    if mode != CompileMode.BLUEPRINT_ONLY.value:
        _extend_backend_validation(validation, request.spec, strict=strict)
    root = Path(request.output_dir) if request.output_dir else Path(tempfile.mkdtemp(prefix="ensf-"))
    root.mkdir(parents=True, exist_ok=True)
    stem = _slug(request.spec.metadata.style_name)

    spec_path = _write_json(root / f"{stem}.style-spec.json", request.spec.model_dump(mode="json"))
    validation_path = _write_json(root / f"{stem}.validation.json", validation.model_dump(mode="json"))
    blueprint_path = _write_json(root / f"{stem}.endnote-blueprint.json", build_endnote_blueprint(request.spec))
    preview_path = write_preview(root / f"{stem}.preview.html", request.spec, validation)
    csl_path = root / f"{stem}.audit.csl"
    csl_path.write_bytes(generate_csl(request.spec))
    package_files: list[Path] = [spec_path, validation_path, blueprint_path, preview_path, csl_path]

    def base() -> list[CompileArtifact]:
        # Recompute every digest at return time, after validation may have changed.
        return _base_artifacts(
            spec_path=spec_path,
            validation_path=validation_path,
            blueprint_path=blueprint_path,
            preview_path=preview_path,
            csl_path=csl_path,
            validation=validation,
        )

    if mode == CompileMode.BLUEPRINT_ONLY.value:
        stylepack = _make_stylepack(root / f"{stem}.stylepack.zip", package_files)
        artifacts = base() + [_artifact("stylepack", stylepack, verified=validation.passed)]
        return CompileResult(
            success=True,
            blocked=False,
            message=(
                "Blueprint package created"
                if validation.passed
                else "Blueprint package created with validation findings that require review"
            ),
            validation=validation,
            artifacts=artifacts,
            diagnostics={"output_dir": str(root), "ens_requested": False},
        )

    if not validation.passed:
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact("stylepack", stylepack, verified=False, note="Compilation blocked by validation")
        ]
        return CompileResult(
            success=False,
            blocked=True,
            message="Compilation was blocked because the style specification did not pass validation",
            validation=validation,
            artifacts=artifacts,
            diagnostics={"output_dir": str(root)},
        )

    if not request.seed_ens_path:
        validation.findings.append(
            ValidationFinding(
                code="SEED_STYLE_REQUIRED",
                severity=ValidationSeverity.BLOCKER,
                message=(
                    "A valid EndNote .ens seed style is required so unknown container data can be preserved."
                ),
                path="seed_ens_path",
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [_artifact("stylepack", stylepack, verified=False)]
        return CompileResult(
            success=False,
            blocked=True,
            message="No EndNote seed style was supplied",
            validation=validation,
            artifacts=artifacts,
            diagnostics={"output_dir": str(root)},
        )

    try:
        seed = EnsStyleDocument.from_file(request.seed_ens_path)
        seed_inspection = seed.inspect()
        patched, patch_warnings = seed.patch(request.spec)
    except (OSError, EnsFormatError, EnsCompatibilityError) as exc:
        validation.findings.append(
            ValidationFinding(
                code="ENS_PATCH_FAILED",
                severity=ValidationSeverity.BLOCKER,
                message=str(exc),
                path="seed_ens_path",
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [_artifact("stylepack", stylepack, verified=False)]
        return CompileResult(
            success=False,
            blocked=True,
            message="The seed-backed EndNote compiler rejected the seed or requested transformation",
            validation=validation,
            artifacts=artifacts,
            diagnostics={"output_dir": str(root), "error": str(exc)},
        )

    draft_path = patched.write(root / f"{stem}.draft.ens")
    package_files.append(draft_path)
    diagnostics: dict[str, Any] = {
        "output_dir": str(root),
        "seed": seed_inspection.__dict__,
        "patch_warnings": patch_warnings,
        "draft_inspection": patched.inspect().__dict__,
    }

    if mode == CompileMode.DRAFT.value:
        stylepack = _make_stylepack(root / f"{stem}.draft.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact(
                "endnote_draft",
                draft_path,
                verified=False,
                note="Structurally self-audited, but not opened and re-saved by EndNote",
            ),
            _artifact("stylepack", stylepack, verified=False),
        ]
        return CompileResult(
            success=True,
            blocked=False,
            message="Draft .ens created; EndNote-native verification was not requested",
            validation=validation,
            artifacts=artifacts,
            diagnostics=diagnostics,
        )

    if not request.finalize_with_endnote:
        validation.findings.append(
            ValidationFinding(
                code="ENDNOTE_NATIVE_VERIFICATION_REQUIRED",
                severity=ValidationSeverity.BLOCKER,
                message="strict_native mode cannot disable EndNote-native finalization.",
                path="finalize_with_endnote",
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact("endnote_draft", draft_path, verified=False, note="Native verification was disabled"),
            _artifact("stylepack", stylepack, verified=False),
        ]
        return CompileResult(
            success=False,
            blocked=True,
            message="Strict mode blocked output because EndNote-native verification was disabled",
            validation=validation,
            artifacts=artifacts,
            diagnostics=diagnostics,
        )

    native = finalize_with_endnote(draft_path, executable=request.endnote_executable)
    diagnostics["native_verification"] = native.to_dict()
    if not native.verified:
        validation.findings.append(
            ValidationFinding(
                code="ENDNOTE_NATIVE_VERIFICATION_FAILED",
                severity=ValidationSeverity.BLOCKER,
                message=native.message,
                path=str(draft_path),
                details=native.details,
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact("endnote_draft", draft_path, verified=False, note=native.message),
            _artifact("stylepack", stylepack, verified=False),
        ]
        return CompileResult(
            success=False,
            blocked=True,
            message="A draft was created, but strict mode blocked the final .ens because EndNote did not verify it",
            validation=validation,
            artifacts=artifacts,
            diagnostics=diagnostics,
        )

    final_path = root / f"{stem}.ens"
    try:
        shutil.copy2(draft_path, final_path)
    except OSError as exc:
        validation.findings.append(
            ValidationFinding(
                code="ENDNOTE_FINAL_PROMOTION_FAILED",
                severity=ValidationSeverity.BLOCKER,
                message=str(exc),
                path=str(final_path),
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact("endnote_draft", draft_path, verified=False, note=str(exc)),
            _artifact("stylepack", stylepack, verified=False),
        ]
        return CompileResult(
            success=False,
            blocked=True,
            message="EndNote verified the draft, but the final style could not be copied",
            validation=validation,
            artifacts=artifacts,
            diagnostics=diagnostics,
        )
    package_files.remove(draft_path)
    package_files.append(final_path)
    try:
        verified_style = EnsStyleDocument.from_file(final_path)
        semantic_issues = verified_style.semantic_mismatches(request.spec)
        if semantic_issues:
            raise EnsCompatibilityError("; ".join(semantic_issues))
        diagnostics["final_inspection"] = verified_style.inspect().__dict__
    except (OSError, EnsFormatError, EnsCompatibilityError) as exc:
        validation.findings.append(
            ValidationFinding(
                code="ENDNOTE_RESAVE_VERIFICATION_FAILED",
                severity=ValidationSeverity.BLOCKER,
                message=str(exc),
                path=str(final_path),
            )
        )
        validation.passed = False
        _persist_validation(validation_path, validation)
        stylepack = _make_stylepack(root / f"{stem}.blocked.stylepack.zip", package_files)
        artifacts = base() + [
            _artifact("endnote_rejected", final_path, verified=False, note=str(exc)),
            _artifact("stylepack", stylepack, verified=False),
        ]
        return CompileResult(
            success=False,
            blocked=True,
            message="EndNote re-saved the style, but the resulting file failed structural or semantic verification",
            validation=validation,
            artifacts=artifacts,
            diagnostics=diagnostics,
        )

    try:
        draft_path.unlink(missing_ok=True)
    except OSError:
        diagnostics["draft_cleanup_warning"] = "The verified draft remained on disk because EndNote still held it open"
    stylepack = _make_stylepack(root / f"{stem}.stylepack.zip", package_files)
    artifacts = base() + [
        _artifact("endnote_style", final_path, verified=True),
        _artifact("stylepack", stylepack, verified=True),
    ]
    return CompileResult(
        success=True,
        blocked=False,
        message="EndNote-native verified .ens style created",
        validation=validation,
        artifacts=artifacts,
        diagnostics=diagnostics,
    )
