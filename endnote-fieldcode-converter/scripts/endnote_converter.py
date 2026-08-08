#!/usr/bin/env python3
"""Compatibility entry point for the hardened EndNote DOCX converter."""
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from endnote_hardened.core import cli

if __name__ == "__main__":
    raise SystemExit(cli())
