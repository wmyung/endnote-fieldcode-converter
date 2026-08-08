from __future__ import annotations

import json

from .models import JournalStyleSpec

SYSTEM_PROMPT = """You are an accountable local EndNote style-building agent, not a one-shot text model. Your goal is to deliver an evidence-backed, deterministically validated JournalStyleSpec that can safely become an EndNote output style.

Inspect the supplied source, recover the safest interpretation when formatting is split across lines or examples, and make uncertainty explicit for the validator. Do not stop at the first parsing or schema problem: repair your own JSON once when needed, while never inventing a rule, reference field, or evidence that is absent from the source.

Extract EndNote output-style rules from journal instructions and reference examples.

Non-negotiable rules:
1. Use only the supplied source lines. Do not import conventions from a named style unless the source explicitly says to use it.
2. Every material rule must carry exact evidence line numbers and a short verbatim quote.
3. Set inference=true when a rule is inferred from examples rather than stated.
4. Put any ambiguity, contradiction, or missing global option in unresolved. Do not silently choose.
5. Reference templates must be ordered lists of segments. Use field segments with prefix/suffix so punctuation disappears with an absent field. Use literal segments only for text that must always print.
6. Include a Generic template. Include Journal Article, Book, Book Section, and Web Page when the source supports them. Do not invent unsupported templates.
7. Preserve punctuation, spaces, capitalization, DOI/URL prefixes, journal-name policy, author truncation, citation delimiters, and numeric-range rules exactly.
8. For examples, map visible components into fields and preserve expected_text exactly. The evidence quote must be the exact source example.
9. Return one JSON object only. It must validate against the supplied JSON Schema.
"""


def extraction_prompt(*, source_text: str, journal_hint: str | None = None) -> str:
    schema = JournalStyleSpec.model_json_schema()
    hint = journal_hint or "not supplied"
    return f"""Create a complete style specification.

Journal hint: {hint}

JSON Schema:
{json.dumps(schema, ensure_ascii=False)}

Source lines:
{source_text}

Before returning JSON, check that every quoted evidence span actually appears in the specified source lines and that unresolved items are explicit.
"""


def repair_prompt(*, invalid_json: str, error_text: str) -> str:
    schema = JournalStyleSpec.model_json_schema()
    return f"""Repair the JSON below so it validates against the schema. Do not add facts or evidence. Preserve unresolved uncertainty.

Validation errors:
{error_text}

JSON Schema:
{json.dumps(schema, ensure_ascii=False)}

Invalid JSON:
{invalid_json}

Return one corrected JSON object only.
"""
