from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = os.environ.copy()
ENV["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT), ENV.get("PYTHONPATH", "")])
ENV["PYTHONDONTWRITEBYTECODE"] = "1"
ENV["ENSF_WORKSPACE_ROOT"] = str(ROOT / ".verify-workspace")


def run(*args: str) -> None:
    print("+", " ".join(args))
    subprocess.run(args, cwd=ROOT, env=ENV, check=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest() -> int:
    manifest = ROOT / "MANIFEST_SHA256.txt"
    if not manifest.is_file():
        print("Manifest not present yet; skipping manifest verification")
        return 0
    checked = 0
    for line_number, raw in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        expected, relative = raw.split("  ", 1)
        path = ROOT / relative
        if not path.is_file():
            raise RuntimeError(f"Manifest entry missing at line {line_number}: {relative}")
        actual = sha256(path)
        if actual != expected:
            raise RuntimeError(f"Manifest mismatch: {relative}")
        checked += 1
    print(f"Manifest verified: {checked} files")
    return checked


def verify_zip(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"ZIP CRC failure: {bad}")
        print(f"ZIP verified: {path.name}, {len(archive.infolist())} entries")


def main() -> None:
    run(sys.executable, "scripts/generate_schemas.py")
    run(sys.executable, "-m", "compileall", "-q", "src", "tests", "scripts")
    if shutil.which("node"):
        run("node", "--check", "src/endnote_style_factory/static/app.js")
    run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider")
    run(sys.executable, "-m", "endnote_style_factory", "version")
    run(sys.executable, "-m", "endnote_style_factory", "--help")
    run(sys.executable, "-m", "endnote_style_factory", "compile", "--help")
    run(sys.executable, "-m", "endnote_style_factory", "extract", "--help")

    frontend = (ROOT / "src/endnote_style_factory/static/app.js").read_text(encoding="utf-8")
    finalizer = (ROOT / "src/endnote_style_factory/ens/finalize.py").read_text(encoding="utf-8")
    if "innerHTML" in frontend:
        raise RuntimeError("Frontend contains unsafe innerHTML usage")
    if "ENSF_NATIVE_FINALIZER" in finalizer:
        raise RuntimeError("Production native finalizer contains a forbidden environment bypass")
    print("Security source assertions passed")

    # Import and E2E checks are intentionally separate from pytest so release logs show them clearly.
    code = r'''
import hashlib, json, tempfile, zipfile
from pathlib import Path
import endnote_style_factory.compiler as compiler_module
from endnote_style_factory.compiler import compile_style
from endnote_style_factory.ens.finalize import NativeVerification
from endnote_style_factory.ens.style import EnsStyleDocument
from endnote_style_factory.models import CompileRequest, JournalStyleSpec
from endnote_style_factory.validator import validate_style_spec
from tests.helpers import synthetic_ens_bytes
root=Path.cwd()
spec=JournalStyleSpec.model_validate_json((root/'examples/example-style-spec.json').read_text())
report=validate_style_spec(spec, strict=True)
assert report.passed and report.score == 1.0
assert len(report.comparisons) == 4 and all(x.normalized_exact for x in report.comparisons)
seed=EnsStyleDocument.from_bytes(synthetic_ens_bytes())
patched,warnings=seed.patch(spec)
assert patched.semantic_mismatches(spec) == []
with tempfile.TemporaryDirectory() as td:
    seed_path=Path(td)/'seed.ens'; seed_path.write_bytes(synthetic_ens_bytes())
    draft=compile_style(CompileRequest(spec=spec,seed_ens_path=str(seed_path),output_dir=td,mode='draft',finalize_with_endnote=False))
    assert draft.success and any(a.kind=='endnote_draft' for a in draft.artifacts)
with tempfile.TemporaryDirectory() as td:
    seed_path=Path(td)/'seed.ens'; seed_path.write_bytes(synthetic_ens_bytes())
    compiler_module.finalize_with_endnote=lambda *args, **kwargs: NativeVerification(
        attempted=True,opened=True,resaved=True,platform='test',application='test-double',
        message='Injected native verification succeeded',details={'test_only': True}
    )
    strict=compile_style(CompileRequest(spec=spec,seed_ens_path=str(seed_path),output_dir=td,mode='strict_native',finalize_with_endnote=True))
    assert strict.success and any(a.kind=='endnote_style' and a.verified for a in strict.artifacts)
print('Sample E2E verified: 4/4 exact examples; draft and strict-mock paths pass')
'''
    run(sys.executable, "-c", code)

    for schema in (ROOT / "schemas").glob("*.json"):
        json.loads(schema.read_text(encoding="utf-8"))
    json.loads((ROOT / "examples" / "example-style-spec.json").read_text(encoding="utf-8"))
    json.loads((ROOT / "examples" / "manual-mapping.example.json").read_text(encoding="utf-8"))
    print("JSON documents parsed successfully")

    verify_manifest()
    for candidate in ROOT.parent.glob(f"{ROOT.name}*.zip"):
        verify_zip(candidate)
    print("BUILD VERIFICATION PASSED")


if __name__ == "__main__":
    main()
