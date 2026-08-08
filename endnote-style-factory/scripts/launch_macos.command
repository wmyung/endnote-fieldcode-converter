#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
if [ -x ".venv/bin/python" ]; then
  exec .venv/bin/python -m endnote_style_factory serve
else
  exec python3 -m endnote_style_factory serve
fi
