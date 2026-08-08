# Release notes

## v2.1.0 - EndNote library transfer and verified bundle release

### Library artifacts

- Generates EndNote Generated XML from the same resolved records embedded in Word citation fields.
- Generates UTF-8 EndNote Import tagged text with an `.enw` extension.
- Generates UTF-8 RIS as a cross-application fallback.
- Accepts generated or externally exported EndNote XML as metadata input for later conversions.
- Emits standalone EndNote XML records in canonical field order with `database` and `source-app` metadata.
- Separates standalone XML foreign-key metadata from Word traveling-library metadata by retaining `timestamp` only in the embedded CWYW payload.
- Uses the correct EndNote XML field name `accession-num` while continuing to parse the older `accession-number` spelling.
- Uses RIS `CPAPER` and `ELEC` types for conference papers and web resources and round-trips both types.
- Preserves Korean and other Unicode bibliographic text across XML, ENW, and RIS round trips.

### Single-download package

- Creates `<output_stem>_Package.zip` by default.
- Bundles the converted DOCX, JSON report, XML, ENW, RIS, Korean import guide, `PACKAGE_MANIFEST.json`, and `SHA256SUMS.txt`.
- Uses deterministic ZIP member metadata.
- Reopens the ZIP, checks CRCs, rejects unsafe or unmanifested members, and validates every member's byte size and SHA-256 against both manifest files before commit.

### Validation and failure safety

- Reparses all generated library formats and compares record count, title, year, DOI, PMID, explicit document reference number, and first author with the resolved bibliography.
- Prevents native EndNote `rec-number`, ENW Accession Number, or generic RIS `ID` values from being misread as printed bibliography numbers.
- Adds rollback-capable commit across DOCX, report, library files, and package ZIP.
- Leaves no final DOCX, library file, or package when strict resolution or staging validation fails.
- Rejects `.enl`, `.enlx`, and `.enlp` output targets instead of fabricating a proprietary native EndNote library.
- Adds explicit output collision and overwrite checks for every library file and the package ZIP.

### CLI and reports

- Adds repeatable `--library-format {all,xml,enw,ris}`.
- Adds `--library-base`, `--no-library-export`, `--bundle`, and `--no-bundle`.
- CLI JSON output now reports `library_files` and `bundle` paths.
- Report schema version is now 2 and contains `library_exports` and `bundle` validation sections.
- Adds `ENDNOTE_LIBRARY_OUTPUTS_KO.md` and embeds `ENDNOTE_IMPORT_GUIDE_KO.txt` in every package.

### Tests

- Expands the automated regression suite to 44 scenarios, including post-reference table boundaries and adjacent superscript runs.
- Adds library creation, Unicode round trip, generated XML reuse, canonical XML order and field-name checks, embedded/standalone foreign-key checks, PMID and document-number safety, RIS conference/web types, strict artifact cleanup, selective output disablement, native extension rejection, overwrite policy, and package-manifest tamper tests.

## v2.0.0 - preservation-first hardened release

### Core conversion

- Replaced paragraph-wide text reconstruction with range-level OOXML partitioning.
- Generates nested `ADDIN EN.CITE` / `ADDIN EN.CITE.DATA` fields with duplicated Base64 `w:fldData`, matching the observable structure of EndNote-formatted Word citations.
- Embeds one or more complete traveling-library records in each citation payload.
- Preserves the original visible citation and reference-list text.
- Adds `ADDIN EN.REFLIST` only when the reference paragraphs share one safe Word container.

### Citation and metadata coverage

- Numeric, bracketed, parenthesized, full-width, ranged, true-superscript, author-year, narrative, and EndNote temporary citations.
- Main document, tables, headers, footers, footnotes, endnotes, comments, glossary parts, and text boxes.
- RIS, ENW, BibTeX, JSON, and CSL-JSON metadata enrichment.
- Explicit JSON reference/citation mapping for ambiguous or nonstandard manuscripts.

### Preservation and failure safety

- Strict-by-default unresolved-citation blocking.
- Paragraph-level rollback for unsafe OOXML boundaries.
- Atomic staging and final replacement.
- In-place backup policy.
- Visible-text and character-style equality checks.
- Exact EndNote field-count checks and Base64/XML payload validation.
- No-regression comparison for pre-existing field errors and unrelated `w:fldData`.
- Byte equality for every unmodified DOCX ZIP payload.
- Cross-paragraph existing fields are protected from reconversion.
- Digitally signed packages are refused rather than silently invalidated.

### Distribution

- Added `pyproject.toml` and the `endnote-docx` console command.
- Preserved the original command path as a compatibility wrapper.
- Retained the original converter as `endnote_converter_legacy.py` only for audit/history.
- Added Korean quickstart, manual mapping guide, JSON Schema, Word/EndNote acceptance checklist, architecture notes, and build verification report.
- Added 30 automated regression scenarios.

## v0.1.0

Initial handover release.
