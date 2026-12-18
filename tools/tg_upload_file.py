#!/usr/bin/env python3
"""Upload a local file to target channel. Env secrets as usual."""
import argparse, asyncio, os, sys
from telethon import TelegramClient
from telethon.sessions import StringSession

async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--caption", default="")
    a = p.parse_args()
    if not os.environ.get("TELEGRAM_API_ID"):
        sys.exit("Missing env TELEGRAM_API_ID/HASH")
    s = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(StringSession(s) if s else "drmalek_drive",
                            int(os.environ["TELEGRAM_API_ID"]),
                            os.environ["TELEGRAM_API_HASH"])
    async with client:
        msg = await client.send_file(a.target, a.file, caption=a.caption)
        print("uploaded msg_id", msg.id)

if __name__ == "__main__":
    asyncio.run(main())
