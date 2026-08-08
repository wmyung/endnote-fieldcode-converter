from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from .models import JournalStyleSpec, ManualOverrideSet


class OverrideError(ValueError):
    pass


def canonical_spec_sha256(spec: JournalStyleSpec) -> str:
    payload = json.dumps(
        spec.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _decode_pointer_token(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def _replace_pointer(document: Any, pointer: str, value: Any) -> None:
    if not pointer.startswith("/"):
        raise OverrideError("Override path must be an RFC 6901 JSON Pointer")
    tokens = [_decode_pointer_token(item) for item in pointer.split("/")[1:]]
    if not tokens:
        raise OverrideError("Replacing the specification root is not allowed")
    current = document
    for token in tokens[:-1]:
        if isinstance(current, list):
            try:
                current = current[int(token)]
            except (ValueError, IndexError) as exc:
                raise OverrideError(f"Invalid list index in override path: {pointer}") from exc
        elif isinstance(current, dict) and token in current:
            current = current[token]
        else:
            raise OverrideError(f"Override path does not exist: {pointer}")
    final = tokens[-1]
    if isinstance(current, list):
        try:
            index = int(final)
            current[index] = value
        except (ValueError, IndexError) as exc:
            raise OverrideError(f"Invalid list index in override path: {pointer}") from exc
    elif isinstance(current, dict) and final in current:
        current[final] = value
    else:
        raise OverrideError(f"Override path does not exist: {pointer}")


def apply_overrides(spec: JournalStyleSpec, override_set: ManualOverrideSet) -> JournalStyleSpec:
    if override_set.source_spec_sha256:
        actual = canonical_spec_sha256(spec)
        if actual != override_set.source_spec_sha256:
            raise OverrideError(
                "Override source_spec_sha256 does not match the supplied style specification"
            )
    value = deepcopy(spec.model_dump(mode="json"))
    audit_notes: list[str] = []
    for override in override_set.overrides:
        _replace_pointer(value, override.path, override.value)
        audit_notes.append(
            f"Manual override {override.path}: {override.reason} Evidence note: {override.evidence_note}"
        )
    value.setdefault("assumptions", []).extend(audit_notes)
    return JournalStyleSpec.model_validate(value)
