from __future__ import annotations

import os
import platform
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from ..models import JournalStyleSpec
from .style import EnsFormatError, EnsInspection, EnsStyleDocument


@dataclass(frozen=True)
class SeedCandidate:
    path: str
    score: float
    inspection: dict
    reasons: list[str]


def default_style_directories() -> list[Path]:
    home = Path.home()
    system = platform.system()
    candidates: list[Path] = []
    if system == "Darwin":
        candidates.extend(
            [
                home / "Library" / "Application Support" / "EndNote" / "Styles",
                home / "Documents" / "EndNote" / "Styles",
                Path("/Applications/EndNote 2025.app/Contents/Resources/Styles"),
                Path("/Applications/EndNote 21.app/Contents/Resources/Styles"),
            ]
        )
    elif system == "Windows":
        documents = Path(os.environ.get("USERPROFILE", str(home))) / "Documents"
        appdata = Path(os.environ.get("APPDATA", ""))
        program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        candidates.extend(
            [
                documents / "EndNote" / "Styles",
                appdata / "EndNote" / "Styles",
                program_files / "EndNote 2025" / "Styles",
                program_files / "EndNote 21" / "Styles",
            ]
        )
    else:
        candidates.extend([home / "EndNote" / "Styles"])
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).casefold()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def iter_style_files(paths: Iterable[str | Path] | None = None, *, max_files: int = 10_000):
    count = 0
    for root in paths or default_style_directories():
        directory = Path(root).expanduser()
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.ens"):
            yield path
            count += 1
            if count >= max_files:
                return


def _score(inspection: EnsInspection, spec: JournalStyleSpec) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0
    requested_mode = str(spec.citation.mode)
    if inspection.citation_mode == requested_mode:
        score += 0.45
        reasons.append("citation mode matches")
    else:
        reasons.append(f"citation mode differs ({inspection.citation_mode})")
    requested_types = {str(template.reference_type) for template in spec.templates}
    actual_types = set(inspection.reference_types)
    if requested_types:
        coverage = len(requested_types & actual_types) / len(requested_types)
        score += coverage * 0.35
        reasons.append(f"reference-template coverage {coverage:.0%}")
    title = inspection.title.casefold()
    if requested_mode == "numeric" and any(word in title for word in ("vancouver", "number", "nature", "ama")):
        score += 0.10
        reasons.append("seed title suggests a numeric family")
    if requested_mode == "author_date" and any(word in title for word in ("author", "date", "harvard", "apa")):
        score += 0.10
        reasons.append("seed title suggests an author-date family")
    if inspection.roundtrip_exact:
        score += 0.10
        reasons.append("lossless binary round-trip")
    return min(1.0, score), reasons


def rank_seed_styles(
    spec: JournalStyleSpec,
    paths: Iterable[str | Path] | None = None,
    *,
    limit: int = 25,
    max_files: int = 10_000,
) -> list[SeedCandidate]:
    candidates: list[SeedCandidate] = []
    for path in iter_style_files(paths, max_files=max_files):
        try:
            inspection = EnsStyleDocument.from_file(path).inspect()
        except (OSError, EnsFormatError):
            continue
        score, reasons = _score(inspection, spec)
        candidates.append(
            SeedCandidate(
                path=str(path),
                score=score,
                inspection=asdict(inspection),
                reasons=reasons,
            )
        )
    candidates.sort(key=lambda item: (-item.score, item.path.casefold()))
    return candidates[:limit]
