#!/usr/bin/env python3
"""Move short/ads messages from target to archive channel, verify, delete.
Dry-run by default; --execute to act. Archive via --archive-invite link
(passed locally, never stored) or --archive-id.
"""
import argparse, asyncio, json, os, sys
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest

async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--archive-invite", default="")
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    if not os.environ.get("TELEGRAM_API_ID"):
        sys.exit("Missing env TELEGRAM_API_ID/HASH")
    ids = []
    for cls in ("short", "ads_unneeded"):
        try:
            for line in open(f"tg_classify_{cls}.jsonl", encoding="utf-8"):
                ids.append(json.loads(line)["id"])
        except FileNotFoundError:
            pass
    print(f"candidates={len(ids)} execute={a.execute}")
    if not a.execute:
        return
    s = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(StringSession(s) if s else "drmalek_drive",
                            int(os.environ["TELEGRAM_API_ID"]),
                            os.environ["TELEGRAM_API_HASH"])
    async with client:
        hash_ = a.archive_invite.rstrip("/").split("+")[-1].split("/")[-1]
        inv = await client(CheckChatInviteRequest(hash_))
        archive = getattr(inv, "chat", None)
        if archive is None:
            upd = await client(ImportChatInviteRequest(hash_))
            archive = upd.chats[0]
        moved = 0
        for mid in ids:
            msg = await client.get_messages(a.target, ids=mid)
            if not msg:
                continue
            sent = await client.send_message(archive, msg.message or "")
            if sent and (sent.message or "") == (msg.message or ""):
                await client.delete_messages(a.target, [mid])
                moved += 1
        print(f"moved_and_deleted={moved}")

if __name__ == "__main__":
    asyncio.run(main())
