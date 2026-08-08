from __future__ import annotations

import base64
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("endnote_docx", ROOT / "endnote_docx.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules["endnote_docx"] = MODULE
SPEC.loader.exec_module(MODULE)

W_NS = MODULE.NS_W
R_NS = MODULE.NS_R
W = "{%s}" % W_NS
R = "{%s}" % R_NS
XML = "{%s}" % MODULE.NS_XML
NSMAP = {
    "w": W_NS,
    "r": R_NS,
}


def run(parent, text="", bold=False, italic=False, superscript=False):
    r = etree.SubElement(parent, W + "r")
    if bold or italic or superscript:
        rpr = etree.SubElement(r, W + "rPr")
        if bold:
            etree.SubElement(rpr, W + "b")
        if italic:
            etree.SubElement(rpr, W + "i")
        if superscript:
            etree.SubElement(rpr, W + "vertAlign", {W + "val": "superscript"})
    if text:
        t = etree.SubElement(r, W + "t")
        if text.startswith(" ") or text.endswith(" "):
            t.set(XML + "space", "preserve")
        t.text = text
    return r


def paragraph(parent, chunks=None, style=None):
    p = etree.SubElement(parent, W + "p")
    if style:
        ppr = etree.SubElement(p, W + "pPr")
        etree.SubElement(ppr, W + "pStyle", {W + "val": style})
    for chunk in chunks or []:
        if isinstance(chunk, str):
            run(p, chunk)
        else:
            text, props = chunk
            run(p, text, **props)
    return p


def existing_endnote_field(parent):
    p = etree.SubElement(parent, W + "p")
    run(p, "Existing ")
    r = etree.SubElement(p, W + "r")
    etree.SubElement(r, W + "fldChar", {W + "fldCharType": "begin"})
    r = etree.SubElement(p, W + "r")
    instr = etree.SubElement(r, W + "instrText")
    instr.set(XML + "space", "preserve")
    instr.text = " ADDIN EN.CITE <EndNote><Cite><RecNum>1</RecNum><record><rec-number>1</rec-number></record></Cite></EndNote> "
    r = etree.SubElement(p, W + "r")
    etree.SubElement(r, W + "fldChar", {W + "fldCharType": "separate"})
    run(p, "[1]")
    r = etree.SubElement(p, W + "r")
    etree.SubElement(r, W + "fldChar", {W + "fldCharType": "end"})
    return p


def build_fixture(path: Path, unknown=False, complex_run=False, manual_literal=False, signed=False):
    document = etree.Element(W + "document", nsmap=NSMAP)
    body = etree.SubElement(document, W + "body")

    p = etree.SubElement(body, W + "p")
    run(p, "Evidence ", bold=True)
    hyperlink = etree.SubElement(p, W + "hyperlink", {R + "id": "rIdHyperlink"})
    run(hyperlink, "[1", italic=True)
    run(hyperlink, ",2]", italic=True)
    run(p, " and ")
    run(p, "［3］")
    run(p, " were reported by ")
    run(p, "Smith et al. (2020)")
    run(p, " and ")
    run(p, "{Jones, 2021 #2}")
    run(p, ".")

    p = etree.SubElement(body, W + "p")
    run(p, "A superscript source")
    run(p, "3", superscript=True)
    run(p, ".")

    table = etree.SubElement(body, W + "tbl")
    row = etree.SubElement(table, W + "tr")
    cell = etree.SubElement(row, W + "tc")
    paragraph(cell, ["Table finding (1)."])

    p = etree.SubElement(body, W + "p")
    etree.SubElement(p, W + "bookmarkStart", {W + "id": "1", W + "name": "bm1"})
    run(p, "Bookmark [1]")
    etree.SubElement(p, W + "bookmarkEnd", {W + "id": "1"})

    existing_endnote_field(body)

    if unknown:
        paragraph(body, ["Unknown citation [99]."])
    if complex_run:
        p = etree.SubElement(body, W + "p")
        r = run(p, "Complex [1] run")
        etree.SubElement(r, W + "tab")
    if manual_literal:
        paragraph(body, ["Nonstandard citation token XYZ."])

    paragraph(body, ["References"], style="Heading1")
    paragraph(body, ["1. Smith J. Trial title. Journal A. 2020;1(1):1-2."])
    paragraph(body, ["2. Jones K. Follow-up study. Journal B. 2021;2(2):3-4. PMID:12345678."])
    paragraph(body, ["3. Lee M. Third report. Journal C. 2022;3(1):5-6. doi:10.1000/test.3."])
    etree.SubElement(body, W + "sectPr")

    header = etree.Element(W + "hdr", nsmap=NSMAP)
    paragraph(header, ["Header citation [2]."])

    footnotes = etree.Element(W + "footnotes", nsmap=NSMAP)
    footnote = etree.SubElement(footnotes, W + "footnote", {W + "id": "1"})
    paragraph(footnote, ["Footnote citation [3]."])

    styles = etree.Element(W + "styles", nsmap={"w": W_NS})
    style = etree.SubElement(styles, W + "style", {W + "type": "paragraph", W + "styleId": "Heading1"})
    etree.SubElement(style, W + "name", {W + "val": "heading 1"})

    content_types = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
  <Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>
</Types>'''.encode()
    rels = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
    document_rels = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rIdHeader" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
  <Relationship Id="rIdFootnotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>
  <Relationship Id="rIdHyperlink" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.org" TargetMode="External"/>
</Relationships>'''
    core = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Fixture</dc:title></cp:coreProperties>'''

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", etree.tostring(document, xml_declaration=True, encoding="UTF-8", standalone=True))
        z.writestr("word/_rels/document.xml.rels", document_rels)
        z.writestr("word/header1.xml", etree.tostring(header, xml_declaration=True, encoding="UTF-8", standalone=True))
        z.writestr("word/footnotes.xml", etree.tostring(footnotes, xml_declaration=True, encoding="UTF-8", standalone=True))
        z.writestr("word/styles.xml", etree.tostring(styles, xml_declaration=True, encoding="UTF-8", standalone=True))
        z.writestr("docProps/core.xml", core)
        if signed:
            z.writestr("_xmlsignatures/sig1.xml", b"<Signature/>")


def visible_state(docx: Path):
    package = MODULE.DocxPackage.load(docx)
    roots, paragraphs = MODULE.prepare_roots(package, "all")
    return {
        part: [(MODULE.paragraph_visible_text(p), MODULE.paragraph_style_signature(p)) for p in ps]
        for part, ps in paragraphs.items()
    }


def count_token(docx: Path, token: bytes):
    with zipfile.ZipFile(docx) as z:
        return sum(z.read(name).count(token) for name in z.namelist() if name.endswith(".xml"))


class HardenedConverterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="endnote-hardened-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, expected=0):
        cmd = [sys.executable, str(ROOT / "endnote_docx.py"), *map(str, args)]
        proc = subprocess.run(cmd, text=True, capture_output=True)
        if proc.returncode != expected:
            self.fail(f"Command failed ({proc.returncode} != {expected})\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc

    def test_full_conversion_preserves_text_styles_and_unmodified_members(self):
        src = self.tmp / "fixture.docx"
        out = self.tmp / "fixture_EndNote.docx"
        report = self.tmp / "report.json"
        build_fixture(src)
        before = visible_state(src)
        with zipfile.ZipFile(src) as z:
            original_styles = z.read("word/styles.xml")
            original_core = z.read("docProps/core.xml")

        self.run_cli("-i", src, "-o", out, "--report", report, "--strict", "--citation-style", "all")
        self.assertTrue(out.exists())
        self.assertEqual(before, visible_state(out))
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(original_styles, z.read("word/styles.xml"))
            self.assertEqual(original_core, z.read("docProps/core.xml"))
            for part in ("word/document.xml", "word/header1.xml", "word/footnotes.xml"):
                root = etree.fromstring(z.read(part))
                result = MODULE.validate_field_structure(root, part)
                self.assertTrue(result["valid"], result["errors"])
            document_root = etree.fromstring(z.read("word/document.xml"))
            self.assertTrue(document_root.xpath(".//w:hyperlink//w:instrText[contains(., 'ADDIN EN.CITE')]", namespaces=NSMAP))
            self.assertTrue(document_root.xpath(".//w:bookmarkStart[@w:name='bm1']", namespaces=NSMAP))
            fld_data_nodes = document_root.xpath(".//w:fldData", namespaces=NSMAP)
            cite_data_fields = document_root.xpath(
                ".//w:instrText[contains(., 'ADDIN EN.CITE.DATA')]", namespaces=NSMAP
            )
            self.assertGreaterEqual(len(fld_data_nodes), 2)
            self.assertEqual(len(fld_data_nodes), len(cite_data_fields))
            for node in fld_data_nodes:
                decoded = base64.b64decode("".join((node.text or "").split()))
                payload = etree.fromstring(decoded)
                self.assertEqual(payload.tag, "EndNote")
                self.assertTrue(payload.xpath("./Cite/record"))

        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "converted")
        self.assertEqual(data["counts"]["unresolved"], 0)
        self.assertGreaterEqual(data["counts"]["converted"], 9)
        self.assertTrue(data["unchanged_member_byte_hashes_preserved"])
        self.assertTrue(data["validation"]["visible_text_and_character_properties_preserved"])
        self.assertGreaterEqual(count_token(out, b"ADDIN EN.CITE.DATA"), 9)
        self.assertEqual(count_token(out, b"ADDIN EN.REFLIST"), 1)

    def test_idempotence_does_not_nest_existing_endnote_fields(self):
        src = self.tmp / "fixture.docx"
        out1 = self.tmp / "one.docx"
        out2 = self.tmp / "two.docx"
        build_fixture(src)
        self.run_cli("-i", src, "-o", out1, "--strict", "--citation-style", "all")
        first_count = count_token(out1, b"ADDIN EN.CITE ")
        self.run_cli("-i", out1, "-o", out2, "--strict", "--citation-style", "all")
        second_count = count_token(out2, b"ADDIN EN.CITE ")
        self.assertEqual(first_count, second_count)
        self.assertEqual(visible_state(out1), visible_state(out2))

    def test_strict_unresolved_blocks_new_output_and_emits_mapping_template(self):
        src = self.tmp / "unknown.docx"
        out = self.tmp / "blocked.docx"
        report = self.tmp / "blocked.json"
        build_fixture(src, unknown=True)
        self.run_cli("-i", src, "-o", out, "--report", report, "--strict", expected=1)
        self.assertFalse(out.exists())
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "blocked")
        unresolved = data["manual_mapping_template"]["citation_mappings"]
        self.assertTrue(any(item["text"] == "[99]" for item in unresolved))

    def test_manual_mapping_resolves_nonstandard_or_missing_reference(self):
        src = self.tmp / "unknown.docx"
        analysis = self.tmp / "analysis.json"
        out = self.tmp / "resolved.docx"
        build_fixture(src, unknown=True)
        self.run_cli("-i", src, "--analyze", "--report", analysis, "--strict", expected=1)
        data = json.loads(analysis.read_text(encoding="utf-8"))
        template = data["manual_mapping_template"]
        template["additional_references"].append({
            "num": 99,
            "authors": ["Manual, M"],
            "title": "Manually supplied record",
            "journal": "Manual Journal",
            "year": "2023",
            "doi": "10.1000/manual.99",
        })
        for item in template["citation_mappings"]:
            if item["text"] == "[99]":
                item["reference_numbers"] = [99]
        mapping = self.tmp / "mapping.json"
        mapping.write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
        self.run_cli("-i", src, "-o", out, "--mapping", mapping, "--strict")
        self.assertTrue(out.exists())
        found_manual_doi = False
        with zipfile.ZipFile(out) as z:
            for name in z.namelist():
                if not name.endswith(".xml"):
                    continue
                root = etree.fromstring(z.read(name))
                for node in root.xpath(".//w:fldData", namespaces=NSMAP):
                    decoded = base64.b64decode("".join((node.text or "").split()))
                    if b"10.1000/manual.99" in decoded:
                        found_manual_doi = True
        self.assertTrue(found_manual_doi)

    def test_complex_run_fails_safely_without_partial_output(self):
        src = self.tmp / "complex.docx"
        out = self.tmp / "complex-out.docx"
        report = self.tmp / "complex.json"
        build_fixture(src, complex_run=True)
        self.run_cli("-i", src, "-o", out, "--report", report, "--strict", expected=1)
        self.assertFalse(out.exists())
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "blocked")
        self.assertTrue(any(issue["code"] == "citation-edit-failed" for issue in data["issues"]))


    def test_manual_exact_range_supports_nonstandard_citation_text(self):
        src = self.tmp / "manual-range.docx"
        out = self.tmp / "manual-range-out.docx"
        mapping_path = self.tmp / "manual-range.json"
        build_fixture(src, manual_literal=True)
        package = MODULE.DocxPackage.load(src)
        roots, paragraphs = MODULE.prepare_roots(package, "all")
        target_index = next(i for i, p in enumerate(paragraphs["word/document.xml"]) if "XYZ" in MODULE.paragraph_visible_text(p))
        target_text = MODULE.paragraph_visible_text(paragraphs["word/document.xml"][target_index])
        start = target_text.index("XYZ")
        mapping = {
            "version": 1,
            "document_sha256": MODULE.sha256_file(src),
            "citation_mappings": [{
                "part": "word/document.xml",
                "paragraph_index": target_index,
                "start": start,
                "end": start + 3,
                "text": "XYZ",
                "style": "manual-range",
                "reference_numbers": [1],
                "action": "map",
            }],
        }
        mapping_path.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
        self.run_cli("-i", src, "-o", out, "--mapping", mapping_path, "--strict")
        self.assertTrue(out.exists())
        with zipfile.ZipFile(out) as z:
            root = etree.fromstring(z.read("word/document.xml"))
            payloads = [base64.b64decode("".join((node.text or "").split())) for node in root.xpath(".//w:fldData", namespaces=NSMAP)]
        self.assertTrue(any(b"<DisplayText>XYZ</DisplayText>" in payload for payload in payloads))

    def test_in_place_mode_creates_validated_backup(self):
        src = self.tmp / "in-place.docx"
        build_fixture(src)
        original_hash = MODULE.sha256_file(src)
        self.run_cli("-i", src, "--in-place", "--strict")
        backup = src.with_name(src.name + ".pre-endnote.bak")
        self.assertTrue(backup.exists())
        self.assertEqual(MODULE.sha256_file(backup), original_hash)
        self.assertGreater(count_token(src, b"ADDIN EN.CITE.DATA"), 0)
        self.assertEqual(visible_state(backup), visible_state(src))

    def test_digitally_signed_package_is_refused_without_modification(self):
        src = self.tmp / "signed.docx"
        out = self.tmp / "signed-out.docx"
        build_fixture(src, signed=True)
        before_hash = MODULE.sha256_file(src)
        proc = self.run_cli("-i", src, "-o", out, "--strict", expected=2)
        self.assertIn("digital signature", proc.stderr.lower())
        self.assertFalse(out.exists())
        self.assertEqual(MODULE.sha256_file(src), before_hash)

    def test_metadata_parsers(self):
        ris = self.tmp / "library.ris"
        ris.write_text("""TY  - JOUR\nAU  - Doe, Jane\nTI  - RIS title\nJO  - RIS Journal\nPY  - 2024\nDO  - 10.1000/ris\nER  -\n""", encoding="utf-8")
        enw = self.tmp / "library.enw"
        enw.write_text("""%0 Journal Article\n%A Roe, John\n%T ENW title\n%J ENW Journal\n%D 2023\n%R 10.1000/enw\n""", encoding="utf-8")
        bib = self.tmp / "library.bib"
        bib.write_text("""@article{x, author={Moe, Ann}, title={Bib title}, journal={Bib Journal}, year={2022}, doi={10.1000/bib}}""", encoding="utf-8")
        js = self.tmp / "library.json"
        js.write_text(json.dumps([{"id": "z", "title": "JSON title", "author": [{"family": "Poe", "given": "P"}], "issued": {"date-parts": [[2021]]}, "DOI": "10.1000/json"}]), encoding="utf-8")
        issues = []
        records = MODULE.parse_metadata_files([ris, enw, bib, js], issues)
        self.assertFalse([i for i in issues if i.level == "error"])
        self.assertEqual(len(records), 4)
        self.assertEqual({r.doi for r in records}, {"10.1000/ris", "10.1000/enw", "10.1000/bib", "10.1000/json"})

    def test_reference_section_stops_at_explicit_sequence_boundary(self):
        document = etree.Element(W + "document", nsmap=NSMAP)
        body = etree.SubElement(document, W + "body")
        paragraph(body, ["References"])
        paragraph(body, ["1. Alpha A. First paper. Journal. 2020;1:1-2."])
        paragraph(body, ["2. Beta B. Second paper. Journal. 2021;2:3-4."])
        paragraph(body, [])
        paragraph(body, ["Post-reference narrative with a 2024 date."])
        table = etree.SubElement(body, W + "tbl")
        row = etree.SubElement(table, W + "tr")
        cell = etree.SubElement(row, W + "tc")
        paragraph(cell, ["34. Table value that is not a reference."])
        paragraphs = MODULE.paragraphs_in_root(document)
        section = MODULE.find_reference_section(paragraphs, {})
        issues = []
        references = MODULE.parse_reference_paragraphs(paragraphs, section, issues)
        self.assertEqual([record.num for record in references], [1, 2])
        self.assertEqual(len(section.entry_paragraph_indices), 2)
        self.assertTrue(section.safe_to_wrap)

    def test_lancet_selection_skips_frontmatter_and_decimal_fragments(self):
        document = etree.Element(W + "document", nsmap=NSMAP)
        body = etree.SubElement(document, W + "body")
        paragraph(body, ["Title"])
        author = paragraph(body, ["Author"])
        run(author, "1,2", superscript=True)
        paragraph(body, ["Abstract"])
        paragraph(body, ["Evidence.1 and estimate 1.18–1.81; another source"])
        run(body[-1], "2", superscript=True)
        paragraph(body, ["References"])
        paragraph(body, ["1. Alpha A. First paper. Journal. 2020;1:1-2."])
        paragraph(body, ["2. Beta B. Second paper. Journal. 2021;2:3-4."])
        paragraphs = MODULE.paragraphs_in_root(document)
        section = MODULE.find_reference_section(paragraphs, {})
        start = MODULE.find_citation_start_index(paragraphs, section, {})
        issues = []
        references = MODULE.parse_reference_paragraphs(paragraphs, section, issues)
        candidates = []
        for index in range(start, section.heading_index):
            candidates.extend(MODULE.detect_citations_in_paragraph("word/document.xml", index, paragraphs[index], references))
        effective, selected = MODULE.select_citation_style(candidates, "lancet")
        self.assertEqual(effective, "lancet")
        self.assertEqual([(candidate.style, candidate.reference_numbers) for candidate in selected], [
            ("numeric-plain", [1]),
            ("numeric-superscript", [2]),
        ])

    def test_adjacent_superscripts_in_different_wrappers_are_separate_citations(self):
        document = etree.Element(W + "document", nsmap=NSMAP)
        body = etree.SubElement(document, W + "body")
        paragraph(body, ["Abstract"])
        evidence = paragraph(body, ["Evidence"])
        hyperlink = etree.SubElement(evidence, W + "hyperlink")
        run(hyperlink, "1", superscript=True)
        insertion = etree.SubElement(evidence, W + "ins", {W + "id": "1"})
        run(insertion, "1", superscript=True)
        paragraph(body, ["References"])
        paragraph(body, ["1. Alpha A. First paper. Journal. 2020;1:1-2."])
        paragraphs = MODULE.paragraphs_in_root(document)
        section = MODULE.find_reference_section(paragraphs, {})
        issues = []
        references = MODULE.parse_reference_paragraphs(paragraphs, section, issues)
        candidates = MODULE.detect_citations_in_paragraph(
            "word/document.xml", 1, paragraphs[1], references
        )
        self.assertEqual(
            [(candidate.text, candidate.reference_numbers, candidate.status) for candidate in candidates],
            [("1", [1], "mapped"), ("1", [1], "mapped")],
        )
        decimal_text = "adjusted odds ratio 3.20; confidence interval"
        decimal_start = decimal_text.index("20")
        self.assertTrue(MODULE.blocked_superscript_context(decimal_text, decimal_start, decimal_start + 2))

    def test_citation_crossing_run_container_boundary_is_refused(self):
        paragraph_node = etree.Element(W + "p", nsmap=NSMAP)
        hyperlink = etree.SubElement(paragraph_node, W + "hyperlink", {R + "id": "rId1"})
        run(hyperlink, "[1")
        run(paragraph_node, "]")
        reference = MODULE.ReferenceRecord(num=1, raw_text="Reference", title="Reference", parsed=True)
        with self.assertRaises(MODULE.UnsafeEditError):
            MODULE.wrap_range_with_endnote_field(paragraph_node, 0, 3, "[1]", [reference])


if __name__ == "__main__":
    unittest.main(verbosity=2)
