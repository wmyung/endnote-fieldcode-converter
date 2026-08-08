from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from ..models import (
    CitationMode,
    EndNoteField,
    JournalStyleSpec,
    NameStyle,
    ReferenceTemplate,
    TemplateSegment,
    TextCase,
)
from .binary import (
    Element,
    EnsFormatError,
    EnsNode,
    RawChunk,
    decode_formatted_string,
    decode_utf16_loose,
    direct_nodes,
    encode_formatted_string,
    encode_utf16_like,
    find_all_recursive,
    find_path,
    first_direct,
    pack_int,
    parse_elements,
    replace_direct_nodes,
    serialize_elements,
    set_leaf_byte,
    set_leaf_int,
    unpack_int,
)
from .codes import (
    CODE_TO_FIELD,
    CODE_TO_REFERENCE_TYPE,
    FIELD_CODES,
    FORMAT_BITS,
    HEADER_SIZE,
    REFERENCE_TYPE_CODES,
    SIGNATURES,
)


class EnsCompatibilityError(RuntimeError):
    pass


@dataclass(frozen=True)
class EnsInspection:
    signature: str
    sha256: str
    byte_length: int
    title: str
    citation_mode: str
    citation_fields: list[str]
    reference_types: list[str]
    roundtrip_exact: bool
    warnings: list[str]


class EnsStyleDocument:
    """Lossless parser and seed-backed modifier for EndNote .ens files.

    Unknown fields are preserved byte-for-byte. New output is only derived from a user-supplied,
    already valid EndNote style. This class intentionally does not synthesize a proprietary style
    container from an empty byte stream.
    """

    def __init__(self, header: bytes, elements: list[Element], original: bytes):
        self.header = header
        self.elements = elements
        self.original = original
        self._affix_base: bytes | None = None
        self._field_donor: EnsNode | None = None

    @classmethod
    def from_bytes(cls, data: bytes) -> "EnsStyleDocument":
        if len(data) < HEADER_SIZE:
            raise EnsFormatError("EndNote style is shorter than the 32-byte header")
        signature = data[8:16]
        if signature not in SIGNATURES:
            shown = signature.decode("latin-1", errors="replace")
            raise EnsFormatError(f"Unsupported EndNote style signature: {shown!r}")
        header = data[:HEADER_SIZE]
        elements = parse_elements(data[HEADER_SIZE:], strict=True)
        document = cls(header=header, elements=elements, original=data)
        if not document.roundtrip_exact():
            raise EnsFormatError("The seed style could not be losslessly round-tripped")
        return document

    @classmethod
    def from_file(cls, path: str | Path) -> "EnsStyleDocument":
        return cls.from_bytes(Path(path).read_bytes())

    def clone(self) -> "EnsStyleDocument":
        return copy.deepcopy(self)

    @property
    def signature(self) -> bytes:
        return self.header[8:16]

    def to_bytes(self) -> bytes:
        return self.header + serialize_elements(self.elements)

    def roundtrip_exact(self) -> bool:
        return self.to_bytes() == self.original

    def write(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.to_bytes())
        return target

    def _top(self, code: int, *, required: bool = True) -> EnsNode | None:
        node = first_direct(self.elements, code)
        if node is None and required:
            raise EnsCompatibilityError(f"Seed style is missing top-level field 0x{code:02X}")
        return node

    def _formatted_base_data(self) -> bytes:
        if self._affix_base is not None:
            return self._affix_base
        candidates: list[bytes] = []
        for code in (0x94, 0x95, ord("0"), ord("{"), ord("|"), 0x81):
            for node in find_all_recursive(self.elements, code):
                payload = node.current_payload()
                candidates.append(payload)
                if decode_formatted_string(payload) == "" and len(payload) >= 8:
                    self._affix_base = payload
                    return payload
        if candidates:
            self._affix_base = candidates[0]
            return candidates[0]
        raise EnsCompatibilityError("Seed style contains no reusable formatted-string structure")

    def _set_formatted(self, node: EnsNode, text: str) -> None:
        node.set_payload(encode_formatted_string(self._formatted_base_data(), text))

    def _variable_code(self, field_node: EnsNode) -> bytes:
        variable = first_direct(field_node.children or [], 0x91)
        if variable is None:
            return b""
        return variable.current_payload().rstrip(b"\x00")

    def _find_field_donor(self) -> EnsNode:
        if self._field_donor is not None:
            return self._field_donor
        for node in find_all_recursive(self.elements, 0x90):
            children = node.children or []
            if (
                first_direct(children, 0x91)
                and first_direct(children, 0x92)
                and first_direct(children, 0x94)
                and first_direct(children, 0x95)
            ):
                self._field_donor = node
                return node
        raise EnsCompatibilityError("Seed style contains no reusable template-field node")

    @staticmethod
    def _set_variable(field_node: EnsNode, variable_code: bytes) -> None:
        variable = first_direct(field_node.children or [], 0x91)
        if variable is None:
            raise EnsCompatibilityError("Template field donor is missing variable node 0x91")
        length = len(variable.current_payload())
        if length < len(variable_code):
            raise EnsCompatibilityError("Template variable storage is shorter than the requested code")
        variable.set_payload(variable_code.ljust(length, b"\x00"))
        field_node.mark_dirty()

    @staticmethod
    def _format_leaf(field_node: EnsNode) -> EnsNode:
        container = first_direct(field_node.children or [], 0x92)
        if container is None:
            raise EnsCompatibilityError("Template field donor is missing format node 0x92")
        direct = direct_nodes(container.children or [])
        if len(direct) >= 3 and len(direct[2].current_payload()) >= 4:
            return direct[2]
        candidates = [
            node
            for node in find_all_recursive(container.children or [])
            if len(node.current_payload()) == 4 and not node.children
        ]
        if not candidates:
            raise EnsCompatibilityError("Could not locate the field-format bitmask")
        return candidates[-1]

    @classmethod
    def _set_format(cls, field_node: EnsNode, font_style: str) -> None:
        if font_style not in FORMAT_BITS:
            raise EnsCompatibilityError(f"Unsupported EndNote font style: {font_style}")
        leaf = cls._format_leaf(field_node)
        leaf.set_payload(pack_int(FORMAT_BITS[font_style], len(leaf.current_payload())))
        field_node.mark_dirty()

    def _segment_to_field_node(self, segment: TemplateSegment) -> EnsNode:
        donor = self._find_field_donor().clone()
        prefix = segment.prefix
        suffix = segment.suffix
        if segment.singular_text is not None or segment.plural_text is not None:
            singular = segment.singular_text or ""
            plural = segment.plural_text or singular
            suffix += f"{singular}^{plural}"

        if segment.kind == "line_break":
            variable_code = b"\x05\x40"
        elif segment.kind == "literal":
            variable_code = b""
            prefix = f"{prefix}{segment.text}{suffix}"
            suffix = ""
        else:
            field_name = str(segment.field)
            try:
                variable_code = FIELD_CODES[field_name]
            except KeyError as exc:
                raise EnsCompatibilityError(f"No EndNote binary variable code for {field_name}") from exc

        self._set_variable(donor, variable_code)
        prefix_node = first_direct(donor.children or [], 0x94)
        suffix_node = first_direct(donor.children or [], 0x95)
        if prefix_node is None or suffix_node is None:
            raise EnsCompatibilityError("Template field donor is missing prefix/suffix nodes")
        self._set_formatted(prefix_node, prefix)
        self._set_formatted(suffix_node, suffix)
        self._set_format(donor, str(segment.font_style))
        donor.mark_dirty()
        return donor

    def _replace_template_fields(self, parent: EnsNode, segments: Sequence[TemplateSegment]) -> None:
        replacements = [self._segment_to_field_node(segment) for segment in segments]
        replace_direct_nodes(parent, 0x90, replacements)

    def title(self) -> str:
        node = self._top(0x10, required=False)
        return decode_utf16_loose(node.current_payload()) if node else ""

    def set_title(self, title: str) -> None:
        node = self._top(0x10)
        assert node is not None
        node.set_payload(encode_utf16_like(node.current_payload(), title))

    def _citation_template_parent(self, mode: str) -> EnsNode:
        if mode == CitationMode.NOTE.value:
            footnote = self._top(0x04)
            assert footnote is not None
            q = first_direct(footnote.children or [], ord("Q"))
            if q is not None:
                set_leaf_byte(q, 0x02)
            parent = find_path(footnote.children or [], [ord("U"), 0xA0, 0xA2])
            if parent is None:
                raise EnsCompatibilityError("Seed style does not contain a writable footnote template")
            return parent
        footnote = self._top(0x04, required=False)
        if footnote:
            q = first_direct(footnote.children or [], ord("Q"))
            if q is not None and q.current_payload():
                set_leaf_byte(q, 0x00)
        citation = self._top(0x03)
        assert citation is not None
        parent = find_path(citation.children or [], [ord("3"), 0xA0, 0xA2])
        if parent is None:
            raise EnsCompatibilityError("Seed style does not contain a writable in-text citation template")
        return parent

    def _bibliography_records_container(self) -> EnsNode:
        bibliography = self._top(0x02)
        assert bibliography is not None
        container = first_direct(bibliography.children or [], ord("#"))
        if container is None:
            raise EnsCompatibilityError("Seed style is missing bibliography reference templates")
        return container

    @staticmethod
    def _record_type(record: EnsNode) -> int | None:
        type_node = first_direct(record.children or [], 0xA1)
        payload = type_node.current_payload() if type_node else b""
        return payload[0] if payload else None

    @staticmethod
    def _set_record_type(record: EnsNode, type_code: int) -> None:
        type_node = first_direct(record.children or [], 0xA1)
        if type_node is None:
            raise EnsCompatibilityError("Reference-template donor is missing type node 0xA1")
        set_leaf_byte(type_node, type_code)
        record.mark_dirty()

    def _reference_record_donor(self, container: EnsNode) -> EnsNode:
        records = direct_nodes(container.children or [], 0xA0)
        if not records:
            raise EnsCompatibilityError("Seed style has no reference-template record to clone")
        for record in records:
            if self._record_type(record) == REFERENCE_TYPE_CODES["generic"]:
                return record
        return records[0]

    def _build_reference_record(self, donor: EnsNode, template: ReferenceTemplate) -> EnsNode:
        reference_type = str(template.reference_type)
        if reference_type not in REFERENCE_TYPE_CODES:
            raise EnsCompatibilityError(
                f"Reference type {reference_type!r} has no verified EndNote type code; use Generic or remove it"
            )
        record = donor.clone()
        self._set_record_type(record, REFERENCE_TYPE_CODES[reference_type])
        fields_parent = first_direct(record.children or [], 0xA2)
        if fields_parent is None:
            raise EnsCompatibilityError("Reference-template donor is missing field container 0xA2")
        self._replace_template_fields(fields_parent, template.segments)
        record.mark_dirty()
        return record

    @staticmethod
    def _set_direct_byte(parent: EnsNode, code: int, value: int, *, required: bool = True) -> None:
        node = first_direct(parent.children or [], code)
        if node is None:
            if required:
                raise EnsCompatibilityError(f"Seed style is missing option field 0x{code:02X}")
            return
        set_leaf_byte(node, value)
        parent.mark_dirty()

    def _patch_et_al(self, options: EnsNode, style: NameStyle) -> None:
        container = first_direct(options.children or [], ord("u"))
        if container is None:
            if style.et_al_enabled:
                raise EnsCompatibilityError("Seed style has no et-al option block")
            return
        self._set_direct_byte(container, ord("}"), 1 if style.et_al_enabled else 0)
        if style.et_al_enabled:
            min_node = first_direct(container.children or [], ord("~"))
            use_node = first_direct(container.children or [], 0x7F)
            if min_node is None or use_node is None:
                raise EnsCompatibilityError("Seed et-al block is missing numeric thresholds")
            set_leaf_int(min_node, style.et_al_min_authors or 1)
            set_leaf_int(use_node, style.et_al_use_first or 1)
            text_node = first_direct(container.children or [], 0x81)
            if text_node is not None:
                self._set_formatted(text_node, style.et_al_text)
            italic_node = first_direct(container.children or [], 0x80)
            if italic_node is not None:
                set_leaf_byte(italic_node, 1 if style.et_al_italic else 0)
        container.mark_dirty()

    def _patch_name_style(self, options: EnsNode, style: NameStyle) -> None:
        if style.order == "family_given":
            preference = 2 if style.name_part_separator == " " else 1
            first_pref, subsequent_pref = preference, preference
        else:
            first_pref, subsequent_pref = 0, 0
        self._set_direct_byte(options, ord("q"), first_pref)
        self._set_direct_byte(options, ord("r"), subsequent_pref)
        self._set_direct_byte(options, ord("s"), 2 if style.uppercase_family else 0)
        initial_map = {
            "full": 0,
            "spaced_with_periods": 1,
            "compact_with_periods": 2,
            "spaced": 3,
            "compact": 4,
            "none": 5,
        }
        initial_value = 5 if style.order == "family_only" else initial_map[style.initials]
        self._set_direct_byte(options, ord("p"), initial_value)

        list_root = first_direct(options.children or [], ord("t"))
        if list_root is not None:
            list_options = direct_nodes(list_root.children or [], ord("x"))
            conjunction = ""
            if style.conjunction == "and":
                conjunction = "and "
            elif style.conjunction == "ampersand":
                conjunction = "& "
            last_delimiter = f"{style.last_name_delimiter}{conjunction}"
            for list_option in list_options:
                delimiter_node = first_direct(list_option.children or [], ord("{"))
                last_node = first_direct(list_option.children or [], ord("|"))
                if delimiter_node is not None:
                    self._set_formatted(delimiter_node, style.name_delimiter)
                if last_node is not None:
                    self._set_formatted(last_node, last_delimiter)
                list_option.mark_dirty()
            list_root.mark_dirty()
        self._patch_et_al(options, style)
        options.mark_dirty()

    @staticmethod
    def _sort_field_code(field: str) -> bytes:
        try:
            return FIELD_CODES[field]
        except KeyError as exc:
            raise EnsCompatibilityError(f"Unsupported EndNote sort field: {field}") from exc

    def _patch_sort(self, sort: EnsNode, keys: Sequence[Any]) -> None:
        if any(str(key.direction) != "ascending" for key in keys):
            raise EnsCompatibilityError("Descending sort keys are not verified in the EndNote binary backend")
        count_node = first_direct(sort.children or [], 0xB2)
        fields_parent = first_direct(sort.children or [], 0xB3)
        if count_node is None or fields_parent is None:
            if keys:
                raise EnsCompatibilityError("Seed style has no writable sort definition")
            return
        donors = direct_nodes(fields_parent.children or [], 0xB4)
        if keys and not donors:
            raise EnsCompatibilityError("Seed style has no sort-key donor")
        replacements: list[EnsNode] = []
        for key in keys:
            donor = donors[0].clone()
            variable = first_direct(donor.children or [], 0xB5)
            if variable is None:
                raise EnsCompatibilityError("Sort-key donor is missing variable field 0xB5")
            code = self._sort_field_code(str(key.field))
            length = len(variable.current_payload())
            variable.set_payload(code.ljust(length, b"\x00"))
            donor.mark_dirty()
            replacements.append(donor)
        set_leaf_int(count_node, len(replacements))
        replace_direct_nodes(fields_parent, 0xB4, replacements)
        sort.mark_dirty()

    def _patch_global_options(self, spec: JournalStyleSpec) -> list[str]:
        warnings: list[str] = []
        bibliography = self._top(0x02)
        citation = self._top(0x03)
        assert bibliography is not None and citation is not None

        bib_options = first_direct(bibliography.children or [], ord("!"))
        if bib_options is None:
            raise EnsCompatibilityError("Seed style is missing bibliography author options")
        self._patch_name_style(bib_options, spec.bibliography.author_style)
        editor_options = first_direct(bibliography.children or [], ord('"'))
        if editor_options is not None:
            self._patch_name_style(editor_options, spec.bibliography.editor_style)

        citation_options = first_direct(citation.children or [], ord("4"))
        if citation_options is not None and str(spec.citation.mode) != CitationMode.NOTE.value:
            self._patch_name_style(citation_options, spec.citation.author_style)
        subsequent_options = first_direct(citation.children or [], ord("8"))
        if subsequent_options is not None:
            self._patch_et_al(subsequent_options, spec.citation.author_style)

        case_map = {
            TextCase.AS_IS.value: 0,
            TextCase.TITLE.value: 1,
            TextCase.SENTENCE.value: 2,
        }
        if str(spec.bibliography.title_case) in case_map:
            self._set_direct_byte(
                bibliography,
                ord(" "),
                case_map[str(spec.bibliography.title_case)],
                required=False,
            )
        else:
            warnings.append("The EndNote backend cannot verify the requested bibliography title case")

        indent_root = first_direct(bibliography.children or [], ord("&"))
        if indent_root is not None:
            self._set_direct_byte(indent_root, ord("e"), 1 if spec.bibliography.hanging_indent else 0)
        elif spec.bibliography.hanging_indent:
            raise EnsCompatibilityError("Seed style has no hanging-indent option")

        bib_sort_root = first_direct(bibliography.children or [], ord("'"))
        bib_sort = first_direct(bib_sort_root.children or [], 0xB1) if bib_sort_root else None
        if bib_sort is not None:
            self._patch_sort(bib_sort, spec.bibliography.sort_keys)
        elif spec.bibliography.sort_keys:
            raise EnsCompatibilityError("Seed style has no bibliography sort block")

        citation_sort_root = first_direct(citation.children or [], ord("5"))
        if citation_sort_root is not None:
            same_sort = [key.model_dump() for key in spec.citation.sort_keys] == [
                key.model_dump() for key in spec.bibliography.sort_keys
            ]
            use_bib = first_direct(citation_sort_root.children or [], 0xB0)
            if use_bib is not None and same_sort:
                set_leaf_byte(use_bib, 2)
            else:
                if use_bib is not None:
                    set_leaf_byte(use_bib, 0)
                citation_sort = first_direct(citation_sort_root.children or [], 0xB1)
                if citation_sort is not None:
                    self._patch_sort(citation_sort, spec.citation.sort_keys)
                elif spec.citation.sort_keys:
                    raise EnsCompatibilityError("Seed style has no citation sort block")

        delimiter_node = first_direct(citation.children or [], ord("0"))
        if delimiter_node is not None:
            self._set_formatted(delimiter_node, spec.citation.multiple_citation_delimiter)
        collapse_root = first_direct(citation.children or [], ord("6"))
        collapse_node = first_direct(collapse_root.children or [], 0xD0) if collapse_root else None
        if collapse_node is not None:
            set_leaf_byte(collapse_node, 1 if spec.citation.collapse_numeric_ranges else 0)
        elif spec.citation.collapse_numeric_ranges:
            raise EnsCompatibilityError("Seed style has no numeric-range collapse option")

        if spec.bibliography.journal_name != "full":
            warnings.append(
                "Journal-name abbreviation selection is preserved from the seed style and must be confirmed in EndNote"
            )
        if spec.bibliography.line_spacing != 1.0 or spec.bibliography.space_after_entry_points != 0.0:
            warnings.append(
                "Bibliography paragraph spacing is preserved from the seed style and must be confirmed in EndNote"
            )
        return warnings

    def _patch_bibliography_numbering(self, spec: JournalStyleSpec) -> None:
        bibliography = self._top(0x02)
        assert bibliography is not None
        prefix_parent = first_direct(bibliography.children or [], ord("$"))
        if prefix_parent is None:
            if spec.bibliography.numbered:
                raise EnsCompatibilityError("Seed style has no bibliography layout-prefix field")
            return
        segments = list(spec.bibliography.number_segments)
        if spec.bibliography.numbered and not segments:
            segments = [
                TemplateSegment(
                    kind="field",
                    field=EndNoteField.CITATION_NUMBER,
                    suffix=". ",
                )
            ]
        self._replace_template_fields(prefix_parent, segments if spec.bibliography.numbered else [])

    def patch(self, spec: JournalStyleSpec) -> tuple["EnsStyleDocument", list[str]]:
        patched = self.clone()
        warnings: list[str] = []
        patched.set_title(spec.metadata.style_name)
        citation_parent = patched._citation_template_parent(str(spec.citation.mode))
        patched._replace_template_fields(citation_parent, spec.citation.segments)

        records_container = patched._bibliography_records_container()
        donor = patched._reference_record_donor(records_container)
        records = [patched._build_reference_record(donor, template) for template in spec.templates]
        replace_direct_nodes(records_container, 0xA0, records)
        patched._patch_bibliography_numbering(spec)
        warnings.extend(patched._patch_global_options(spec))

        candidate = patched.to_bytes()
        # A successful reparse proves internal structural consistency, not EndNote acceptance.
        reparsed = EnsStyleDocument.from_bytes(candidate)
        semantic_issues = reparsed.semantic_mismatches(spec)
        if semantic_issues:
            raise EnsCompatibilityError("Patched style failed semantic self-audit: " + "; ".join(semantic_issues))
        return reparsed, warnings

    def _template_fields(self, parent: EnsNode) -> list[bytes]:
        return [self._variable_code(node) for node in direct_nodes(parent.children or [], 0x90)]

    def _field_binary_signature(self, field_node: EnsNode) -> tuple[str, str, str, int]:
        prefix_node = first_direct(field_node.children or [], 0x94)
        suffix_node = first_direct(field_node.children or [], 0x95)
        if prefix_node is None or suffix_node is None:
            raise EnsCompatibilityError("Template field is missing prefix/suffix nodes")
        format_bits = unpack_int(self._format_leaf(field_node).current_payload())
        return (
            self._variable_code(field_node).hex(),
            decode_formatted_string(prefix_node.current_payload()),
            decode_formatted_string(suffix_node.current_payload()),
            format_bits,
        )

    @staticmethod
    def _segment_binary_signature(segment: TemplateSegment) -> tuple[str, str, str, int]:
        prefix = segment.prefix
        suffix = segment.suffix
        if segment.singular_text is not None or segment.plural_text is not None:
            singular = segment.singular_text or ""
            plural = segment.plural_text or singular
            suffix += f"{singular}^{plural}"
        if segment.kind == "line_break":
            variable_code = b"\x05\x40"
        elif segment.kind == "literal":
            variable_code = b""
            prefix = f"{prefix}{segment.text}{suffix}"
            suffix = ""
        else:
            variable_code = FIELD_CODES[str(segment.field)]
        return (variable_code.hex(), prefix, suffix, FORMAT_BITS[str(segment.font_style)])

    def _template_binary_signature(self, parent: EnsNode) -> list[tuple[str, str, str, int]]:
        return [
            self._field_binary_signature(node)
            for node in direct_nodes(parent.children or [], 0x90)
        ]

    def reference_template_signatures(self) -> dict[str, list[tuple[str, str, str, int]]]:
        container = self._bibliography_records_container()
        output: dict[str, list[tuple[str, str, str, int]]] = {}
        for record in direct_nodes(container.children or [], 0xA0):
            type_code = self._record_type(record)
            type_name = CODE_TO_REFERENCE_TYPE.get(type_code) if type_code is not None else None
            fields_parent = first_direct(record.children or [], 0xA2)
            if type_name and fields_parent is not None:
                output[type_name] = self._template_binary_signature(fields_parent)
        return output

    def _citation_parent_for_inspection(self) -> EnsNode | None:
        footnote = self._top(0x04, required=False)
        if footnote is not None:
            mode_node = first_direct(footnote.children or [], ord("Q"))
            if mode_node and mode_node.current_payload() and mode_node.current_payload()[0] == 2:
                return find_path(footnote.children or [], [ord("U"), 0xA0, 0xA2])
        citation = self._top(0x03, required=False)
        if citation is None:
            return None
        return find_path(citation.children or [], [ord("3"), 0xA0, 0xA2])

    def citation_field_codes(self) -> list[bytes]:
        parent = self._citation_parent_for_inspection()
        return self._template_fields(parent) if parent else []

    def inferred_citation_mode(self) -> str:
        footnote = self._top(0x04, required=False)
        if footnote:
            q = first_direct(footnote.children or [], ord("Q"))
            if q and q.current_payload() and q.current_payload()[0] == 2:
                return CitationMode.NOTE.value
        codes = self.citation_field_codes()
        if FIELD_CODES[EndNoteField.CITATION_NUMBER.value] in codes:
            return CitationMode.NUMERIC.value
        if FIELD_CODES[EndNoteField.AUTHOR.value] in codes and FIELD_CODES[EndNoteField.YEAR.value] in codes:
            return CitationMode.AUTHOR_DATE.value
        if FIELD_CODES[EndNoteField.LABEL.value] in codes:
            return CitationMode.LABEL.value
        return CitationMode.UNKNOWN.value

    def reference_types(self) -> list[str]:
        try:
            container = self._bibliography_records_container()
        except EnsCompatibilityError:
            return []
        values = []
        for record in direct_nodes(container.children or [], 0xA0):
            code = self._record_type(record)
            if code is not None:
                values.append(CODE_TO_REFERENCE_TYPE.get(code, f"unknown_0x{code:02x}"))
        return values

    def semantic_mismatches(self, spec: JournalStyleSpec) -> list[str]:
        issues: list[str] = []
        if self.title() != spec.metadata.style_name:
            issues.append(f"style title {self.title()!r} != requested {spec.metadata.style_name!r}")
        if self.inferred_citation_mode() != str(spec.citation.mode):
            issues.append(
                f"citation mode {self.inferred_citation_mode()} != requested {spec.citation.mode}"
            )
        actual_types = set(self.reference_types())
        requested_types = {str(template.reference_type) for template in spec.templates}
        if actual_types != requested_types:
            issues.append(f"reference types {sorted(actual_types)} != requested {sorted(requested_types)}")

        citation_parent = self._citation_parent_for_inspection()
        if citation_parent is None:
            issues.append("citation template could not be decoded")
        else:
            citation_actual = self._template_binary_signature(citation_parent)
            citation_requested = [self._segment_binary_signature(item) for item in spec.citation.segments]
            if citation_actual != citation_requested:
                issues.append(
                    f"citation template signature {citation_actual!r} != requested {citation_requested!r}"
                )

        actual_templates = self.reference_template_signatures()
        for template in spec.templates:
            type_name = str(template.reference_type)
            expected = [self._segment_binary_signature(item) for item in template.segments]
            actual = actual_templates.get(type_name)
            if actual != expected:
                issues.append(
                    f"{type_name} template signature {actual!r} != requested {expected!r}"
                )
        return issues

    def inspect(self) -> EnsInspection:
        warnings: list[str] = []
        citation_codes = self.citation_field_codes()
        citation_fields = [CODE_TO_FIELD.get(code, f"0x{code.hex()}") for code in citation_codes]
        if not citation_fields:
            warnings.append("Citation template could not be decoded")
        return EnsInspection(
            signature=self.signature.decode("ascii", errors="replace"),
            sha256=hashlib.sha256(self.to_bytes()).hexdigest(),
            byte_length=len(self.to_bytes()),
            title=self.title(),
            citation_mode=self.inferred_citation_mode(),
            citation_fields=citation_fields,
            reference_types=self.reference_types(),
            roundtrip_exact=self.roundtrip_exact(),
            warnings=warnings,
        )
