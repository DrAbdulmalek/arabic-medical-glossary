#!/usr/bin/env python3
"""Find copyright-restricted messages in target and delete them.
Dry-run by default; --execute deletes. Logs ids to copyright_removed.jsonl.
"""
import argparse, asyncio, json, os, sys
from telethon import TelegramClient
from telethon.sessions import StringSession

def restricted(msg):
    reasons = getattr(msg, "restriction_reason", None) or []
    return any("copyright" in (getattr(r, "reason", "") or "").lower()
               or "copyright" in (getattr(r, "text", "") or "").lower()
               for r in reasons)

async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    if not os.environ.get("TELEGRAM_API_ID"):
        sys.exit("Missing env TELEGRAM_API_ID/HASH")
    s = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(StringSession(s) if s else "drmalek_drive",
                            int(os.environ["TELEGRAM_API_ID"]),
                            os.environ["TELEGRAM_API_HASH"])
    found = []
    async with client:
        target = await client.get_entity(a.target)
        async for msg in client.iter_messages(target):
            if restricted(msg):
                found.append(msg.id)
        print(f"copyright_blocked={len(found)} execute={a.execute}")
        if a.execute and found:
            for i in range(0, len(found), 100):
                await client.delete_messages(target, found[i:i+100])
            with open("copyright_removed.jsonl", "a", encoding="utf-8") as fh:
                for mid in found:
                    fh.write(json.dumps({"msg_id": mid}) + "\n")
            print(f"deleted={len(found)}")

if __name__ == "__main__":
    asyncio.run(main())
