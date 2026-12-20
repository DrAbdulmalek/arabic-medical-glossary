#!/usr/bin/env python3
"""Read-only, metadata-only dry-run inspection for external dictionary datasets.

This tool NEVER imports, copies, transforms, or persists dictionary records.
Use --inspect-held only to inspect local CSV/TSV structure for datasets whose
redistribution rights are still on hold. That flag is not an import approval.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import stat
import sys
from pathlib import Path
from typing import Any


MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_FIELD_SIZE = 1024 * 1024
MAX_UNIQUE_ROWS = 250_000
SUPPORTED_EXTENSIONS = {".csv": ",", ".tsv": "\t"}


class InspectionError(Exception):
    """Raised when source metadata or paths cannot be inspected safely."""


def _safe_regular_file(root: Path, relative_path: str) -> Path:
    rel = Path(relative_path)
    if (
        rel.is_absolute()
        or not rel.parts
        or any(part in {"", ".", ".."} for part in rel.parts)
    ):
        raise InspectionError("UNSAFE_MANIFEST_PATH")

    current = root
    for part in rel.parts:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            raise InspectionError("SOURCE_FILE_NOT_FOUND") from None
        if stat.S_ISLNK(info.st_mode):
            raise InspectionError("SYMLINK_PATH_BLOCKED")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise InspectionError("NOT_A_REGULAR_FILE")
    if current.stat().st_size > MAX_FILE_BYTES:
        raise InspectionError("FILE_EXCEEDS_SIZE_LIMIT")
    return current


def _git_blob_sha(path: Path) -> str:
    size = path.stat().st_size
    digest = hashlib.sha1()
    digest.update(f"blob {size}\\0".encode("ascii"))
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inspect_delimited_file(path: Path, delimiter: str) -> dict[str, Any]:
    csv.field_size_limit(MAX_FIELD_SIZE)
    seen: set[str] = set()
    duplicate_rows = 0
    data_rows = 0
    empty_rows = 0
    duplicate_scan_complete = True
    header: list[str] = []

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter, strict=True)
            try:
                header = next(reader)
            except StopIteration:
                return {
                    "status": "EMPTY_FILE",
                    "header": [],
                    "header_assumption": "FIRST_ROW_IS_HEADER",
                    "data_rows_after_header": 0,
                    "duplicate_rows": 0,
                    "empty_rows": 0,
                    "duplicate_scan_complete": True,
                }

            for row in reader:
                if not row or all(not value.strip() for value in row):
                    empty_rows += 1
                    continue
                data_rows += 1
                normalized = "\x1f".join(value.strip() for value in row)
                digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                if digest in seen:
                    duplicate_rows += 1
                elif len(seen) < MAX_UNIQUE_ROWS:
                    seen.add(digest)
                else:
                    duplicate_scan_complete = False
    except (UnicodeDecodeError, csv.Error, OSError):
        return {
            "status": "PARSE_OR_ENCODING_REVIEW_REQUIRED",
            "header": [],
            "header_assumption": "FIRST_ROW_IS_HEADER",
            "data_rows_after_header": None,
            "duplicate_rows": None,
            "empty_rows": None,
            "duplicate_scan_complete": False,
        }

    return {
        "status": "STRUCTURE_INSPECTED",
        "header": [str(value)[:100] for value in header],
        "header_assumption": "FIRST_ROW_IS_HEADER",
        "data_rows_after_header": data_rows,
        "duplicate_rows": duplicate_rows,
        "empty_rows": empty_rows,
        "duplicate_scan_complete": duplicate_scan_complete,
    }


def scan_manifest(
    manifest: dict[str, Any], source_root: str | Path, inspect_held: bool = False
) -> dict[str, Any]:
    if manifest.get("schema_version") != 1:
        raise InspectionError("UNSUPPORTED_MANIFEST_SCHEMA")
    if not manifest.get("source_repository") or not manifest.get("source_commit"):
        raise InspectionError("MISSING_SOURCE_IDENTITY")

    root = Path(source_root)
    if root.is_symlink() or not root.is_dir():
        raise InspectionError("INVALID_SOURCE_ROOT")
    root = root.resolve()

    results = []
    for dataset in manifest.get("datasets", []):
        rights = dataset.get("license_review", {})
        rights_status = rights.get("status", "HOLD_LICENSE_REVIEW")
        rights_approved = rights.get("redistribution_approved") is True
        dataset_result = {
            "dataset_id": dataset.get("id", "UNKNOWN"),
            "rights_status": rights_status,
            "redistribution_approved": rights_approved,
            "inspection_mode": "STRUCTURE_ONLY" if inspect_held else "METADATA_ONLY",
            "files": [],
            "summary": {
                "structured_files_inspected": 0,
                "records_after_assumed_header": 0,
                "duplicate_rows": 0,
                "files_skipped": 0,
                "duplicate_scans_incomplete": 0,
            },
        }

        for item in dataset.get("files", []):
            relative = item.get("path", "")
            extension = Path(relative).suffix.lower()
            file_result = {
                "path": relative,
                "expected_size_bytes": item.get("size_bytes"),
                "expected_git_blob_sha": item.get("git_blob_sha"),
            }

            if extension not in SUPPORTED_EXTENSIONS:
                file_result["status"] = "SKIPPED_UNSUPPORTED_OR_NON_TABULAR"
                dataset_result["summary"]["files_skipped"] += 1
                dataset_result["files"].append(file_result)
                continue

            if not inspect_held:
                file_result["status"] = "SKIPPED_HELD_RIGHTS_REVIEW"
                dataset_result["summary"]["files_skipped"] += 1
                dataset_result["files"].append(file_result)
                continue

            try:
                path = _safe_regular_file(root, relative)
                file_result["observed_size_bytes"] = path.stat().st_size
                file_result["size_matches_manifest"] = (
                    item.get("size_bytes") is None
                    or path.stat().st_size == item.get("size_bytes")
                )
                file_result["observed_git_blob_sha"] = _git_blob_sha(path)
                expected_sha = item.get("git_blob_sha")
                file_result["git_blob_sha_matches"] = (
                    expected_sha is not None
                    and file_result["observed_git_blob_sha"] == expected_sha
                )
                if not file_result["git_blob_sha_matches"]:
                    file_result["status"] = "SOURCE_BLOB_MISMATCH_OR_MISSING"
                    dataset_result["summary"]["files_skipped"] += 1
                    dataset_result["files"].append(file_result)
                    continue
                file_result.update(
                    _inspect_delimited_file(path, SUPPORTED_EXTENSIONS[extension])
                )
                if file_result["status"] == "STRUCTURE_INSPECTED":
                    dataset_result["summary"]["structured_files_inspected"] += 1
                    dataset_result["summary"]["records_after_assumed_header"] += (
                        file_result["data_rows_after_header"]
                    )
                    dataset_result["summary"]["duplicate_rows"] += (
                        file_result["duplicate_rows"]
                    )
                    if not file_result["duplicate_scan_complete"]:
                        dataset_result["summary"]["duplicate_scans_incomplete"] += 1
            except InspectionError as exc:
                file_result["status"] = str(exc)
            dataset_result["files"].append(file_result)

        dataset_result["summary"]["canonical_pair_conflicts"] = (
            "NOT_ASSESSED_NO_OWNER_APPROVED_COLUMN_MAPPING"
        )
        dataset_result["summary"]["imported_records"] = 0
        results.append(dataset_result)

    return {
        "schema_version": 1,
        "mode": "READ_ONLY_DRY_RUN",
        "source_repository": manifest["source_repository"],
        "source_commit": manifest["source_commit"],
        "canonical_repository": manifest.get("canonical_repository"),
        "rights_approved_for_import": False,
        "import_performed": False,
        "source_files_modified": False,
        "destination_data_modified": False,
        "inspect_held_flag_used": inspect_held,
        "warning": (
            "Structural inspection is not licence approval. No dictionary values "
            "are emitted. First-row-as-header is an explicit provisional assumption. "
            "No canonical conflicts can be assessed until owner-approved field "
            "mappings and a canonical read-only snapshot are supplied."
        ),
        "datasets": results,
        "summary": {
            "datasets_seen": len(results),
            "datasets_with_redistribution_approval": sum(
                1 for d in results if d["redistribution_approved"]
            ),
            "imported_records": 0,
            "canonical_pair_conflicts": "NOT_ASSESSED",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="Consolidation JSON manifest")
    parser.add_argument(
        "--source-root",
        required=True,
        help="Local checkout of source repo",
    )
    parser.add_argument(
        "--inspect-held",
        action="store_true",
        help=(
            "Inspect local CSV/TSV structure even while rights are held; "
            "never imports"
        ),
    )
    parser.add_argument(
        "--output",
        help="Optional JSON report path; must not already exist. Default: stdout",
    )
    args = parser.parse_args(argv)

    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        report = scan_manifest(manifest, args.source_root, args.inspect_held)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            output = Path(args.output)
            with output.open("x", encoding="utf-8") as handle:
                handle.write(rendered)
        else:
            sys.stdout.write(rendered)
    except (OSError, json.JSONDecodeError, InspectionError) as exc:
        print(f"dry-run inspection failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
