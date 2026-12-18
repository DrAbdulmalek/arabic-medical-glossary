import asyncio, os
from telethon import TelegramClient
from telethon.sessions import StringSession


async def main():
    api_id = int(input("API_ID: "))
    api_hash = input("API_HASH: ")
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.start()
    with open("tg.env", "w") as f:
        f.write(f"export TELEGRAM_API_ID={api_id}\n")
        f.write(f"export TELEGRAM_API_HASH={api_hash}\n")
        f.write(f"export TELEGRAM_SESSION={client.session.save()}\n")
    os.chmod("tg.env", 0o600)
    print("تم حفظ الجلسة في tg.env")
    await client.disconnect()


asyncio.run(main())
