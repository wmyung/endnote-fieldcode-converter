# Usage guide

## Install

```bash
python -m pip install -r requirements.txt
```

## Analyze without creating final artifacts

```bash
python scripts/endnote_converter.py manuscript.docx --analyze-only
```

Only the JSON report is written. Review unresolved citations, structured references, planned library paths, and the package path.

## Strict conversion with all default outputs

```bash
python scripts/endnote_converter.py manuscript.docx   -o manuscript_EndNote.docx
```

Expected outputs:

```text
manuscript_EndNote.docx
manuscript_EndNote.docx.report.json
manuscript_EndNote_Library.xml
manuscript_EndNote_Library.enw
manuscript_EndNote_Library.ris
manuscript_EndNote_Package.zip
```

The package ZIP is the preferred single-download artifact.

## Add bibliographic metadata

```bash
python scripts/endnote_converter.py manuscript.docx   --metadata existing_library.xml   --metadata references.ris   --metadata legacy.enw   --metadata additions.bib   --metadata corrections.json
```

## Apply deterministic manual mapping

```bash
python scripts/endnote_converter.py manuscript.docx   --mapping mapping.json
```

## Select library formats

```bash
python scripts/endnote_converter.py manuscript.docx --library-format xml
python scripts/endnote_converter.py manuscript.docx --library-format enw
python scripts/endnote_converter.py manuscript.docx --library-format ris
```

Repeat `--library-format` to request more than one format. No option means all three.

## Set output paths

```bash
python scripts/endnote_converter.py manuscript.docx   --library-base output/project_library   --bundle output/project_endnote_package.zip
```

`--library-base` is a base path without an extension. `.enl`, `.enlx`, and `.enlp` are rejected.

## Disable library or package output

```bash
python scripts/endnote_converter.py manuscript.docx --no-library-export
python scripts/endnote_converter.py manuscript.docx --no-bundle
```

## Convert selected citation families

```bash
python scripts/endnote_converter.py manuscript.docx --citation-mode numeric
python scripts/endnote_converter.py manuscript.docx --citation-mode superscript
python scripts/endnote_converter.py manuscript.docx --citation-mode author-year
python scripts/endnote_converter.py manuscript.docx --citation-mode temporary
```

`numeric` also permits true superscript numeric citations. `auto` is the default.

## Nonstandard reference heading

```bash
python scripts/endnote_converter.py manuscript.docx   --references-heading "인용 문헌 목록"
```

## Lenient mode

```bash
python scripts/endnote_converter.py manuscript.docx --lenient
```

Lenient mode converts only candidates that can be inserted safely. Every skipped candidate remains in the report. Use strict mode for final verification.

## In-place conversion

```bash
python scripts/endnote_converter.py manuscript.docx   -o manuscript.docx   --in-place
```

This creates `manuscript.docx.pre-endnote.bak`. Use `--no-backup` only when an independent backup exists.

## Import the generated library into EndNote

1. Create a new EndNote library.
2. Import `*_Library.xml` with `EndNote Generated XML`.
3. Use `*.enw` with `EndNote Import` only as a fallback.
4. Use `*.ris` with `Reference Manager (RIS)` as a general fallback.
5. Compare the imported record count with `summary.references`.

Important report fields:

- `status`
- `summary.references`
- `summary.converted_citations`
- `summary.unresolved_citations`
- `summary.library_files_created`
- `summary.bibliography_field_inserted`
- `summary.bibliography_field_reason`
- `validation.ok`
- `library_exports.validation.ok`
- `bundle.validation.ok`
- `manual_mapping_template`
