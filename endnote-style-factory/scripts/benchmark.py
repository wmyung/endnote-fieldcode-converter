from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from endnote_style_factory.ens.style import EnsStyleDocument
from endnote_style_factory.ingest import ingest_text
from endnote_style_factory.models import JournalStyleSpec
from endnote_style_factory.preview import render_preview_html
from endnote_style_factory.validator import validate_style_spec
from tests.helpers import synthetic_ens_bytes


def measure(callable_, repeats: int) -> dict:
    process = psutil.Process(os.getpid())
    durations = []
    rss_before = process.memory_info().rss
    result = None
    for _ in range(repeats):
        start = time.perf_counter()
        result = callable_()
        durations.append(time.perf_counter() - start)
    rss_after = process.memory_info().rss
    return {
        "repeats": repeats,
        "mean_seconds": statistics.mean(durations),
        "median_seconds": statistics.median(durations),
        "min_seconds": min(durations),
        "max_seconds": max(durations),
        "rss_delta_bytes": rss_after - rss_before,
        "result_type": type(result).__name__,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    source_text = (ROOT / "examples" / "example-guidelines.txt").read_text(encoding="utf-8")
    spec = JournalStyleSpec.model_validate_json(
        (ROOT / "examples" / "example-style-spec.json").read_text(encoding="utf-8")
    )
    seed = EnsStyleDocument.from_bytes(synthetic_ens_bytes())

    report = {
        "python": sys.version,
        "platform": sys.platform,
        "cpu_count": psutil.cpu_count(),
        "total_memory_bytes": psutil.virtual_memory().total,
        "benchmarks": {
            "ingest_text": measure(lambda: ingest_text(source_text), args.repeats),
            "strict_validation": measure(lambda: validate_style_spec(spec, strict=True), args.repeats),
            "preview_render": measure(
                lambda: render_preview_html(spec, validate_style_spec(spec, strict=False)),
                args.repeats,
            ),
            "synthetic_ens_patch": measure(lambda: seed.patch(spec), args.repeats),
        },
        "note": "Local LLM inference is model- and hardware-dependent and is intentionally not benchmarked here.",
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(args.output)
    else:
        print(text)


if __name__ == "__main__":
    main()
