#!/usr/bin/env python3
"""Scan target channel text messages and classify them. READ-ONLY:
no deletion, no moving. Writes tg_classify_report.json + per-class JSONL.
Secrets from env TELEGRAM_API_ID/HASH (+ optional TELEGRAM_SESSION).
"""

import argparse
import asyncio
import json
import os
import re
import sys
from collections import Counter, defaultdict

from telethon import TelegramClient
from telethon.sessions import StringSession

PAIR_RE = re.compile(r"^[^=\n:]{2,60}\s*[=:]\s*[^\n]{2,}$", re.M)
GRAMMAR_WORDS = ("قواعد", "نحو", "صرف", "إعراب", "grammar", "تصريف", "أزمنة")
AD_WORDS = ("اشترك", "للاشتراك", "خصم", "عرض خاص", "سجل الآن", "تواصل معنا")
URL_RE = re.compile(r"https?://")


def classify(text):
    t = text.strip()
    if not t:
        return "empty"
    pairs = len(PAIR_RE.findall(t))
    ar = sum(1 for c in t if "\u0600" <= c <= "\u06ff")
    en = sum(1 for c in t if c.isascii() and c.isalpha())
    if pairs >= 3:
        return "glossary_pairs"
    if any(w in t for w in GRAMMAR_WORDS):
        return "grammar"
    if any(w in t for w in AD_WORDS):
        return "ads_unneeded"
    if URL_RE.search(t) and len(t) < 300:
        return "links"
    if ar > 50 and en > 50:
        return "bilingual_text"
    if len(t) < 30:
        return "short"
    return "other_text"


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--limit", type=int, default=0)
    args = p.parse_args()
    missing = [
        n for n in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH") if not os.environ.get(n)
    ]
    if missing:
        sys.exit(f"Missing env: {', '.join(missing)}")
    session = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(
        StringSession(session) if session else "drmalek_drive",
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )
    counts = Counter()
    samples = defaultdict(list)
    async with client:
        target = await client.get_entity(args.target)
        async for msg in client.iter_messages(target, limit=args.limit or None):
            if msg.media and not (msg.message or "").strip():
                counts["media_only"] += 1
                continue
            cls = classify(msg.message or "")
            counts[cls] += 1
            if len(samples[cls]) < 5:
                samples[cls].append({"id": msg.id, "text": (msg.message or "")[:200]})
            with open(f"tg_classify_{cls}.jsonl", "a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {"id": msg.id, "text": msg.message or ""}, ensure_ascii=False
                    )
                    + "\n"
                )
    report = {"counts": dict(counts), "samples": dict(samples)}
    with open("tg_classify_report.json", "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps(dict(counts), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
