import json
import unittest
from unittest.mock import patch

from scripts.archive_metadata_audit import (
    audit_manifest,
    fetch_item_metadata,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self.payload[:limit]


class TestArchiveMetadataAudit(unittest.TestCase):
    def test_metadata_fields_are_allowlisted_and_rights_not_approved(self):
        payload = {
            "metadata": {
                "identifier": "sample-dict",
                "title": "Sample Dictionary",
                "creator": "Example Author",
                "rights": "Public domain",
                "licenseurl": "https://example.invalid/licence",
                "description": "Long text must not be emitted",
                "files": ["private-or-binary-file.pdf"],
            }
        }
        with patch(
            "scripts.archive_metadata_audit.urlopen",
            return_value=FakeResponse(json.dumps(payload).encode()),
        ):
            result = fetch_item_metadata("sample-dict")

        self.assertEqual(result["status"], "METADATA_RETRIEVED")
        self.assertEqual(result["metadata"]["rights"], "Public domain")
        self.assertNotIn("description", result["metadata"])
        self.assertNotIn("files", result["metadata"])
        self.assertEqual(result["rights_assessment"], "NOT_ASSESSED")

    def test_mismatched_returned_identifier_is_not_accepted(self):
        payload = {
            "metadata": {
                "identifier": "different-item",
                "rights": "Public domain",
            }
        }
        with patch(
            "scripts.archive_metadata_audit.urlopen",
            return_value=FakeResponse(json.dumps(payload).encode()),
        ):
            result = fetch_item_metadata("expected-item")
        self.assertEqual(result["status"], "ITEM_IDENTIFIER_MISMATCH")
        self.assertEqual(result["rights_assessment"], "NOT_ASSESSED")
        self.assertEqual(result["metadata"], {})

    def test_invalid_identifier_never_calls_network(self):
        with patch("scripts.archive_metadata_audit.urlopen") as mocked:
            result = fetch_item_metadata("../unsafe")
        mocked.assert_not_called()
        self.assertEqual(result["status"], "INVALID_IDENTIFIER")

    def test_missing_identifier_is_counted_and_never_approved(self):
        manifest = {
            "schema_version": 1,
            "source_repository": "owner/source",
            "source_commit": "a" * 40,
            "canonical_repository": "owner/canonical",
            "datasets": [
                {"id": "missing", "archive_org": {"identifier": None}}
            ],
        }
        report = audit_manifest(manifest, delay_seconds=0)
        self.assertEqual(report["summary"]["identifiers_missing"], 1)
        self.assertEqual(report["summary"]["approved_for_import"], 0)
        self.assertFalse(report["item_files_downloaded"])
        self.assertFalse(report["ocr_or_fulltext_downloaded"])

    def test_metadata_request_uses_public_metadata_endpoint(self):
        payload = {"metadata": {"identifier": "sample"}}
        with patch(
            "scripts.archive_metadata_audit.urlopen",
            return_value=FakeResponse(json.dumps(payload).encode()),
        ) as mocked:
            result = fetch_item_metadata("sample")
        self.assertEqual(result["status"], "METADATA_RETRIEVED")
        request = mocked.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://archive.org/metadata/sample",
        )


if __name__ == "__main__":
    unittest.main()
