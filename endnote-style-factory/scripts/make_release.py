from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT.parent / f"{ROOT.name}.zip"
MANIFEST = ROOT / "MANIFEST_SHA256.txt"
EXCLUDES = {
    ".git",
    ".venv",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "dist",
    "build",
    ".coverage",
    "coverage.json",
    "htmlcov",
    ".verify-workspace",
}


def ignored(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if any(part in EXCLUDES or part.endswith(".egg-info") for part in relative.parts):
        return True
    if path == MANIFEST:
        return True
    if path.suffix in {".pyc", ".pyo"}:
        return True
    return False


def files() -> list[Path]:
    return sorted(
        (path for path in ROOT.rglob("*") if path.is_file() and not ignored(path)),
        key=lambda item: item.relative_to(ROOT).as_posix().casefold(),
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    # A previous release manifest must not be verified against files that may have changed.
    # Generate and verify the current tree first, then write the new manifest atomically below.
    MANIFEST.unlink(missing_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT)])
    subprocess.run([sys.executable, "scripts/generate_schemas.py"], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "scripts/verify_build.py"], cwd=ROOT, env=env, check=True)

    entries = files()
    manifest_text = "".join(
        f"{sha256(path)}  {path.relative_to(ROOT).as_posix()}\n" for path in entries
    )
    manifest_tmp = MANIFEST.with_suffix(".tmp")
    manifest_tmp.write_text(manifest_text, encoding="utf-8")
    manifest_tmp.replace(MANIFEST)
    entries = files() + [MANIFEST]

    if OUTPUT.exists():
        OUTPUT.unlink()
    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in entries:
            arcname = f"{ROOT.name}/{path.relative_to(ROOT).as_posix()}"
            archive.write(path, arcname=arcname)
    with zipfile.ZipFile(OUTPUT) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"ZIP CRC failed: {bad}")
    checksum = sha256(OUTPUT)
    checksum_path = OUTPUT.with_suffix(OUTPUT.suffix + ".sha256")
    checksum_path.write_text(f"{checksum}  {OUTPUT.name}\n", encoding="utf-8")
    print(f"Release: {OUTPUT}")
    print(f"SHA-256: {checksum}")
    print(f"Files: {len(entries)}")


if __name__ == "__main__":
    main()
