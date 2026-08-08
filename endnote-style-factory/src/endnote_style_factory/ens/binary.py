from __future__ import annotations

import copy
import struct
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Sequence


class EnsFormatError(ValueError):
    pass


def unpack_int(data: bytes) -> int:
    return int.from_bytes(data, "little", signed=False)


def pack_int(value: int, length: int = 4) -> bytes:
    if value < 0:
        raise ValueError("EndNote integers must be non-negative")
    return int(value).to_bytes(length, "little", signed=False)


def _legacy_padding_length(declared_size: int) -> int:
    # The historical EndNote reader used by Zotero consumed `size + size % 4`.
    # EndNote payloads are UTF-16/word aligned, so observed remainders are 0 or 2.
    remainder = declared_size % 4
    return remainder if remainder in {0, 2} else (-declared_size) % 4


@dataclass
class RawChunk:
    data: bytes

    def serialize(self) -> bytes:
        return self.data


@dataclass
class EnsNode:
    code: int
    dle: int
    field_type: int
    flags: int
    declared_size: int | None
    payload: bytes
    padding: bytes = b""
    children: list[RawChunk | "EnsNode"] | None = None
    original: bytes | None = None
    dirty: bool = False
    special_short: bool = False

    def clone(self) -> "EnsNode":
        return copy.deepcopy(self)

    def mark_dirty(self) -> None:
        self.dirty = True

    def is_dirty_recursive(self) -> bool:
        if self.dirty:
            return True
        if self.children is None:
            return False
        return any(isinstance(item, EnsNode) and item.is_dirty_recursive() for item in self.children)

    def current_payload(self) -> bytes:
        if self.children is None:
            return self.payload
        return b"".join(item.serialize() for item in self.children)

    def set_payload(self, value: bytes) -> None:
        self.payload = value
        self.children = None
        self.padding = b""
        self.dirty = True

    def set_children(self, children: Sequence[RawChunk | "EnsNode"]) -> None:
        self.children = list(children)
        self.payload = b""
        self.padding = b""
        self.dirty = True

    def serialize(self) -> bytes:
        if self.original is not None and not self.is_dirty_recursive():
            return self.original
        if self.field_type in {0x00, 0x03} or self.declared_size is None:
            return bytes((self.code, self.dle, self.field_type, self.flags)) + self.payload[:4].ljust(4, b"\x00")
        body = self.current_payload()
        declared = 8 + len(body)
        padding_len = _legacy_padding_length(declared)
        if padding_len:
            pad = self.padding[:padding_len].ljust(padding_len, b"\x00")
        else:
            pad = b""
        return (
            bytes((self.code, self.dle, self.field_type, self.flags))
            + struct.pack("<I", declared)
            + body
            + pad
        )


Element = RawChunk | EnsNode


def _looks_like_tag(data: bytes, offset: int) -> bool:
    if offset < 0 or offset + 8 > len(data):
        return False
    code, dle, field_type = data[offset], data[offset + 1], data[offset + 2]
    if code in {0x10, 0x11, 0x12} and dle == 0x00 and field_type == 0x03:
        return True
    if dle not in {0x10, 0x11} or field_type not in {0x00, 0x01, 0x02, 0x03}:
        return False
    if field_type in {0x01, 0x02}:
        declared = unpack_int(data[offset + 4 : offset + 8])
        if declared < 8:
            return False
        consumed = declared + _legacy_padding_length(declared)
        if offset + consumed > len(data):
            return False
    return True


def _first_tag_offset(data: bytes, start: int = 0) -> int | None:
    for index in range(max(0, start), max(0, len(data) - 7)):
        if _looks_like_tag(data, index):
            return index
    return None


def parse_elements(data: bytes, *, strict: bool = False, depth: int = 0) -> list[Element]:
    if depth > 64:
        raise EnsFormatError("EndNote style nesting exceeds the safety limit")
    output: list[Element] = []
    offset = 0
    while offset < len(data):
        tag_offset = _first_tag_offset(data, offset)
        if tag_offset is None:
            output.append(RawChunk(data[offset:]))
            break
        if tag_offset > offset:
            output.append(RawChunk(data[offset:tag_offset]))
        offset = tag_offset
        code, dle, field_type, flags = data[offset : offset + 4]
        if code in {0x10, 0x11, 0x12} and dle == 0x00 and field_type == 0x03:
            original = data[offset : offset + 8]
            output.append(
                EnsNode(
                    code=code,
                    dle=dle,
                    field_type=field_type,
                    flags=flags,
                    declared_size=None,
                    payload=original[4:8],
                    original=original,
                    special_short=True,
                )
            )
            offset += 8
            continue
        if field_type in {0x00, 0x03}:
            original = data[offset : offset + 8]
            output.append(
                EnsNode(
                    code=code,
                    dle=dle,
                    field_type=field_type,
                    flags=flags,
                    declared_size=None,
                    payload=original[4:8],
                    original=original,
                )
            )
            offset += 8
            continue
        declared = unpack_int(data[offset + 4 : offset + 8])
        padding_len = _legacy_padding_length(declared)
        consumed = declared + padding_len
        if declared < 8 or offset + consumed > len(data):
            if strict:
                raise EnsFormatError(f"Invalid field size {declared} at offset 0x{offset:x}")
            output.append(RawChunk(data[offset:]))
            break
        payload = data[offset + 8 : offset + declared]
        padding = data[offset + declared : offset + consumed]
        original = data[offset : offset + consumed]
        children = parse_elements(payload, strict=False, depth=depth + 1)
        output.append(
            EnsNode(
                code=code,
                dle=dle,
                field_type=field_type,
                flags=flags,
                declared_size=declared,
                payload=payload,
                padding=padding,
                children=children,
                original=original,
            )
        )
        offset += consumed
    return output


def serialize_elements(elements: Iterable[Element]) -> bytes:
    return b"".join(element.serialize() for element in elements)


def direct_nodes(elements: Sequence[Element], code: int | None = None) -> list[EnsNode]:
    nodes = [element for element in elements if isinstance(element, EnsNode)]
    if code is None:
        return nodes
    return [node for node in nodes if node.code == code]


def first_direct(elements: Sequence[Element], code: int) -> EnsNode | None:
    for element in elements:
        if isinstance(element, EnsNode) and element.code == code:
            return element
    return None


def find_path(elements: Sequence[Element], codes: Sequence[int]) -> EnsNode | None:
    current_elements: Sequence[Element] = elements
    current: EnsNode | None = None
    for code in codes:
        current = first_direct(current_elements, code)
        if current is None:
            return None
        current_elements = current.children or []
    return current


def find_all_recursive(elements: Sequence[Element], code: int | None = None) -> Iterator[EnsNode]:
    for element in elements:
        if not isinstance(element, EnsNode):
            continue
        if code is None or element.code == code:
            yield element
        if element.children:
            yield from find_all_recursive(element.children, code)


def replace_direct_nodes(parent: EnsNode, code: int, replacements: Sequence[EnsNode]) -> None:
    children = list(parent.children or [])
    positions = [index for index, item in enumerate(children) if isinstance(item, EnsNode) and item.code == code]
    if not positions:
        children.extend(replacements)
    else:
        first, last = positions[0], positions[-1]
        prefix = children[:first]
        suffix = children[last + 1 :]
        children = prefix + list(replacements) + suffix
    parent.set_children(children)


def set_leaf_byte(node: EnsNode, value: int, *, index: int = 0) -> None:
    payload = bytearray(node.current_payload())
    if len(payload) <= index:
        raise EnsFormatError(f"Leaf 0x{node.code:02x} is too short")
    payload[index] = value & 0xFF
    node.set_payload(bytes(payload))


def set_leaf_int(node: EnsNode, value: int) -> None:
    length = max(1, len(node.current_payload()))
    node.set_payload(pack_int(value, length))


def decode_formatted_string(data: bytes) -> str:
    if len(data) < 8:
        return ""
    total = unpack_int(data[4:8])
    if total < 8:
        return ""
    text_length = min(total - 8, max(0, len(data) - 8))
    raw = data[8 : 8 + text_length]
    try:
        return raw.decode("utf-16le", errors="replace").replace("\u00fb", "")
    except UnicodeDecodeError:
        return ""


def encode_formatted_string(base: bytes, text: str) -> bytes:
    if len(base) < 8:
        base = b"\x00" * 8
    old_total = unpack_int(base[4:8])
    old_text_length = max(0, min(old_total - 8, len(base) - 8)) if old_total >= 8 else 0
    trailer = base[8 + old_text_length :]
    encoded = text.encode("utf-16le")
    total = 8 + len(encoded)
    return base[:4] + pack_int(total, 4) + encoded + trailer


def decode_utf16_loose(data: bytes) -> str:
    filtered = data.replace(b"\xfb", b"")
    if len(filtered) % 2:
        filtered = filtered[:-1]
    try:
        return filtered.decode("utf-16le", errors="replace").strip("\x00")
    except UnicodeDecodeError:
        return ""


def encode_utf16_like(base: bytes, text: str) -> bytes:
    marker_count = base.count(b"\xfb")
    terminator = b"\x00\x00" if base.endswith(b"\x00\x00") else b""
    return text.encode("utf-16le") + terminator + (b"\xfb" * marker_count)
