# Consolidation of `omni-medical-dictionaries` into `arabic-medical-glossary`

**Canonical destination:** `DrAbdulmalek/arabic-medical-glossary`  
**Source snapshot reviewed:** `DrAbdulmalek/omni-medical-dictionaries` at `c648d7dd4fe8a89662fba3e8f1f29fd302967649`  
**Destination base reviewed:** `arabic-medical-glossary` at `62e8a90769f37a9ed165549dd286f161f40edc53`  
**Status:** Partial consolidation; code patterns integrated in this PR; dataset transfer remains gated.

## 1. Ownership decision

The owner has designated `arabic-medical-glossary` as the canonical repository for medical glossaries and terminology data.

`omni-medical-dictionaries` remains intact as a source repository during migration. This PR does not delete it, archive it, rename it, or rewrite its history. Its current README describes the project as **Omni Medical Suite** (scanner correction, Archive.org book downloading, OCR, and glossary extraction), so it is not safe to treat every file in that repository as dictionary content.

## 2. What is integrated in this PR

The source repository declares MIT for its code, and its `GlossaryParser` implements seven extraction patterns. The upstream LICENSE file contains placeholder copyright fields (`[year] [fullname]`); its exact text is preserved at `licenses/omni-medical-dictionaries-MIT.txt`, and the placeholders remain unresolved rather than being guessed. The canonical repository already had colon, numbered, table, and parenthetical parsing. This PR adds the useful missing patterns to the existing parser without replacing its public interface:

- English term followed by Arabic definition, comma-separated.
- Arabic term followed by English definition, comma-separated.
- Markdown-bold term followed by a definition.

Local adaptations:
- Preserve the canonical `TermEntry` interface and existing parser entry point.
- Determine language from each extracted term rather than the whole OCR page.
- Preserve different definitions for the same term instead of collapsing them by term alone.
- Add a `parser_pattern:*` provenance tag.
- Do not persist raw OCR text.
- Keep parsing advisory: extracted entries are candidates, not clinically validated terminology.

Synthetic tests were added for both language directions, bold entries, distinct definitions, and empty input. The tests have **not yet been run** against this branch; CI results must be checked before approval.

## 3. Dataset inventory — not yet imported

The source repository's `data/` tree contains:

- **82 files** across **30 dataset groups**.
- **1,287,992,904 bytes** in total (about 1.20 GiB).
- 28 PDFs, 19 TSVs, 8 CSVs, 1 JSON, 1 partial TSV, and 25 dataset README files.

A machine-readable inventory is committed at:

`data/import-manifests/omni-medical-dictionaries-2026-12-20.json`

It records source paths, sizes, Git blob SHAs, source commit, and per-file import restrictions. It is an inventory only: no data bytes were copied.

### Why the datasets are held

The repository-level `LICENSE` is MIT but contains placeholder copyright fields and does not grant rights to third-party books or dictionaries included in `data/`.

Examples found in the source documentation:
- The Hitti medical dictionary README explicitly states that the book is protected by Archive.org controlled lending. Its PDF and extracted contents are blocked from transfer pending a rights review.
- The English-Arabic-English collection explicitly contains Babylon copyrighted dictionaries and mixed original licences. The combined CSV must not be redistributed as a single MIT-licensed dataset.
- Other folders identify books and scans from Archive.org, Oxford, Al-Mawrid, Catafago, Steingass and other sources but do not provide enough dataset-specific redistribution terms in the reviewed README files.

Therefore **none of the 82 files is automatically approved for copying by this PR**. A public source repository is not proof of permission to redistribute its contents in another public repository.

## 4. Components intentionally not copied

The following source components are not part of the glossary service and remain in their owning project until separately reviewed:

- Scanner image correction and desktop/Gradio applications.
- Multi-engine OCR implementation (the portfolio already has a dedicated `ocr-core`).
- Archive.org downloader, Selenium automation, browser userscript, and protected-book extraction/decryption workflow.
- Host setup scripts, systemd services, and unrelated application dependencies.
- `project_context.txt` and runtime/log/progress artifacts.

The glossary repository should consume OCR through the established OCR contract rather than fork a second OCR engine. Book acquisition and protected-content workflows must not be silently folded into a terminology service.

## 5. Data import gates

Each dataset may be imported only after all of the following are recorded:

1. Exact upstream source and version.
2. Dataset-level licence or written redistribution permission (not merely the repository's software licence).
3. Required attribution and any share-alike/no-derivatives conditions.
4. Whether the content is public-domain, open-licensed, restricted, or permission-only.
5. File checksum and integrity validation.
6. Encoding, delimiter, column schema, language direction, and malformed-row report.
7. Duplicate/conflict report against existing canonical data.
8. Provenance retained per entry; no automatic replacement of existing medical translations.
9. Synthetic importer tests and a human-reviewed sample before publication.

A dataset with unclear terms stays in `HOLD_LICENSE_REVIEW`. A controlled-lending or otherwise restricted item stays blocked; OCR extraction does not remove copyright restrictions.

## 6. Next implementation steps

1. Run CI for the parser change and fix any failures.
2. Review dataset licences individually, starting with clearly documented public-domain or open-licensed candidates.
3. Build a deterministic, dry-run-only importer that emits counts, schema findings, duplicates, and conflicts without changing canonical data.
4. Add an approval gate and append-only staging area; do not overwrite existing terms or definitions.
5. Import only approved datasets, with attribution and source-level provenance.
6. After successful consolidation and owner review, decide whether to mark the source repository read-only or retain it as an independent legacy project. No such lifecycle change is made here.

## 7. Explicit non-actions

This PR does not:
- copy the 1.28 GB source data tree;
- transfer copyrighted PDFs or extracted text;
- merge or rewrite Git histories;
- delete or archive either repository;
- change the default branch directly;
- enable remote collection, scraping, OCR, or Archive.org downloading;
- assert clinical validity or translation correctness.
