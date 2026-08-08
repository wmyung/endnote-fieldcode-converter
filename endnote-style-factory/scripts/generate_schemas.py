from __future__ import annotations

import json
from pathlib import Path

from endnote_style_factory.models import JournalStyleSpec, ManualOverrideSet


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    write(root / "schemas" / "journal-style-spec.schema.json", JournalStyleSpec.model_json_schema())
    write(root / "schemas" / "manual-mapping.schema.json", ManualOverrideSet.model_json_schema())
    print("Schemas generated")


if __name__ == "__main__":
    main()
