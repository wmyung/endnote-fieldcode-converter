#!/usr/bin/env python3
"""Compatibility launcher for the hardened repository-root converter."""
from __future__ import annotations
import runpy
from pathlib import Path

ROOT_SCRIPT = Path(__file__).resolve().parents[2] / "endnote_docx.py"
runpy.run_path(str(ROOT_SCRIPT), run_name="__main__")
