#!/usr/bin/env python3
"""Read public Archive.org item metadata; never download item files or decide rights."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9._-]{1,180}$")
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_FIELDS = (
    "identifier",
    "title",
    "creator",
    "date",
    "year",
    "publisher",
    "rights",
    "licenseurl",
    "collection",
    "mediatype",
)


def _small_value(value: Any) -> str | list[str] | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float)):
        return str(value)[:500]
    if isinstance(value, list):
        return [str(item)[:200] for item in value[:10]]
    return None


def fetch_item_metadata(identifier: str, timeout: float = 15.0) -> dict[str, Any]:
    if not IDENTIFIER_RE.fullmatch(identifier):
        return {
            "identifier": identifier,
            "status": "INVALID_IDENTIFIER",
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }

    url = f"https://archive.org/metadata/{identifier}"
    request = Request(
        url,
        headers={"User-Agent": "OmniMedicalDictionaryMetadataAudit/1.0"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            return {
                "identifier": identifier,
                "status": "RESPONSE_TOO_LARGE",
                "metadata": {},
                "rights_assessment": "NOT_ASSESSED",
            }
        payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        status = "ITEM_NOT_FOUND" if exc.code == 404 else f"HTTP_{exc.code}"
        return {
            "identifier": identifier,
            "status": status,
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }
    except (URLError, TimeoutError, OSError):
        return {
            "identifier": identifier,
            "status": "NETWORK_ERROR",
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {
            "identifier": identifier,
            "status": "INVALID_METADATA_RESPONSE",
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }

    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        return {
            "identifier": identifier,
            "status": "METADATA_OBJECT_MISSING",
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }

    if metadata.get("identifier") != identifier:
        return {
            "identifier": identifier,
            "status": "ITEM_IDENTIFIER_MISMATCH",
            "metadata": {},
            "rights_assessment": "NOT_ASSESSED",
        }

    selected = {
        key: value
        for key in ALLOWED_FIELDS
        if (value := _small_value(metadata.get(key))) is not None
    }
    rights_present = bool(selected.get("rights"))
    license_url_present = bool(selected.get("licenseurl"))
    return {
        "identifier": identifier,
        "status": "METADATA_RETRIEVED",
        "metadata": selected,
        "rights_field_present": rights_present,
        "license_url_present": license_url_present,
        "rights_assessment": "NOT_ASSESSED",
        "warning": (
            "Archive.org item metadata may be uploader-supplied. A rights or "
            "license URL field is a review lead, not proof of permission."
        ),
    }


def audit_manifest(
    manifest: dict[str, Any], delay_seconds: float = 0.25
) -> dict[str, Any]:
    if manifest.get("schema_version") != 1:
        raise ValueError("UNSUPPORTED_MANIFEST_SCHEMA")
    results = []
    for dataset in manifest.get("datasets", []):
        archive = dataset.get("archive_org") or {}
        identifier = archive.get("identifier")
        if not identifier:
            result = {
                "identifier": None,
                "status": "SOURCE_IDENTIFIER_NOT_DOCUMENTED",
                "metadata": {},
                "rights_assessment": "NOT_ASSESSED",
            }
        else:
            result = fetch_item_metadata(identifier)
            if delay_seconds:
                time.sleep(delay_seconds)
        results.append(
            {
                "dataset_id": dataset.get("id", "UNKNOWN"),
                **result,
            }
        )
    return {
        "schema_version": 1,
        "mode": "PUBLIC_METADATA_ONLY",
        "source_repository": manifest.get("source_repository"),
        "source_commit": manifest.get("source_commit"),
        "canonical_repository": manifest.get("canonical_repository"),
        "item_files_downloaded": False,
        "ocr_or_fulltext_downloaded": False,
        "redistribution_approved": False,
        "rights_assessment": "NOT_ASSESSED",
        "datasets": results,
        "summary": {
            "datasets_seen": len(results),
            "metadata_retrieved": sum(
                1 for item in results if item["status"] == "METADATA_RETRIEVED"
            ),
            "identifiers_missing": sum(
                1 for item in results
                if item["status"] == "SOURCE_IDENTIFIER_NOT_DOCUMENTED"
            ),
            "rights_fields_present": sum(
                1 for item in results if item.get("rights_field_present")
            ),
            "license_urls_present": sum(
                1 for item in results if item.get("license_url_present")
            ),
            "approved_for_import": 0,
        },
        "limitations": [
            "Uploader-supplied metadata is not independently verified.",
            "No copyright or public-domain determination is made.",
            "No item files, scans, OCR text, or dictionary records are downloaded.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        report = audit_manifest(manifest)
        output = Path(args.output)
        with output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"metadata audit failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
