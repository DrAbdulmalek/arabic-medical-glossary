import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from scripts.dry_run_dictionary_import import InspectionError, scan_manifest


class TestDictionaryImportDryRun(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "data" / "sample").mkdir(parents=True)
        self.csv_path = self.root / "data" / "sample" / "sample.csv"
        self.csv_path.write_text(
            "english,arabic\nheart,قلب\nheart,قلب\nliver,كبد\n",
            encoding="utf-8",
        )
        file_bytes = self.csv_path.read_bytes()
        git_blob_sha = hashlib.sha1(
            f"blob {len(file_bytes)}\0".encode("ascii") + file_bytes
        ).hexdigest()
        self.manifest = {
            "schema_version": 1,
            "source_repository": "owner/source",
            "source_commit": "a" * 40,
            "canonical_repository": "owner/canonical",
            "datasets": [
                {
                    "id": "sample",
                    "license_review": {
                        "status": "HOLD_LICENSE_REVIEW",
                        "redistribution_approved": False,
                    },
                    "files": [
                        {
                            "path": "data/sample/sample.csv",
                            "size_bytes": self.csv_path.stat().st_size,
                            "git_blob_sha": git_blob_sha,
                        },
                        {
                            "path": "data/sample/book.pdf",
                            "size_bytes": 100,
                            "git_blob_sha": "c" * 40,
                        },
                    ],
                }
            ],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_default_mode_does_not_read_held_dataset(self):
        report = scan_manifest(self.manifest, self.root)
        dataset = report["datasets"][0]
        self.assertEqual(dataset["files"][0]["status"], "SKIPPED_HELD_RIGHTS_REVIEW")
        self.assertEqual(
            dataset["files"][1]["status"],
            "SKIPPED_UNSUPPORTED_OR_NON_TABULAR",
        )
        self.assertFalse(report["rights_approved_for_import"])
        self.assertFalse(report["import_performed"])
        self.assertEqual(report["summary"]["imported_records"], 0)

    def test_inspect_held_reports_counts_without_values(self):
        report = scan_manifest(self.manifest, self.root, inspect_held=True)
        dataset = report["datasets"][0]
        inspected = dataset["files"][0]
        self.assertEqual(inspected["status"], "STRUCTURE_INSPECTED")
        self.assertEqual(inspected["header"], ["english", "arabic"])
        self.assertEqual(inspected["data_rows_after_header"], 3)
        self.assertEqual(inspected["duplicate_rows"], 1)
        self.assertEqual(
            dataset["summary"]["canonical_pair_conflicts"],
            "NOT_ASSESSED_NO_OWNER_APPROVED_COLUMN_MAPPING",
        )
        self.assertNotIn("heart", json.dumps(report, ensure_ascii=False))
        self.assertEqual(dataset["summary"]["imported_records"], 0)

    def test_symlink_input_is_blocked(self):
        link = self.root / "data" / "sample" / "linked.csv"
        link.symlink_to(self.csv_path)
        self.manifest["datasets"][0]["files"] = [
            {"path": "data/sample/linked.csv", "size_bytes": 1}
        ]
        report = scan_manifest(self.manifest, self.root, inspect_held=True)
        self.assertEqual(
            report["datasets"][0]["files"][0]["status"],
            "SYMLINK_PATH_BLOCKED",
        )


    def test_source_blob_mismatch_is_not_inspected(self):
        self.manifest["datasets"][0]["files"][0]["git_blob_sha"] = "f" * 40
        report = scan_manifest(self.manifest, self.root, inspect_held=True)
        result = report["datasets"][0]["files"][0]
        self.assertEqual(result["status"], "SOURCE_BLOB_MISMATCH_OR_MISSING")
        self.assertNotIn("data_rows_after_header", result)

    def test_duplicate_scan_memory_cap_is_reported(self):
        self.csv_path.write_text(
            "english,arabic\\na,أ\\nb,ب\\nc,ج\\n",
            encoding="utf-8",
        )
        file_bytes = self.csv_path.read_bytes()
        self.manifest["datasets"][0]["files"][0]["size_bytes"] = len(file_bytes)
        self.manifest["datasets"][0]["files"][0]["git_blob_sha"] = hashlib.sha1(
            f"blob {len(file_bytes)}\\0".encode("ascii") + file_bytes
        ).hexdigest()
        with patch("scripts.dry_run_dictionary_import.MAX_UNIQUE_ROWS", 1):
            report = scan_manifest(self.manifest, self.root, inspect_held=True)
        result = report["datasets"][0]["files"][0]
        self.assertEqual(result["status"], "STRUCTURE_INSPECTED")
        self.assertFalse(result["duplicate_scan_complete"])
        self.assertEqual(
            report["datasets"][0]["summary"]["duplicate_scans_incomplete"],
            1,
        )

    def test_missing_source_identity_fails_closed(self):
        manifest = dict(self.manifest)
        manifest["source_commit"] = ""
        with self.assertRaises(InspectionError):
            scan_manifest(manifest, self.root)

    def test_unsupported_schema_fails_closed(self):
        manifest = dict(self.manifest)
        manifest["schema_version"] = 99
        with self.assertRaises(InspectionError):
            scan_manifest(manifest, self.root)


if __name__ == "__main__":
    unittest.main()
