#!/usr/bin/env python3
"""Phase-0 Telegram channel audit, batch 3 (metadata only).

57 general-medicine channels (shortlist section D), latest 200 messages each. No file downloads, no writes to Telegram.
Secrets come from the repository secrets already used by the daily
collector: TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESSION.
Fails loudly if any is missing; never prints secret values.
Writes telegram_phase0_report_batch3.json and, in Actions, a step summary.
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
    -1001008841493: "Anesthesia Books",
    -1001460094343: "Antibiotics 💊",
    -1001120549898: "Clinical Case",
    -1001236867206: "Deutsch für Ärzte",
    -1001558111597: "Dopamine Clinical",
    -1001241255001: "Easy Pharmacology",
    -1001149796582: "EDLMedicos",
    -1001005472320: "Free medical ebooks",
    -1001102833773: "Free medicalbooks",
    -1001487316362: "MCQs TOP",
    -1001851613962: "Medical accounts",
    -1002246587864: "Medical Books",
    -1001282161132: "Medical Books",
    -1001759539124: "Medical Books 2026",
    -1001319024918: "Medical Books Store",
    -1001013866696: "Medical Books Store",
    -1001105742316: "Medical Magazine | مجلة الطب",
    -1001099526929: "Medical Mnemonics",
    -1001683723632: "Medustudy shop",
    -1002315584606: "MRCS FREE OSCE",
    -1001056244420: "Naser's Medical Education",
    -1002697885550: "Pro Medics Research Hub",
    -1001731344675: "Qbanko Subscription",
    -1001674044027: "Rheumatology Books",
    -1001454427879: "Surgery Videos and Books",
    -1001335792547: "Syrian Physiotherapy Books",
    -1001003213483: "أسعار|الأدوية السورية Up To Date",
    -1002431343004: "أطباء من أجل سوريا",
    -1001063124549: "الأدوية السورية Up To Date",
    -1001355111281: "الجراحة 💊| Surgery 🔪 - Crypto currency",
    -1001220520026: "الطب البشري 54 || جامعة حلب",
    -1001295144982: "الفارما",
    -1002832297736: "المكتبة الطبية الحديثة",
    -1001119808569: "المكتبة الطبية الحديثة",
    -1001059271251: "المكتبة الطبية الحديثة",
    -1001124567663: "المكتبة الكبرى للمراجع الطبية",
    -1001118551128: "الموسوعة الطبية",
    -1001452321226: "حكيمك دليلك ~ طريق الاختصاص",
    -1001076177546: "دراسات وابحاث علمية وطبية 😍",
    -1001258132796: "زاد الطب",
    -1001094873662: "سماعة حكيم الإعلامية",
    -1001295813474: "طالب صيدلاني - Pharmacist",
    -1001089834244: "عدسة طالب طب",
    -1001050722621: "قناة المجموعة الطبية لجميع المراحل ؛ وزارة الصحة",
    -1001028309211: "قناة مجموعة داويني",
    -1001179204829: "كلية الصيدلة جامعة دمشق",
    -1002320812018: "كلية طب الأسنان _ جامعة دمشق",
    -1001136055929: "مجموعة المكتبة الطبية الحديثة",
    -1001419412384: "مكتبة الكتب الطبية العربية",
    -1001088761424: "مكتبة علوم الحياة والطب",
    -1001251150049: "مليون كتاب طبي PDF",
    -1001987491469: "نبضات من جراحة القلب",
    -1001421790178: "نقاشات مواد طبية 📚",
    -1001445205394: "وزارة الصحة السورية",
    -1001389450015: "👑 مملكة الطب | Kingdom of Medicine 💊",
    -1001349129014: "📚Medicine Books📚",
    -1001313191681: "🔴 منصة الصحة السورية - MedDose",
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
    with open("telegram_phase0_report_batch3.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        lines = [
            "## Telegram phase-0 audit batch 3 (57 medicine channels x 200)",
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
