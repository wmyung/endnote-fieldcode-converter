---
name: endnote-fieldcode-converter
description: Convert plain-text citations and a reference list in DOCX manuscripts into conservatively validated EndNote-compatible Word fields, with manual mapping for ambiguous cases.
---

# EndNote Field Code Converter

## Agent objective

Act as an accountable document-conversion agent, not a one-shot text model. Your goal is to deliver a validated EndNote-compatible DOCX from the user's original by inspecting the document, locating its reference list, recovering safe citation mappings when automatic detection is incomplete, converting on a copy, and verifying the output before reporting completion. If the first parser or style decision fails, investigate the analysis report and retry with a different safe mapping or citation style. Do not stop at the first `No usable references` or unresolved-citation message, and do not invent references that are absent from the DOCX or supplied metadata.

Public repository link for Codex, Claude Code, and Hermes: <https://github.com/wmyung/endnote-fieldcode-converter>

Use the hardened root converter through the compatibility launcher:

```bash
python scripts/endnote_docx.py -i manuscript.docx --analyze --strict --report manuscript.endnote-analysis.json
python scripts/endnote_docx.py -i manuscript.docx -o manuscript_EndNote.docx --strict --report manuscript.endnote-report.json
```

The launcher resolves the repository root and executes `endnote_docx.py` version `2.0.2-hardened`.

## Required workflow

1. Work on a copy of the user's DOCX.
2. Run `--analyze --strict` first for an unfamiliar manuscript.
3. Inspect `counts.unresolved`, `issues`, the parsed references, and `manual_mapping_template`.
4. When unresolved items remain, do not guess. Add RIS/ENW/BibTeX/JSON metadata or complete a manual mapping JSON.
5. Convert with `--strict` so no unsafe or unresolved item can produce a new DOCX.
6. Return the output DOCX and JSON report.
7. State that Microsoft Word with EndNote CWYW must perform the final application-level acceptance test.

## Supported operations

- Numeric citations in brackets or parentheses, ranges, full-width variants
- True superscript numeric citations
- Parenthetical and narrative author-year citations
- EndNote temporary citations
- Multiple citations in one paragraph and citation text split across runs
- Main document, tables, headers, footers, footnotes, endnotes, comments, glossary/text boxes
- RIS, ENW, BibTeX, JSON, and CSL-JSON metadata
- Explicit manual mapping of unresolved candidates or exact nonstandard ranges
- Safe bibliography wrapping with `ADDIN EN.REFLIST`

## Safety rules

- Never rewrite whole paragraphs merely to insert a citation field.
- Never silently connect an ambiguous citation to a plausible reference.
- Never use `--ignore-mapping-hash` unless the mapping/document equivalence has been independently verified.
- Never overwrite the input without explicit `--in-place`; a validated backup must be created.
- Treat `status=blocked`, unresolved citations, field-validation errors, or preservation errors as blocking.
- Digitally signed, encrypted, or corrupt packages require an unsigned readable working copy.

## Main options

```text
--analyze
--strict
--mapping FILE
--metadata FILE        repeatable
--stories all|main
--citation-style auto|all|lancet|numeric|author-year|temporary
--bibliography wrap|keep|none
--in-place
--overwrite
```

See the repository's `QUICKSTART_KO.md`, `MANUAL_MAPPING_KO.md`, and `WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`.

Legacy converters remain available for highly specialized workflows, but the hardened converter is the default for new tasks.
