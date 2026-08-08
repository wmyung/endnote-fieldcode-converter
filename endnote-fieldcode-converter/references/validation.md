# Validation guide

## Automated acceptance

A complete output set is committed only after staging artifacts pass the following checks.

### DOCX

1. ZIP CRC and required `word/document.xml` checks.
2. Strict XML parsing for every processed Word story part.
3. Visible paragraph text equality before and after conversion.
4. Character-by-character run-property equality.
5. Exact expected `ADDIN EN.CITE`, `ADDIN EN.CITE.DATA`, and `ADDIN EN.REFLIST` counts.
6. Valid Base64 EndNote payloads with `Cite`, `RecNum`, `record`, `rec-number`, foreign key, reference type, and title.
7. No increase in malformed EndNote payloads or Word field-nesting errors already present in the source.
8. Byte-identical payloads for DOCX ZIP members not intentionally modified.
9. Reopening the written staging DOCX and reparsing its story parts.

### Library transfer files

10. UTF-8 decode of XML, ENW, and RIS.
11. Reparse every generated format.
12. Record count equality with the resolved bibliography.
13. Normalized title and year equality.
14. DOI and PMID equality when present.
15. Explicit document-reference-number equality when present.
16. First-author equality when present on both sides.
17. Canonical standalone EndNote XML record order, `accession-num` field spelling, and separation of standalone versus traveling-library foreign-key metadata.

### Package ZIP

18. ZIP CRC validation.
19. Duplicate and unsafe member-path rejection.
20. Rejection of fabricated native EndNote extensions and unmanifested members.
21. `PACKAGE_MANIFEST.json` and `SHA256SUMS.txt` presence.
22. Expected bibliography record count.
23. Member byte size and SHA-256 equality.
24. Exact agreement between the JSON manifest and `SHA256SUMS.txt`.
25. Rollback-capable commit of DOCX, report, library files, and package.

## Blocking report states

- `blocked_unresolved_citations`: at least one candidate has no unique bibliographic match.
- `blocked_unsafe_ooxml_boundary`: insertion would split an unsafe Word object such as a content control.
- `validation_failed`: the staging DOCX did not preserve text, style, fields, payloads, or package structure.
- `library_validation_failed`: at least one generated library format did not round-trip correctly.
- `bundle_validation_failed`: the package ZIP or manifest did not verify.

Do not treat a blocked report as a converted manuscript. In strict mode no final DOCX, library file, or bundle should exist.

## Bibliography field not inserted

This can be intentional. The converter does not create a field that begins in one table cell and ends in another. Review `summary.bibliography_field_reason`. Citation payloads and standalone library exports can still be complete.

## Manual EndNote and Word checks

1. Import `*_Library.xml` into a new EndNote library with `EndNote Generated XML`.
2. Verify the imported count and sample title, author, year, DOI, PMID, and Unicode data.
3. Open the DOCX in Word without a repair warning.
4. Use `Alt+F9` to verify `ADDIN EN.CITE` and `ADDIN EN.CITE.DATA`.
5. Verify `Edit & Manage Citation(s)` recognizes each citation.
6. Run `Update Citations and Bibliography`.
7. Change Output Style and confirm correct reformatting.
8. Use `Export Traveling Library` and compare recovered records with the XML import.
9. Compare page layout, tables, text boxes, headers, footers, notes, links, bookmarks, and tracked changes.
10. Verify the package manifest independently when possible.

Use `word-endnote-acceptance-ko.md` for the full checklist.
