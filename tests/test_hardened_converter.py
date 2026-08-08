from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Dict, Optional

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree

from endnote_hardened.core import (
    Author,
    ConversionError,
    ConversionOptions,
    DocxPackage,
    NS_W,
    Reference,
    W,
    analyze_or_convert,
    build_ris_library,
    paragraph_style_digest,
    paragraph_visible_text,
    parse_metadata_file,
    story_parts,
    validate_bundle_zip,
)

CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def add_hyperlink(paragraph, text: str, url: str):
    part = paragraph.part
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    rpr.append(color)
    run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    run.append(t)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    return hyperlink


def create_basic_docx(path: str, body_text: str = "Text [1].", references=None) -> None:
    references = references or [
        "[1] Smith J, Doe A. First title. Journal One. 2020;12(3):1-5. doi:10.1000/test1",
        "[2] Jones K. Second title. Journal Two. 2021;2:10-20. PMID: 12345678",
    ]
    d = Document()
    d.add_paragraph(body_text)
    h = d.add_paragraph("References")
    h.style = "Heading 1"
    for ref in references:
        d.add_paragraph(ref)
    d.save(path)


def rewrite_zip(path: str, replacements: Dict[str, bytes], additions: Optional[Dict[str, bytes]] = None) -> None:
    additions = additions or {}
    temp = path + ".tmp"
    with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(temp, "w") as zout:
        seen = set()
        for info in zin.infolist():
            data = replacements.get(info.filename, zin.read(info.filename))
            zout.writestr(info, data)
            seen.add(info.filename)
        for name, data in additions.items():
            if name not in seen:
                zout.writestr(name, data)
    os.replace(temp, path)


def add_story_parts(path: str) -> None:
    with zipfile.ZipFile(path, "r") as z:
        content_types = etree.fromstring(z.read("[Content_Types].xml"))
        rels = etree.fromstring(z.read("word/_rels/document.xml.rels"))
    parts = [
        (
            "word/footnotes.xml",
            "/word/footnotes.xml",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes",
            "footnotes.xml",
            f'<w:footnotes xmlns:w="{NS_W}"><w:footnote w:id="1"><w:p><w:r><w:t>Footnote [1]</w:t></w:r></w:p></w:footnote></w:footnotes>'.encode(),
        ),
        (
            "word/endnotes.xml",
            "/word/endnotes.xml",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/endnotes",
            "endnotes.xml",
            f'<w:endnotes xmlns:w="{NS_W}"><w:endnote w:id="1"><w:p><w:r><w:t>Endnote [2]</w:t></w:r></w:p></w:endnote></w:endnotes>'.encode(),
        ),
        (
            "word/comments.xml",
            "/word/comments.xml",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments",
            "comments.xml",
            f'<w:comments xmlns:w="{NS_W}"><w:comment w:id="0" w:author="Tester"><w:p><w:r><w:t>Comment [1-2]</w:t></w:r></w:p></w:comment></w:comments>'.encode(),
        ),
    ]
    for i, (_, part_name, ctype, reltype, target, _) in enumerate(parts, 40):
        override = etree.Element(f"{{{CT_NS}}}Override")
        override.set("PartName", part_name)
        override.set("ContentType", ctype)
        content_types.append(override)
        rel = etree.Element(f"{{{REL_NS}}}Relationship")
        rel.set("Id", f"rId{i}")
        rel.set("Type", reltype)
        rel.set("Target", target)
        rels.append(rel)
    additions = {name: data for name, _, _, _, _, data in parts}
    rewrite_zip(
        path,
        {
            "[Content_Types].xml": etree.tostring(content_types, xml_declaration=True, encoding="UTF-8", standalone=True),
            "word/_rels/document.xml.rels": etree.tostring(rels, xml_declaration=True, encoding="UTF-8", standalone=True),
        },
        additions,
    )


def add_inline_sdt(path: str, target_text: str) -> None:
    with zipfile.ZipFile(path, "r") as z:
        root = etree.fromstring(z.read("word/document.xml"))
    for run in root.iter(W + "r"):
        text = "".join(t.text or "" for t in run.iter(W + "t"))
        if target_text in text:
            parent = run.getparent()
            pos = parent.index(run)
            parent.remove(run)
            sdt = etree.Element(W + "sdt")
            sdtpr = etree.SubElement(sdt, W + "sdtPr")
            etree.SubElement(sdtpr, W + "id", {W + "val": "987654"})
            etree.SubElement(sdtpr, W + "tag", {W + "val": "citation-control"})
            content = etree.SubElement(sdt, W + "sdtContent")
            content.append(run)
            parent.insert(pos, sdt)
            break
    rewrite_zip(path, {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})


def read_document_root(path: str):
    with zipfile.ZipFile(path, "r") as z:
        return etree.fromstring(z.read("word/document.xml"))


class HardenedConverterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def convert(self, input_path: Path, **kwargs):
        output = self.dir / (input_path.stem + "_EndNote.docx")
        options = ConversionOptions(str(input_path), str(output), force=True, **kwargs)
        result = analyze_or_convert(options)
        return result, output

    def test_multirun_numeric_author_year_and_superscript_preserve_text_and_style(self):
        p = self.dir / "multi.docx"
        d = Document()
        para = d.add_paragraph()
        r = para.add_run("Prior work ")
        r.bold = True
        r = para.add_run("[")
        r.italic = True
        r = para.add_run("1")
        r.bold = True
        r = para.add_run("-2]")
        r.italic = True
        para.add_run(" and Smith et al. (2020) showed this. ")
        r = para.add_run("2")
        r.font.superscript = True
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J, Doe A. First title. Journal One. 2020;12(3):1-5.")
        d.add_paragraph("[2] Jones K. Second title. Journal Two. 2021;2:10-20.")
        d.save(p)
        before_root = read_document_root(str(p))
        before_p = list(before_root.iter(W + "p"))[0]
        before_text = paragraph_visible_text(before_p)
        before_style = paragraph_style_digest(before_p)
        result, output = self.convert(p)
        self.assertTrue(result.success)
        after_root = read_document_root(str(output))
        after_p = list(after_root.iter(W + "p"))[0]
        self.assertEqual(before_text, paragraph_visible_text(after_p))
        self.assertEqual(before_style, paragraph_style_digest(after_p))
        self.assertEqual(result.report["summary"]["converted_citations"], 3)

    def test_nested_endnote_data_field_is_base64_and_parseable(self):
        p = self.dir / "field.docx"
        create_basic_docx(str(p), "Evidence [1-2].")
        result, output = self.convert(p)
        self.assertTrue(result.success)
        root = read_document_root(str(output))
        instr = [x.text or "" for x in root.iter(W + "instrText")]
        self.assertEqual(sum("ADDIN EN.CITE " in x for x in instr), 1)
        self.assertEqual(sum("ADDIN EN.CITE.DATA" in x for x in instr), 1)
        flddata = list(root.iter(W + "fldData"))
        self.assertEqual(len(flddata), 2)
        for node in flddata:
            payload = base64.b64decode("".join((node.text or "").split()))
            endnote = etree.fromstring(payload)
            self.assertEqual(endnote.tag, "EndNote")
            self.assertEqual(len(endnote.findall("Cite")), 2)
            self.assertTrue(all(c.find("record") is not None for c in endnote.findall("Cite")))
            keys = endnote.findall("./Cite/record/foreign-keys/key")
            self.assertTrue(keys)
            self.assertTrue(all(key.get("timestamp") for key in keys))

    def test_header_footer_footnote_endnote_comment_story_parts(self):
        p = self.dir / "stories.docx"
        d = Document()
        d.add_paragraph("Body [1].")
        section = d.sections[0]
        section.header.paragraphs[0].text = "Header [1]"
        section.footer.paragraphs[0].text = "Footer [2]"
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. J One. 2020;1:1-2.")
        d.add_paragraph("[2] Jones K. Second. J Two. 2021;2:3-4.")
        d.save(p)
        add_story_parts(str(p))
        result, output = self.convert(p)
        self.assertTrue(result.success)
        changed = set(result.report["summary"]["changed_story_parts"])
        self.assertTrue({"word/document.xml", "word/header1.xml", "word/footer1.xml", "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml"}.issubset(changed))
        pkg = DocxPackage(str(output))
        roots = story_parts(pkg)
        for name in ["word/header1.xml", "word/footer1.xml", "word/footnotes.xml", "word/endnotes.xml", "word/comments.xml"]:
            instr = [x.text or "" for x in roots[name].iter(W + "instrText")]
            self.assertTrue(any("ADDIN EN.CITE" in x for x in instr), name)

    def test_table_cell_is_converted(self):
        p = self.dir / "table.docx"
        d = Document()
        table = d.add_table(rows=1, cols=1)
        table.cell(0, 0).paragraphs[0].add_run("Cell citation [1]").bold = True
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        result, output = self.convert(p)
        self.assertTrue(result.success)
        root = read_document_root(str(output))
        cell = next(root.iter(W + "tc"))
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in cell.iter(W + "instrText")))

    def test_hyperlink_wrapper_and_relationship_are_preserved(self):
        p = self.dir / "hyperlink.docx"
        d = Document()
        para = d.add_paragraph("See ")
        add_hyperlink(para, "[1]", "https://example.org")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        before = read_document_root(str(p))
        before_links = [(x.get(qn("r:id")), paragraph_visible_text(x)) for x in before.iter(W + "hyperlink")]
        result, output = self.convert(p)
        self.assertTrue(result.success)
        after = read_document_root(str(output))
        after_links = [(x.get(qn("r:id")), paragraph_visible_text(x)) for x in after.iter(W + "hyperlink")]
        self.assertEqual(before_links, after_links)
        link = next(after.iter(W + "hyperlink"))
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in link.iter(W + "instrText")))

    def test_inline_content_control_is_not_split(self):
        p = self.dir / "sdt.docx"
        create_basic_docx(str(p), "Controlled [1] text.", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        add_inline_sdt(str(p), "Controlled [1] text.")
        result, output = self.convert(p)
        self.assertTrue(result.success)
        root = read_document_root(str(output))
        sdts = list(root.iter(W + "sdt"))
        self.assertEqual(len(sdts), 1)
        self.assertEqual(next(sdts[0].iter(W + "id")).get(W + "val"), "987654")
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in sdts[0].iter(W + "instrText")))

    def test_idempotent_second_conversion_is_byte_identical(self):
        p = self.dir / "idem.docx"
        create_basic_docx(str(p), "Evidence [1] and [2].")
        first, first_out = self.convert(p)
        self.assertTrue(first.success)
        second_out = self.dir / "idem_second.docx"
        second = analyze_or_convert(ConversionOptions(str(first_out), str(second_out), force=True))
        self.assertTrue(second.success)
        self.assertEqual(sha256(str(first_out)), sha256(str(second_out)))
        self.assertEqual(second.report["summary"]["converted_citations"], 0)

    def test_strict_unresolved_blocks_output_and_emits_mapping_template(self):
        p = self.dir / "unresolved.docx"
        create_basic_docx(str(p), "Known [1], missing [9].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "blocked.docx"
        result = analyze_or_convert(ConversionOptions(str(p), str(output), force=True, strict=True))
        self.assertFalse(result.success)
        self.assertFalse(output.exists())
        self.assertEqual(result.report["status"], "blocked_unresolved_citations")
        self.assertEqual(result.report["summary"]["unresolved_citations"], 1)
        self.assertTrue(result.report["manual_mapping_template"]["citation_overrides"])

    def test_manual_mapping_makes_document_without_reference_heading_convertible(self):
        p = self.dir / "manual.docx"
        d = Document()
        d.add_paragraph("Unknown citation (Alpha, 2022).")
        d.save(p)
        mapping = {
            "reference_overrides": [
                {
                    "id": "alpha2022",
                    "number": 1,
                    "rec_number": 1001,
                    "authors": [{"family": "Alpha", "given": "A"}],
                    "year": "2022",
                    "title": "Mapped title",
                    "container_title": "Mapped Journal",
                    "type": "journal_article",
                }
            ],
            "global_text_mappings": {"(Alpha, 2022)": ["alpha2022"]},
        }
        mapping_path = self.dir / "mapping.json"
        mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
        result, output = self.convert(p, mapping_path=str(mapping_path))
        self.assertTrue(result.success)
        self.assertTrue(output.exists())
        self.assertFalse(result.report["summary"]["bibliography_field_inserted"])
        self.assertEqual(result.report["summary"]["converted_citations"], 1)

    def test_ris_metadata_enriches_document_reference(self):
        p = self.dir / "ris.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. Incomplete title. 2020."])
        ris = self.dir / "refs.ris"
        ris.write_text(
            "\n".join(
                [
                    "TY  - JOUR",
                    "ID  - r1",
                    "N1  - 1",
                    "AU  - Smith, John",
                    "TI  - Incomplete title",
                    "JO  - Complete Journal",
                    "PY  - 2020",
                    "VL  - 9",
                    "IS  - 2",
                    "SP  - 10",
                    "EP  - 19",
                    "DO  - 10.1000/complete",
                    "ER  -",
                ]
            ),
            encoding="utf-8",
        )
        result, _ = self.convert(p, metadata_paths=[str(ris)])
        self.assertTrue(result.success)
        ref = result.report["references"][0]
        self.assertEqual(ref["doi"], "10.1000/complete")
        self.assertEqual(ref["container_title"], "Complete Journal")
        self.assertTrue(result.report["metadata_merge_events"])

    def test_bibliography_field_preserves_visible_reference_text(self):
        p = self.dir / "bib.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. Exact punctuation; retained. Journal. 2020;1:1-2."])
        before = [paragraph_visible_text(x) for x in read_document_root(str(p)).iter(W + "p")]
        result, output = self.convert(p)
        self.assertTrue(result.success)
        after_root = read_document_root(str(output))
        after = [paragraph_visible_text(x) for x in after_root.iter(W + "p")]
        self.assertEqual(before, after)
        self.assertEqual(sum("ADDIN EN.REFLIST" in (x.text or "") for x in after_root.iter(W + "instrText")), 1)

    def test_fullwidth_numeric_and_temporary_citations(self):
        p = self.dir / "unicode.docx"
        create_basic_docx(str(p), "Fullwidth ［1］ and temporary {Smith, 2020 #1}.", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        result, _ = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 2)
        kinds = {x["kind"] for x in result.report["citations"]}
        self.assertEqual(kinds, {"numeric", "temporary"})

    def test_in_place_conversion_creates_backup(self):
        p = self.dir / "inplace.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        original_hash = sha256(str(p))
        result = analyze_or_convert(ConversionOptions(str(p), str(p), force=True, in_place=True, backup=True))
        self.assertTrue(result.success)
        backup = Path(str(p) + ".pre-endnote.bak")
        self.assertTrue(backup.exists())
        self.assertEqual(original_hash, sha256(str(backup)))
        self.assertNotEqual(original_hash, sha256(str(p)))

    def test_unmodified_zip_member_payloads_are_identical(self):
        p = self.dir / "members.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        with zipfile.ZipFile(p, "a") as z:
            z.writestr("customPayload.bin", b"\x00\x01DO-NOT-CHANGE\xff")
        result, output = self.convert(p)
        self.assertTrue(result.success)
        with zipfile.ZipFile(p, "r") as a, zipfile.ZipFile(output, "r") as b:
            self.assertEqual(a.read("customPayload.bin"), b.read("customPayload.bin"))
            self.assertEqual(a.read("word/styles.xml"), b.read("word/styles.xml"))
        self.assertEqual(result.report["validation"]["unchanged_member_payload_errors"], [])

    def test_invalid_docx_is_rejected(self):
        p = self.dir / "bad.docx"
        p.write_bytes(b"not a zip")
        with self.assertRaises(ConversionError):
            analyze_or_convert(ConversionOptions(str(p), str(self.dir / "bad_out.docx"), force=True))

    def test_many_citations_in_one_paragraph_are_all_converted(self):
        p = self.dir / "many.docx"
        body = "A [1], B [2], C [1-2], D (1), E [1; 2]."
        create_basic_docx(str(p), body)
        result, _ = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 5)


    def test_cross_paragraph_field_results_are_not_reconverted(self):
        p = self.dir / "cross_paragraph_field.docx"
        d = Document()
        d.add_paragraph("Outside [1].")
        d.add_paragraph("TOC result [1]")
        d.add_paragraph("TOC result [2]")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.add_paragraph("[2] Jones K. Second. Journal. 2021;2:3-4.")
        d.save(p)
        root = read_document_root(str(p))
        paras = list(root.iter(W + "p"))
        begin = etree.Element(W + "r")
        etree.SubElement(begin, W + "fldChar", {W + "fldCharType": "begin"})
        instr_run = etree.Element(W + "r")
        instr = etree.SubElement(instr_run, W + "instrText")
        instr.text = " TOC \\o \"1-3\" "
        sep = etree.Element(W + "r")
        etree.SubElement(sep, W + "fldChar", {W + "fldCharType": "separate"})
        for node in reversed([begin, instr_run, sep]):
            paras[1].insert(0, node)
        end = etree.Element(W + "r")
        etree.SubElement(end, W + "fldChar", {W + "fldCharType": "end"})
        paras[2].append(end)
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        after = read_document_root(str(output))
        instrs = [x.text or "" for x in after.iter(W + "instrText")]
        self.assertEqual(sum(x.strip() == "ADDIN EN.CITE" for x in instrs), 1)
        self.assertEqual(sum(x.strip().startswith("TOC") for x in instrs), 1)

    def test_unrelated_custom_flddata_is_preserved_and_ignored(self):
        p = self.dir / "custom_flddata.docx"
        d = Document()
        d.add_paragraph("Evidence [1].")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        a = d.add_paragraph("Appendix")
        a.style = "Heading 1"
        d.add_paragraph("Custom field result")
        d.save(p)
        root = read_document_root(str(p))
        para = list(root.iter(W + "p"))[-1]
        payload = base64.b64encode(b"<CustomField><Value>unchanged</Value></CustomField>").decode("ascii")
        begin = etree.Element(W + "r")
        fld = etree.SubElement(begin, W + "fldChar", {W + "fldCharType": "begin"})
        etree.SubElement(fld, W + "fldData").text = payload
        instr_run = etree.Element(W + "r")
        etree.SubElement(instr_run, W + "instrText").text = " CUSTOM TEST "
        sep = etree.Element(W + "r")
        etree.SubElement(sep, W + "fldChar", {W + "fldCharType": "separate"})
        end = etree.Element(W + "r")
        etree.SubElement(end, W + "fldChar", {W + "fldCharType": "end"})
        for node in reversed([begin, instr_run, sep]):
            para.insert(0, node)
        para.append(end)
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p)
        self.assertTrue(result.success)
        after = read_document_root(str(output))
        values = ["".join((x.text or "").split()) for x in after.iter(W + "fldData")]
        self.assertIn(payload, values)
        reports = result.report["validation"]["field_data"]
        self.assertGreaterEqual(sum(x["non_endnote_flddata_total"] for x in reports), 1)

    def test_reference_table_across_cells_skips_reflist_safely(self):
        p = self.dir / "reference_table.docx"
        d = Document()
        d.add_paragraph("Evidence [1-2].")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        table = d.add_table(rows=2, cols=1)
        table.cell(0, 0).paragraphs[0].text = "[1] Smith J. First. Journal. 2020;1:1-2."
        table.cell(1, 0).paragraphs[0].text = "[2] Jones K. Second. Journal. 2021;2:3-4."
        d.save(p)

        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        self.assertFalse(result.report["summary"]["bibliography_field_inserted"])
        self.assertIn("cross table cells", result.report["summary"]["bibliography_field_reason"])
        root = read_document_root(str(output))
        self.assertFalse(any("ADDIN EN.REFLIST" in (x.text or "") for x in root.iter(W + "instrText")))

    def test_enw_bibtex_and_csl_json_metadata_enrichment(self):
        cases = {
            "enw": (
                "%0 Journal Article\n%A Smith, John\n%T Incomplete title\n%J ENW Journal\n%D 2020\n%V 4\n%N 2\n%P 10-20\n%R 10.1000/enw\n",
                ".enw",
                "10.1000/enw",
                "ENW Journal",
            ),
            "bibtex": (
                "@article{smith2020, author={Smith, John}, title={Incomplete title}, journal={BibTeX Journal}, year={2020}, volume={5}, number={3}, pages={21--30}, doi={10.1000/bib}}",
                ".bib",
                "10.1000/bib",
                "BibTeX Journal",
            ),
            "csl": (
                json.dumps([
                    {
                        "id": "smith2020",
                        "type": "article-journal",
                        "author": [{"family": "Smith", "given": "John"}],
                        "issued": {"date-parts": [[2020]]},
                        "title": "Incomplete title",
                        "container-title": "CSL Journal",
                        "volume": "6",
                        "issue": "1",
                        "page": "31-40",
                        "DOI": "10.1000/csl",
                    }
                ]),
                ".json",
                "10.1000/csl",
                "CSL Journal",
            ),
        }
        for name, (content, suffix, doi, journal) in cases.items():
            with self.subTest(name=name):
                manuscript = self.dir / f"metadata_{name}.docx"
                create_basic_docx(str(manuscript), "Evidence [1].", references=["[1] Smith J. Incomplete title. 2020."])
                metadata = self.dir / f"metadata_{name}{suffix}"
                metadata.write_text(content, encoding="utf-8")
                result, _ = self.convert(manuscript, metadata_paths=[str(metadata)])
                self.assertTrue(result.success)
                ref = result.report["references"][0]
                self.assertEqual(ref["doi"], doi)
                self.assertEqual(ref["container_title"], journal)

    def test_analyze_only_does_not_reject_or_replace_existing_output(self):
        p = self.dir / "analysis.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "analysis_EndNote.docx"
        output.write_bytes(b"SENTINEL-DO-NOT-REPLACE")
        before = output.read_bytes()
        result = analyze_or_convert(ConversionOptions(str(p), str(output), analyze_only=True))
        self.assertTrue(result.success)
        self.assertIsNone(result.output_path)
        self.assertEqual(output.read_bytes(), before)
        self.assertEqual(result.report["status"], "analysis_complete")

    def test_invalid_manual_mapping_is_rejected_explicitly(self):
        p = self.dir / "invalid_mapping.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        mapping = self.dir / "invalid_mapping.json"
        mapping.write_text(
            json.dumps(
                {
                    "version": 1,
                    "citation_overrides": [
                        {
                            "part": "word/document.xml",
                            "paragraph_index": 0,
                            "exact_text": "[1]",
                            "reference_ids": [],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ConversionError):
            self.convert(p, mapping_path=str(mapping))

    def test_digitally_signed_package_is_refused(self):
        p = self.dir / "signed.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        with zipfile.ZipFile(p, "a") as z:
            z.writestr("_xmlsignatures/origin.sigs", b"signature-placeholder")
        with self.assertRaises(ConversionError):
            self.convert(p)

    def test_ordinary_year_parenthetical_is_not_treated_as_citation(self):
        p = self.dir / "ordinary_year.docx"
        create_basic_docx(
            str(p),
            "The sample description (data collected during 2020) supports evidence [1].",
            references=["[1] Smith J. First. Journal. 2020;1:1-2."],
        )
        result, _ = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["citation_candidates"], 1)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)

    def test_bookmark_and_comment_range_markers_are_preserved(self):
        p = self.dir / "markers.docx"
        d = Document()
        para = d.add_paragraph("Evidence ")
        para.add_run("[1]")
        para.add_run(" remains.")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        root = read_document_root(str(p))
        para_xml = list(root.iter(W + "p"))[0]
        citation_run = [r for r in para_xml if r.tag == W + "r" and "[1]" in "".join(t.text or "" for t in r.iter(W + "t"))][0]
        idx = para_xml.index(citation_run)
        bstart = etree.Element(W + "bookmarkStart", {W + "id": "7", W + "name": "citeBookmark"})
        cstart = etree.Element(W + "commentRangeStart", {W + "id": "9"})
        bend = etree.Element(W + "bookmarkEnd", {W + "id": "7"})
        cend = etree.Element(W + "commentRangeEnd", {W + "id": "9"})
        para_xml.insert(idx, bstart)
        para_xml.insert(idx + 1, cstart)
        para_xml.insert(idx + 3, bend)
        para_xml.insert(idx + 4, cend)
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p)
        self.assertTrue(result.success)
        after = read_document_root(str(output))
        self.assertEqual([(x.get(W + "id"), x.get(W + "name")) for x in after.iter(W + "bookmarkStart")], [("7", "citeBookmark")])
        self.assertEqual([x.get(W + "id") for x in after.iter(W + "bookmarkEnd")], ["7"])
        self.assertEqual([x.get(W + "id") for x in after.iter(W + "commentRangeStart")], ["9"])
        self.assertEqual([x.get(W + "id") for x in after.iter(W + "commentRangeEnd")], ["9"])

    def test_inserted_track_change_is_converted_and_deleted_text_is_ignored(self):
        p = self.dir / "tracked.docx"
        d = Document()
        d.add_paragraph("placeholder")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.add_paragraph("[2] Jones K. Second. Journal. 2021;2:3-4.")
        d.save(p)
        root = read_document_root(str(p))
        para = list(root.iter(W + "p"))[0]
        for child in list(para):
            if child.tag != W + "pPr":
                para.remove(child)
        r1 = etree.SubElement(para, W + "r")
        etree.SubElement(r1, W + "t").text = "Inserted "
        ins = etree.SubElement(para, W + "ins", {W + "id": "21", W + "author": "Tester"})
        ir = etree.SubElement(ins, W + "r")
        etree.SubElement(ir, W + "t").text = "[1]"
        r2 = etree.SubElement(para, W + "r")
        t2 = etree.SubElement(r2, W + "t")
        t2.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t2.text = " and deleted "
        dele = etree.SubElement(para, W + "del", {W + "id": "22", W + "author": "Tester"})
        dr = etree.SubElement(dele, W + "r")
        etree.SubElement(dr, W + "t").text = "[2]"
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        after = read_document_root(str(output))
        ins_after = next(after.iter(W + "ins"))
        del_after = next(after.iter(W + "del"))
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in ins_after.iter(W + "instrText")))
        self.assertFalse(any("ADDIN EN.CITE" in (x.text or "") for x in del_after.iter(W + "instrText")))
        self.assertEqual("".join(x.text or "" for x in del_after.iter(W + "t")), "[2]")

    def test_textbox_paragraph_is_processed_once(self):
        p = self.dir / "textbox.docx"
        d = Document()
        d.add_paragraph("Anchor paragraph.")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        root = read_document_root(str(p))
        anchor = list(root.iter(W + "p"))[0]
        run = etree.SubElement(anchor, W + "r")
        pict = etree.SubElement(run, W + "pict")
        vns = "urn:schemas-microsoft-com:vml"
        shape = etree.SubElement(pict, f"{{{vns}}}shape")
        textbox = etree.SubElement(shape, f"{{{vns}}}textbox")
        content = etree.SubElement(textbox, W + "txbxContent")
        nested = etree.SubElement(content, W + "p")
        nested_run = etree.SubElement(nested, W + "r")
        etree.SubElement(nested_run, W + "t").text = "Textbox evidence [1]."
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        after = read_document_root(str(output))
        nested_after = next(after.iter(W + "txbxContent"))
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in nested_after.iter(W + "instrText")))
        outer = list(after.iter(W + "p"))[0]
        self.assertFalse(any("ADDIN EN.CITE" in (x.text or "") for x in outer if x.tag == W + "instrText"))

    def test_strict_unsafe_content_control_boundary_blocks_output(self):
        p = self.dir / "unsafe_sdt.docx"
        d = Document()
        d.add_paragraph("placeholder")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        root = read_document_root(str(p))
        para = list(root.iter(W + "p"))[0]
        for child in list(para):
            if child.tag != W + "pPr":
                para.remove(child)
        r = etree.SubElement(para, W + "r")
        etree.SubElement(r, W + "t").text = "["
        sdt = etree.SubElement(para, W + "sdt")
        etree.SubElement(sdt, W + "sdtPr")
        content = etree.SubElement(sdt, W + "sdtContent")
        sr = etree.SubElement(content, W + "r")
        etree.SubElement(sr, W + "t").text = "1] extra"
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})
        output = self.dir / "unsafe_sdt_EndNote.docx"
        result = analyze_or_convert(ConversionOptions(str(p), str(output), force=True, strict=True))
        self.assertFalse(result.success)
        self.assertFalse(output.exists())
        self.assertEqual(result.report["status"], "blocked_unsafe_ooxml_boundary")

    def test_lenient_unsafe_paragraph_rolls_back_without_inflating_count(self):
        p = self.dir / "lenient_rollback.docx"
        d = Document()
        d.add_paragraph("Safe [1].")
        d.add_paragraph("placeholder")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First. Journal. 2020;1:1-2.")
        d.save(p)
        root = read_document_root(str(p))
        para = list(root.iter(W + "p"))[1]
        for child in list(para):
            if child.tag != W + "pPr":
                para.remove(child)
        r = etree.SubElement(para, W + "r")
        etree.SubElement(r, W + "t").text = "["
        sdt = etree.SubElement(para, W + "sdt")
        etree.SubElement(sdt, W + "sdtPr")
        content = etree.SubElement(sdt, W + "sdtContent")
        sr = etree.SubElement(content, W + "r")
        etree.SubElement(sr, W + "t").text = "1] extra"
        rewrite_zip(str(p), {"word/document.xml": etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)})

        result, output = self.convert(p, strict=False)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        self.assertEqual(result.report["summary"]["skipped_unresolved_citations"], 1)
        after = read_document_root(str(output))
        paras = list(after.iter(W + "p"))
        self.assertTrue(any("ADDIN EN.CITE" in (x.text or "") for x in paras[0].iter(W + "instrText")))
        self.assertFalse(any("ADDIN EN.CITE" in (x.text or "") for x in paras[1].iter(W + "instrText")))

    def test_existing_report_requires_force_and_path_collisions_are_rejected(self):
        p = self.dir / "report_policy.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "report_policy_EndNote.docx"
        report = Path(str(output) + ".report.json")
        report.write_text("do not replace", encoding="utf-8")
        with self.assertRaises(ConversionError):
            analyze_or_convert(ConversionOptions(str(p), str(output)))
        result = analyze_or_convert(ConversionOptions(str(p), str(output), force=True))
        self.assertTrue(result.success)
        with self.assertRaises(ConversionError):
            analyze_or_convert(ConversionOptions(str(p), str(self.dir / "wrong.txt"), force=True))
        with self.assertRaises(ConversionError):
            analyze_or_convert(ConversionOptions(str(p), str(self.dir / "other.docx"), report_path=str(p), force=True))


    def test_default_library_exports_and_verified_bundle_are_created(self):
        p = self.dir / "library_outputs.docx"
        create_basic_docx(str(p), "Evidence [1-2].")
        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(set(result.library_paths), {"xml", "enw", "ris"})
        self.assertIsNotNone(result.bundle_path)
        self.assertTrue(output.exists())

        for fmt, path in result.library_paths.items():
            self.assertTrue(Path(path).exists(), fmt)
            parsed = parse_metadata_file(path)
            self.assertEqual(len(parsed), 2, fmt)
            self.assertEqual(parsed[0].title, "First title")
            self.assertEqual(parsed[0].year, "2020")
            self.assertEqual(parsed[0].doi, "10.1000/test1")
            self.assertEqual(parsed[0].number, 1)
            self.assertEqual(parsed[1].number, 2)
            self.assertEqual(parsed[1].pmid, "12345678")

        bundle = Path(result.bundle_path)
        self.assertTrue(bundle.exists())
        validation = validate_bundle_zip(str(bundle), 2)
        self.assertTrue(validation["ok"], validation)
        with zipfile.ZipFile(bundle, "r") as z:
            names = set(z.namelist())
            self.assertIn(output.name, names)
            self.assertIn(Path(result.report_path).name, names)
            self.assertIn("ENDNOTE_IMPORT_GUIDE_KO.txt", names)
            self.assertIn("PACKAGE_MANIFEST.json", names)
            self.assertIn("SHA256SUMS.txt", names)
            for path in result.library_paths.values():
                self.assertIn(Path(path).name, names)
            manifest = json.loads(z.read("PACKAGE_MANIFEST.json").decode("utf-8"))
            self.assertEqual(manifest["reference_records"], 2)
            self.assertFalse(manifest["native_endnote_library_generated"])

        report = json.loads(Path(result.report_path).read_text(encoding="utf-8"))
        self.assertTrue(report["library_exports"]["validation"]["ok"])
        self.assertTrue(report["bundle"]["validation"]["ok"])
        self.assertEqual(report["summary"]["library_files_created"], 3)

    def test_bundle_validator_rejects_checksum_drift_and_unmanifested_members(self):
        p = self.dir / "bundle_tamper.docx"
        create_basic_docx(str(p), "Evidence [1-2].")
        result, _ = self.convert(p)
        self.assertTrue(result.success)

        checksum_drift = self.dir / "bundle_checksum_drift.zip"
        shutil.copy2(result.bundle_path, checksum_drift)
        rewrite_zip(
            str(checksum_drift),
            {"SHA256SUMS.txt": b"0" * 64 + b"  nonexistent.txt\n"},
        )
        validation = validate_bundle_zip(str(checksum_drift), 2)
        self.assertFalse(validation["ok"])
        self.assertTrue(any("SHA256SUMS" in error for error in validation["errors"]))

        extra_member = self.dir / "bundle_extra_member.zip"
        shutil.copy2(result.bundle_path, extra_member)
        rewrite_zip(str(extra_member), {}, {"unexpected.bin": b"unexpected"})
        validation = validate_bundle_zip(str(extra_member), 2)
        self.assertFalse(validation["ok"])
        self.assertTrue(any("unmanifested ZIP members" in error for error in validation["errors"]))

    def test_endnote_xml_uses_canonical_record_order_and_field_names(self):
        p = self.dir / "canonical_xml.docx"
        create_basic_docx(str(p), "Evidence [1-2].")
        result, _ = self.convert(p)
        self.assertTrue(result.success)

        root = etree.parse(result.library_paths["xml"]).getroot()
        records = root.findall("./records/record")
        self.assertEqual(len(records), 2)
        first_names = [child.tag for child in records[0]]
        self.assertEqual(
            first_names[:5],
            ["database", "source-app", "rec-number", "foreign-keys", "ref-type"],
        )
        order = {name: pos for pos, name in enumerate(first_names)}
        for before, after in [
            ("ref-type", "contributors"),
            ("contributors", "titles"),
            ("titles", "periodical"),
            ("periodical", "pages"),
            ("pages", "volume"),
            ("volume", "number"),
            ("number", "dates"),
            ("dates", "electronic-resource-num"),
            ("electronic-resource-num", "label"),
            ("label", "custom1"),
            ("custom1", "custom2"),
        ]:
            self.assertLess(order[before], order[after], f"{before} must precede {after}")

        second_names = [child.tag for child in records[1]]
        self.assertIn("accession-num", second_names)
        self.assertNotIn("accession-number", second_names)
        self.assertEqual(records[1].findtext("accession-num"), "12345678")
        self.assertEqual(records[0].findtext("custom2"), "Document reference number: 1")
        self.assertNotIn("book-title", first_names)
        self.assertTrue(all(record.find("foreign-keys/key").get("timestamp") is None for record in records))

    def test_ris_conference_and_web_types_roundtrip(self):
        refs = [
            Reference(
                id="conf-1",
                rec_number=1,
                number=1,
                ref_type="conference_paper",
                authors=[Author("Smith", "Jane")],
                title="Conference title",
                container_title="Annual Meeting",
                year="2025",
            ),
            Reference(
                id="web-2",
                rec_number=2,
                number=2,
                ref_type="webpage",
                title="Web title",
                year="2026",
                url="https://example.org/item",
            ),
        ]
        path = self.dir / "types.ris"
        path.write_bytes(build_ris_library(refs))
        text = path.read_text(encoding="utf-8-sig")
        self.assertIn("TY  - CPAPER", text)
        self.assertIn("TY  - ELEC", text)
        parsed = parse_metadata_file(str(path))
        self.assertEqual([ref.ref_type for ref in parsed], ["conference_paper", "webpage"])
        self.assertEqual([ref.number for ref in parsed], [1, 2])

    def test_external_endnote_record_number_is_not_a_document_reference_number(self):
        p = self.dir / "external_recnum.docx"
        create_basic_docx(
            str(p),
            "Evidence [1].",
            references=["[1] Smith J. Correct title. Correct Journal. 2020;1:1-2."],
        )
        metadata = self.dir / "unrelated.xml"
        metadata.write_text(
            """<?xml version="1.0" encoding="UTF-8"?>
<xml><records><record>
<rec-number>1</rec-number>
<ref-type name="Journal Article">17</ref-type>
<contributors><authors><author>Unrelated, Alice</author></authors></contributors>
<titles><title>Entirely unrelated title</title><secondary-title>Other Journal</secondary-title></titles>
<dates><year>1999</year></dates>
<electronic-resource-num>10.9999/unrelated</electronic-resource-num>
</record></records></xml>""",
            encoding="utf-8",
        )
        parsed = parse_metadata_file(str(metadata))
        self.assertEqual(parsed[0].rec_number, 1)
        self.assertIsNone(parsed[0].number)

        result, _ = self.convert(p, metadata_paths=[str(metadata)])
        self.assertTrue(result.success)
        self.assertEqual(result.report["references"][0]["title"], "Correct title")
        self.assertEqual(result.report["references"][0]["doi"], "")
        self.assertFalse(
            any(event.get("status") == "merged" for event in result.report["metadata_merge_events"])
        )

    def test_numeric_pmid_and_ris_id_are_not_document_reference_numbers(self):
        enw = self.dir / "external.enw"
        enw.write_text(
            "%0 Journal Article\n%A Smith, Jane\n%D 2020\n%T PMID record\n%M 12345678\n%F 1\n\n",
            encoding="utf-8",
        )
        parsed_enw = parse_metadata_file(str(enw))
        self.assertEqual(parsed_enw[0].pmid, "12345678")
        self.assertIsNone(parsed_enw[0].number)
        self.assertEqual(parsed_enw[0].rec_number, 1)

        ris = self.dir / "external.ris"
        ris.write_text(
            "TY  - JOUR\nID  - 1\nAU  - Smith, Jane\nPY  - 2020\nTI  - RIS record\nAN  - 87654321\nER  -\n",
            encoding="utf-8",
        )
        parsed_ris = parse_metadata_file(str(ris))
        self.assertEqual(parsed_ris[0].pmid, "87654321")
        self.assertIsNone(parsed_ris[0].number)
        self.assertEqual(parsed_ris[0].rec_number, 1)

    def test_unicode_library_exports_roundtrip(self):
        p = self.dir / "unicode_library.docx"
        create_basic_docx(
            str(p),
            "근거 [1].",
            references=["[1] 김철수, 이영희. 한국어 제목. 대한의학회지. 2024;10(2):1-5. doi:10.1234/korean"],
        )
        result, _ = self.convert(p)
        self.assertTrue(result.success)
        for path in result.library_paths.values():
            text = Path(path).read_text(encoding="utf-8-sig")
            self.assertIn("한국어 제목", text)
            parsed = parse_metadata_file(path)
            self.assertEqual(parsed[0].title, "한국어 제목")
            self.assertEqual(parsed[0].year, "2024")

    def test_generated_endnote_xml_can_enrich_a_second_conversion(self):
        source = self.dir / "source_library.docx"
        create_basic_docx(
            str(source),
            "Evidence [1].",
            references=["[1] Smith J. Complete title. Complete Journal. 2020;7(2):11-19. doi:10.5555/complete"],
        )
        first, _ = self.convert(source)
        self.assertTrue(first.success)

        target = self.dir / "target_library.docx"
        create_basic_docx(
            str(target),
            "Evidence [1].",
            references=["[1] Smith J. Complete title. 2020."],
        )
        second, _ = self.convert(target, metadata_paths=[first.library_paths["xml"]])
        self.assertTrue(second.success)
        self.assertEqual(second.report["references"][0]["doi"], "10.5555/complete")
        self.assertEqual(second.report["references"][0]["container_title"], "Complete Journal")

    def test_strict_block_leaves_no_library_or_bundle_artifacts(self):
        p = self.dir / "blocked_library.docx"
        create_basic_docx(str(p), "Missing [9].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "blocked_library_EndNote.docx"
        result = analyze_or_convert(ConversionOptions(str(p), str(output), force=True, strict=True))
        self.assertFalse(result.success)
        self.assertFalse(output.exists())
        self.assertFalse((self.dir / "blocked_library_EndNote_Library.xml").exists())
        self.assertFalse((self.dir / "blocked_library_EndNote_Library.enw").exists())
        self.assertFalse((self.dir / "blocked_library_EndNote_Library.ris").exists())
        self.assertFalse((self.dir / "blocked_library_EndNote_Package.zip").exists())

    def test_library_and_bundle_outputs_can_be_disabled(self):
        p = self.dir / "no_library.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        result, output = self.convert(p, export_library_files=False, create_bundle=False)
        self.assertTrue(result.success)
        self.assertTrue(output.exists())
        self.assertEqual(result.library_paths, {})
        self.assertIsNone(result.bundle_path)
        self.assertEqual(result.report["summary"]["library_files_created"], 0)
        self.assertFalse(result.report["bundle"]["enabled"])

    def test_native_endnote_extension_is_rejected_instead_of_faked(self):
        p = self.dir / "native_reject.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "native_reject_EndNote.docx"
        with self.assertRaises(ConversionError):
            analyze_or_convert(
                ConversionOptions(
                    str(p),
                    str(output),
                    library_base_path=str(self.dir / "fake.enl"),
                    force=True,
                )
            )

    def test_existing_library_or_bundle_requires_force(self):
        p = self.dir / "artifact_policy.docx"
        create_basic_docx(str(p), "Evidence [1].", references=["[1] Smith J. First. Journal. 2020;1:1-2."])
        output = self.dir / "artifact_policy_EndNote.docx"
        library_xml = self.dir / "artifact_policy_EndNote_Library.xml"
        library_xml.write_text("sentinel", encoding="utf-8")
        with self.assertRaises(ConversionError):
            analyze_or_convert(ConversionOptions(str(p), str(output)))
        result = analyze_or_convert(ConversionOptions(str(p), str(output), force=True))
        self.assertTrue(result.success)
        self.assertNotEqual(library_xml.read_text(encoding="utf-8-sig"), "sentinel")

    def test_references_section_stops_before_table_heading(self):
        p = self.dir / "references_then_table.docx"
        d = Document()
        d.add_paragraph("Evidence [1].")
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First title. Journal. 2020;1:1-2.")
        d.add_paragraph("Table 1. Participant characteristics.")
        d.save(p)
        result, output = self.convert(p)
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["references"], 1)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        self.assertTrue(output.exists())

    def test_adjacent_superscript_runs_are_split_into_independent_citations(self):
        p = self.dir / "adjacent_superscripts.docx"
        d = Document()
        para = d.add_paragraph("Evidence")
        first = para.add_run("1")
        first.font.superscript = True
        second = para.add_run("1")
        second.font.superscript = True
        h = d.add_paragraph("References")
        h.style = "Heading 1"
        d.add_paragraph("[1] Smith J. First title. Journal. 2020;1:1-2.")
        d.save(p)
        result, output = self.convert(p, citation_mode="superscript")
        self.assertTrue(result.success)
        self.assertEqual(result.report["summary"]["converted_citations"], 1)
        self.assertTrue(output.exists())


if __name__ == "__main__":
    unittest.main()
