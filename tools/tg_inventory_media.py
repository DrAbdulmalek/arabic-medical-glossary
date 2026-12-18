#!/usr/bin/env python3
"""Phase 1 inventory: list all media files in target channel (read-only).
Writes media_inventory.jsonl: msg_id, name, ext, size, caption head.
"""

import argparse, asyncio, json, os, sys
from collections import Counter
from telethon import TelegramClient
from telethon.sessions import StringSession


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    a = p.parse_args()
    if not os.environ.get("TELEGRAM_API_ID"):
        sys.exit("Missing env TELEGRAM_API_ID/HASH")
    s = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(
        StringSession(s) if s else "drmalek_drive",
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )
    exts = Counter()
    total = 0
    size_sum = 0
    async with client:
        target = await client.get_entity(a.target)
        with open("media_inventory.jsonl", "w", encoding="utf-8") as fh:
            async for msg in client.iter_messages(target):
                doc = getattr(getattr(msg, "media", None), "document", None)
                if not doc:
                    if getattr(msg, "photo", None):
                        exts["photo"] += 1
                        total += 1
                    continue
                name = ""
                for at in doc.attributes:
                    name = getattr(at, "file_name", name) or name
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else "none"
                exts[ext] += 1
                total += 1
                size_sum += doc.size or 0
                fh.write(
                    json.dumps(
                        {
                            "msg_id": msg.id,
                            "name": name,
                            "ext": ext,
                            "size": doc.size,
                            "caption": (msg.message or "")[:200],
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
    print(f"total_media={total} size_gb={size_sum/1e9:.1f}")
    print(json.dumps(exts.most_common(30), ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
