#!/usr/bin/env python3
"""Phase-0 Telegram channel audit for GitHub Actions (metadata only).

Pilot: 8 dictionary channels + Zaky Ortho Files + Ortho Books and Journals,
latest 200 messages each. No file downloads, no writes to Telegram.
Secrets come from the repository secrets already used by the daily
collector: TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESSION.
Fails loudly if any is missing; never prints secret values.
Writes telegram_phase0_report.json and, in Actions, a step summary.
"""

import asyncio
import json
import os
import re
import sys
from collections import Counter

from telethon import TelegramClient
from telethon.sessions import StringSession

PILOT = {
    -1002499507495: "DictTango Dictionary Collection",
    -1001698982564: "Golden Dictionary",
    -1001625959930: "Golden Dictionary Collection",
    -1001224004490: "GoldenDict Channel",
    -1001200853411: "MDict - BlueDict Dictionary",
    -1001494267984: "Chat GoldenDict",
    -1001143566833: "All Dictionaries",
    -1001038656864: "GLOSSARISSIMO",
    -1002113434232: "Zaky Ortho Files",
    -1001095287022: "Ortho Books and Journals",
}
LIMIT = 200
CHANNEL_TIMEOUT = 180  # seconds per channel; partial report still written
AR = re.compile(r"[\u0600-\u06FF]")
EN = re.compile(r"[A-Za-z]")
PAIR = re.compile(r"^\s*[^:\n]{1,80}:\s*\S.{4,}$", re.M)


def classify(msg):
    if msg.video or msg.video_note:
        return "video"
    if msg.voice or msg.audio:
        return "audio"
    if msg.document:
        name = ""
        for attr in msg.document.attributes:
            name = getattr(attr, "file_name", "") or name
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else "?"
        return f"doc:{ext}"
    if msg.photo:
        return "photo"
    if msg.text:
        return "text"
    return "other"


async def audit(client, channel_id, title):
    kinds = Counter()
    sizes = Counter()
    filenames = []
    texts = bilingual = pairs = fetched = 0
    latest = None
    entity = await client.get_entity(channel_id)
    async for msg in client.iter_messages(entity, limit=LIMIT):
        fetched += 1
        if latest is None:
            latest = msg.date.isoformat()
        kind = classify(msg)
        kinds[kind] += 1
        if msg.document:
            sizes[kind] += msg.document.size or 0
            for attr in msg.document.attributes:
                fn = getattr(attr, "file_name", None)
                if fn:
                    filenames.append(fn)
        if msg.text:
            texts += 1
            if AR.search(msg.text) and EN.search(msg.text):
                bilingual += 1
            pairs += len(PAIR.findall(msg.text))
    return {
        "channel_id": channel_id,
        "title": title,
        "fetched": fetched,
        "latest_message": latest,
        "kinds": dict(kinds),
        "doc_bytes_by_kind": dict(sizes),
        "total_doc_bytes": sum(sizes.values()),
        "text_messages": texts,
        "bilingual_messages": bilingual,
        "term_pair_lines": pairs,
        "filenames_sample": filenames[:50],
    }


def write_outputs(report):
    with open("telegram_phase0_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        lines = [
            "## Telegram phase-0 audit (10 pilot channels x 200)",
            "",
            "| Channel | Fetched | Kinds | Doc MB | Bilingual | Term pairs |",
            "|---|---:|---|---:|---:|---:|",
        ]
        for row in report:
            if "error" in row:
                lines.append(f"| {row['title']} | ERR | {row['error'][:80]} | | | |")
            else:
                kinds = ", ".join(f"{k}:{v}" for k, v in sorted(row["kinds"].items()))
                lines.append(
                    f"| {row['title']} | {row['fetched']} | {kinds} | "
                    f"{row['total_doc_bytes'] / 1e6:.1f} | "
                    f"{row['bilingual_messages']} | {row['term_pair_lines']} |"
                )
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


async def main():
    missing = [
        n
        for n in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESSION")
        if not os.environ.get(n)
    ]
    if missing:
        print(f"Missing repository secrets: {', '.join(missing)}", file=sys.stderr)
        return 2
    api_id = int(os.environ["TELEGRAM_API_ID"])
    api_hash = os.environ["TELEGRAM_API_HASH"]
    session = os.environ["TELEGRAM_SESSION"]
    report = []
    client = TelegramClient(
        StringSession(session),
        api_id,
        api_hash,
        connection_retries=3,
        request_retries=2,
        timeout=30,
    )
    async with client:
        if not await client.is_user_authorized():
            print(
                "Telegram session is not authorized; refresh TELEGRAM_SESSION.",
                file=sys.stderr,
            )
            return 3
        for cid, title in PILOT.items():
            try:
                row = await asyncio.wait_for(
                    audit(client, cid, title), timeout=CHANNEL_TIMEOUT
                )
            except Exception as e:  # keep going, record failure, still report
                row = {
                    "channel_id": cid,
                    "title": title,
                    "error": f"{type(e).__name__}: {e}",
                }
            print(
                title,
                row.get("fetched", "ERR"),
                row.get("kinds", row.get("error")),
                flush=True,
            )
            report.append(row)
            write_outputs(report)  # checkpoint after every channel
    ok = sum(1 for r in report if "error" not in r)
    print(f"Done: {ok}/{len(report)} channels audited.")
    return 0 if ok else 4


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
