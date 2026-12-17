#!/usr/bin/env python3
"""Fetch files from links inside target-channel messages, upload them back
as files, then delete the link message ONLY if every link succeeded.

Dry-run by default; pass --execute to act. Every action is logged to
tg_fetch_links.jsonl. Secrets from env: TELEGRAM_API_ID/HASH/SESSION
(or tg.env values already exported). Never prints secret values.
"""

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession

URL_RE = re.compile(r"https?://[^\s<>\")\]]+")
SKIP_HOSTS = (
    "t.me",
    "telegram.me",
    "youtube.com",
    "youtu.be",
    "twitter.com",
    "facebook.com",
    "instagram.com",
    "whatsapp.com",
    "zoom.us",
    "play.google.com",
    "apps.apple.com",
    "itunes.apple.com",
)
FILE_EXTS = (
    ".pdf",
    ".epub",
    ".docx",
    ".doc",
    ".zip",
    ".rar",
    ".7z",
    ".xlsx",
    ".xls",
    ".pptx",
    ".txt",
    ".csv",
    ".json",
    ".mobi",
    ".azw3",
    ".chm",
    ".djvu",
    ".mdx",
    ".mdd",
)
FILE_HOSTS = (
    "drive.google.com",
    "dropbox.com",
    "mediafire.com",
    "archive.org/download",
    "cloud.freemdict.com",
)
MAX_BYTES = 2 * 1024 * 1024 * 1024


def log_event(record):
    record = {"ts": datetime.now(timezone.utc).isoformat(), **record}
    with open("tg_fetch_links.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(record)


def direct_url(url):
    """روابط خدمات التخزين إلى روابط تنزيل مباشرة."""
    m = re.search(r"drive\.google\.com/file/d/([\w-]+)", url)
    if m:
        return (
            "https://drive.usercontent.google.com/download"
            f"?id={m.group(1)}&export=download&confirm=t"
        )
    m = re.search(r"drive\.google\.com/open\?id=([\w-]+)", url)
    if m:
        return (
            "https://drive.usercontent.google.com/download"
            f"?id={m.group(1)}&export=download&confirm=t"
        )
    if "dropbox.com" in url:
        return url.replace("dl=0", "dl=1")
    return url


def mediafire_direct(url):
    """استخراج رابط التنزيل المباشر من صفحة MediaFire."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", "ignore")
    m = re.search(r'href="(https://download[^"]+)"', html)
    if not m:
        raise RuntimeError("mediafire: no download link found")
    return m.group(1)


def download(url, dest_dir):
    if "mediafire.com" in url:
        url = mediafire_direct(url)
    url = direct_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError(f"got HTML page, not a file ({ctype})")
        name = Path(urllib.parse.urlparse(resp.geturl()).path).name
        if not name or "." not in name:
            cd = resp.headers.get("Content-Disposition", "")
            m = re.search(r'filename="?([^";]+)', cd)
            name = m.group(1) if m else "downloaded_file"
        path = Path(dest_dir) / name
        size = 0
        with open(path, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise RuntimeError(f"file exceeds {MAX_BYTES} bytes cap")
                fh.write(chunk)
    return path, size


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--execute", action="store_true", help="act; default dry-run")
    p.add_argument("--limit", type=int, default=0, help="max messages to scan")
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
    async with client:
        target = await client.get_entity(args.target)
        scanned = acted = 0
        async for msg in client.iter_messages(target, limit=args.limit or None):
            scanned += 1
            urls = []
            for u in URL_RE.findall(msg.message or ""):
                u = u.rstrip(".,;")
                host = urllib.parse.urlparse(u).netloc
                if any(h in host for h in SKIP_HOSTS):
                    continue
                path = urllib.parse.urlparse(u).path.lower()
                if path.endswith(FILE_EXTS) or any(h in u for h in FILE_HOSTS):
                    urls.append(u)
            if not urls:
                continue
            if not args.execute:
                log_event({"msg_id": msg.id, "urls": urls, "dry_run": True})
                continue
            ok_all = True
            for url in urls:
                try:
                    with tempfile.TemporaryDirectory() as td:
                        path, size = await asyncio.to_thread(download, url, td)
                        sent = await client.send_file(
                            target,
                            str(path),
                            caption=f"من رسالة #{msg.id}\n{url}"[:1024],
                        )
                        sent_size = getattr(
                            getattr(getattr(sent, "media", None), "document", None),
                            "size",
                            None,
                        )
                        if sent_size != size:
                            raise RuntimeError(f"verify size {sent_size} != {size}")
                    log_event({"msg_id": msg.id, "url": url, "bytes": size, "ok": True})
                except Exception as exc:  # noqa: BLE001
                    ok_all = False
                    log_event(
                        {
                            "msg_id": msg.id,
                            "url": url,
                            "ok": False,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
            if ok_all:
                await client.delete_messages(target, [msg.id])
                acted += 1
                log_event({"msg_id": msg.id, "deleted": True})
        print(f"scanned={scanned} deleted_link_messages={acted}")


if __name__ == "__main__":
    asyncio.run(main())
