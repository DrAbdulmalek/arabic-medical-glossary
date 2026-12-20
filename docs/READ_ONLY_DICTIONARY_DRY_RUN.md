# Read-only dictionary import dry run

The script `scripts/dry_run_dictionary_import.py` is a **read-only inspection utility**, not an importer. It uses only Python's standard library and does not make network calls.

## Safety guarantees

- Never copies, transforms, inserts, or exports dictionary entries.
- Never writes to the source checkout or canonical database.
- Does not execute OCR, downloaders, collectors, or external programs.
- Refuses symlinked source paths and non-regular files.
- Verifies each inspected tabular file against the Git blob SHA recorded in the source-pinned manifest; mismatches are skipped.
- Ignores PDF and other unsupported formats.
- Enforces a 256 MiB per-file inspection cap and a 1 MiB CSV field cap.
- Emits headers, counts, duplicate-row counts, statuses, and provenance identifiers only; never emits dictionary values.
- Writes a report only if an explicit output path is supplied, using exclusive-create mode (existing reports are not overwritten).
- Default mode skips all held-rights CSV/TSV files.

## Usage

From a local checkout of this repository and a separate local checkout of `omni-medical-dictionaries`:

```bash
python scripts/dry_run_dictionary_import.py \
  --manifest data/import-manifests/omni-medical-dictionaries-2026-12-20.json \
  --source-root /path/to/omni-medical-dictionaries
```

This reports the manifest and licence holds without reading held tabular content.

To explicitly inspect CSV/TSV structure locally, while keeping all datasets on hold:

```bash
python scripts/dry_run_dictionary_import.py \
  --manifest data/import-manifests/omni-medical-dictionaries-2026-12-20.json \
  --source-root /path/to/omni-medical-dictionaries \
  --inspect-held \
  --output /path/to/private-dry-run-report.json
```

`--inspect-held` is **not** permission to import or redistribute. It only inspects local tabular structure and counts. The first row is provisionally treated as a header; this assumption must be checked against each dataset. Partial TSVs, PDFs, and unknown formats are not parsed.

## Duplicate and conflict semantics

- Duplicate rows are counted by exact normalized full-row equality within each file, with a 250,000-unique-row memory cap; reports mark an incomplete duplicate scan if that cap is reached.
- These are preliminary row duplicates, not clinical term equivalence.
- Canonical English-Arabic conflicts are deliberately `NOT_ASSESSED` until owner-approved per-file column mappings and an explicit read-only canonical snapshot are supplied.
- The empty `config/dictionary-import-mappings.json` is a review gate, not a guessed schema.
- No import mode exists in this utility. Any future importer must be a separate reviewed implementation with a separate approval gate.

## Synthetic tests

```bash
python -m pytest tests/test_dictionary_import_dry_run.py -q
```

