from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Iterable

from endnote_style_factory.ens.codes import FIELD_CODES, REFERENCE_TYPE_CODES
from endnote_style_factory.models import EndNoteField, JournalStyleSpec, ReferenceType


def _padding(declared: int) -> bytes:
    remainder = declared % 4
    length = remainder if remainder in {0, 2} else (-declared) % 4
    return b"\x00" * length


def node(code: int, payload: bytes = b"", *, children: Iterable[bytes] | None = None) -> bytes:
    body = b"".join(children) if children is not None else payload
    declared = 8 + len(body)
    return bytes((code, 0x10, 0x01, 0x00)) + struct.pack("<I", declared) + body + _padding(declared)


def leaf(code: int, value: int | bytes = 0) -> bytes:
    if isinstance(value, int):
        payload = value.to_bytes(4, "little", signed=False)
    else:
        payload = value[:4].ljust(4, b"\x00")
    return bytes((code, 0x10, 0x03, 0x00)) + payload


def formatted(text: str = "") -> bytes:
    encoded = text.encode("utf-16le")
    return b"\x00\x00\x00\x00" + struct.pack("<I", 8 + len(encoded)) + encoded


def field_node(variable: bytes, prefix: str = "", suffix: str = "") -> bytes:
    format_container = node(
        0x92,
        children=[leaf(0x01, 0), leaf(0x02, 0), leaf(0x03, 0)],
    )
    return node(
        0x90,
        children=[
            node(0x91, variable[:2].ljust(4, b"\x00")),
            format_container,
            node(0x94, formatted(prefix)),
            node(0x95, formatted(suffix)),
        ],
    )


def etal_block() -> bytes:
    return node(
        ord("u"),
        children=[
            leaf(ord("}"), 1),
            leaf(ord("~"), 7),
            leaf(0x7F, 6),
            node(0x81, formatted("et al.")),
            leaf(0x80, 0),
        ],
    )


def name_options(code: int) -> bytes:
    list_option = node(
        ord("x"),
        children=[node(ord("{"), formatted(", ")), node(ord("|"), formatted(", "))],
    )
    return node(
        code,
        children=[
            leaf(ord("q"), 1),
            leaf(ord("r"), 1),
            leaf(ord("s"), 0),
            leaf(ord("p"), 4),
            node(ord("t"), children=[list_option]),
            etal_block(),
        ],
    )


def sort_block() -> bytes:
    donor = node(0xB4, children=[node(0xB5, FIELD_CODES[EndNoteField.AUTHOR.value].ljust(4, b"\x00"))])
    return node(0xB1, children=[leaf(0xB2, 1), node(0xB3, children=[donor])])


def reference_record(reference_type: str = ReferenceType.GENERIC.value) -> bytes:
    return node(
        0xA0,
        children=[
            leaf(0xA1, REFERENCE_TYPE_CODES[reference_type]),
            node(
                0xA2,
                children=[
                    field_node(FIELD_CODES[EndNoteField.AUTHOR.value], suffix=". "),
                    field_node(FIELD_CODES[EndNoteField.TITLE.value], suffix=". "),
                    field_node(FIELD_CODES[EndNoteField.YEAR.value], suffix="."),
                ],
            ),
        ],
    )


def synthetic_ens_bytes() -> bytes:
    header = bytearray(32)
    header[8:16] = b"RSFTSTYL"
    title = node(0x10, "Synthetic Vancouver Seed".encode("utf-16le"))
    bibliography = node(
        0x02,
        children=[
            name_options(ord("!")),
            name_options(ord('"')),
            leaf(ord(" "), 0),
            node(ord("&"), children=[leaf(ord("e"), 0)]),
            node(ord("'"), children=[sort_block()]),
            node(ord("$"), children=[field_node(FIELD_CODES[EndNoteField.CITATION_NUMBER.value], suffix=". ")]),
            node(
                ord("#"),
                children=[
                    reference_record(ReferenceType.GENERIC.value),
                    reference_record(ReferenceType.JOURNAL_ARTICLE.value),
                ],
            ),
        ],
    )
    citation = node(
        0x03,
        children=[
            name_options(ord("4")),
            name_options(ord("8")),
            node(
                ord("3"),
                children=[
                    node(
                        0xA0,
                        children=[
                            node(
                                0xA2,
                                children=[
                                    field_node(
                                        FIELD_CODES[EndNoteField.CITATION_NUMBER.value],
                                        prefix="[",
                                        suffix="]",
                                    )
                                ],
                            )
                        ],
                    )
                ],
            ),
            node(ord("0"), formatted(", ")),
            node(ord("5"), children=[leaf(0xB0, 2), sort_block()]),
            node(ord("6"), children=[leaf(0xD0, 1)]),
        ],
    )
    footnote = node(
        0x04,
        children=[
            leaf(ord("Q"), 0),
            node(
                ord("U"),
                children=[
                    node(
                        0xA0,
                        children=[node(0xA2, children=[field_node(FIELD_CODES[EndNoteField.CITATION_NUMBER.value])])],
                    )
                ],
            ),
        ],
    )
    return bytes(header) + title + bibliography + citation + footnote


def write_synthetic_ens(path: Path) -> Path:
    path.write_bytes(synthetic_ens_bytes())
    return path


def sample_spec(project_root: Path | None = None) -> JournalStyleSpec:
    root = project_root or Path(__file__).resolve().parents[1]
    value = json.loads((root / "examples" / "example-style-spec.json").read_text(encoding="utf-8"))
    return JournalStyleSpec.model_validate(value)
