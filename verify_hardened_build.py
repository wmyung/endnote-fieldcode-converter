#!/usr/bin/env python3
"""Run the reproducible local verification suite for the hardened converter."""
from __future__ import annotations

import compileall
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(command: list[str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def main() -> int:
    print(f"Python: {sys.version.split()[0]}")
    if not compileall.compile_file(str(ROOT / "endnote_docx.py"), quiet=1):
        raise SystemExit("Compilation failed: endnote_docx.py")
    if not compileall.compile_file(str(ROOT / "tests" / "test_hardened_converter.py"), quiet=1):
        raise SystemExit("Compilation failed: tests/test_hardened_converter.py")
    run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
    run([sys.executable, "endnote_docx.py", "--help"])
    print("Hardened build verification: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
