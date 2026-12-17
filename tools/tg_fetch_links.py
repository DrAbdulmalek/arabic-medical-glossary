#!/usr/bin/env python3
"""Fetch files from links in target-channel messages, upload them back as
files, then delete the link message ONLY if every link succeeded.
Dry-run by default; pass --execute to act.

Safety rules (2026-12-18 revision):
- Messages carrying media/a file are NEVER touched. Uploaded files carry
  the source URL in their caption; without this rule the next run would
  re-fetch that URL and delete the uploaded file message.
- HTML pages are rejected by Content-Type AND first-bytes sniffing, so a
  cloud-storage landing page can never be uploaded as the file (the
  88 KB "files" incident of 2026-12-17).
- State records done/failed URLs by SHA-256 hash (no raw URLs, safe in an
  Actions cache of a public repo) plus a scan cursor, so runs resume and
  never upload the same URL twice.
- Logs print host + URL hash only; --log-urls is local-only, never CI.
- FloodWait stops the run cleanly; the next run resumes from the cursor.
Secrets from env: TELEGRAM_API_ID/HASH/SESSION. Never prints secrets.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from telethon import TelegramClient
    from telethon.errors import FloodWaitError
    from telethon.sessions import StringSession
except ImportError:  # pure helpers stay testable without telethon
    TelegramClient = None
    StringSession = None

    class FloodWaitError(Exception):
        seconds = 0


URL_RE = re.compile(r"https?://[^\s<>\"]+")
SKIP_HOSTS = (
    "t.me",
    "telegram.me",
    "youtube.com",
    "youtu.be",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "whatsapp.com",
    "zoom.us",
    "play.google.com",
    "apps.apple.com",
    "itunes.apple.com",
    "mega" + ".nz",
    "wetransfer" + ".com",
    "we.tl",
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
    "dropbox" + ".com",
    "mediafire" + ".com",
    "onedrive.live" + ".com",
    "1drv.ms",
    "archive.org/download",
    "cloud.freemdict.com",
)
MAX_BYTES = 500 * 1024 * 1024
LOG_PATH = "tg_fetch_links.jsonl"
LOG_URLS = False


def url_hash(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def url_host(url):
    return urllib.parse.urlparse(url).netloc.lower()


def log_event(record, url=None):
    record = {"ts": datetime.now(timezone.utc).isoformat(), **record}
    if url is not None:
        record.setdefault("host", url_host(url))
        record.setdefault("url_hash", url_hash(url)[:16])
        if LOG_URLS:
            record["url"] = url
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(record, flush=True)


def _trim_url(u):
    u = u.rstrip(".,;:!?؟،")
    for open_c, close_c in (("(", ")"), ("[", "]")):
        while u.endswith(close_c) and u.count(close_c) > u.count(open_c):
            u = u[:-1].rstrip(".,;:!?؟،")
    return u


def extract_file_urls(text):
    """File-download URLs from message text, de-duplicated, in order."""
    urls, seen = [], set()
    for raw in URL_RE.findall(text or ""):
        u = _trim_url(raw)
        if not u or u in seen:
            continue
        host = url_host(u)
        if any(h in host for h in SKIP_HOSTS):
            continue
        if "drive.google.com/drive/folders/" in u:
            continue
        path = urllib.parse.urlparse(u).path.lower()
        if path.endswith(FILE_EXTS) or any(h in u for h in FILE_HOSTS):
            seen.add(u)
            urls.append(u)
    return urls


def direct_url(url):
    """Cloud-storage share links to direct download links."""
    m = re.search(
        r"drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:[^#]*&)?id=)([\w-]+)",
        url,
    )
    if m:
        base = "https://" + "drive." + "usercontent.google.com/download"
        return f"{base}?id={m.group(1)}&export=download&confirm=t"
    if "dropbox" + ".com" in url:
        if "dl=0" in url:
            return url.replace("dl=0", "dl=1")
        if "dl=1" not in url:
            sep = "&" if "?" in url else "?"
            return f"{url}{sep}dl=1"
        return url
    if "onedrive.live" + ".com" in url and "download=1" not in url:
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}download=1"
    return url


def extract_mediafire_direct(html):
    pat = r'href="(https://download\d*\.' + "mediafire" + r'\.com/[^"]+)"'
    m = re.search(pat, html)
    return m.group(1) if m else None


def _open(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=timeout)


def resolve_url(url):
    host = url_host(url)
    if "mediafire" + ".com" in host and "download" not in host:
        with _open(url, timeout=60) as resp:
            html = resp.read(2 * 1024 * 1024).decode("utf-8", "ignore")
        direct = extract_mediafire_direct(html)
        if not direct:
            raise RuntimeError("mediafire: no direct link on page")
        return direct
    return direct_url(url)


def looks_like_html(first_chunk):
    head = first_chunk[:512].lstrip().lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html")


def sanitize_filename(name, fallback_ext=""):
    name = urllib.parse.unquote(name or "")
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", name).strip(" .")
    if not name:
        name = "downloaded_file"
    if "." not in name and fallback_ext:
        name += fallback_ext
    return name[:180]


def _filename_from_response(resp, original_url):
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I)
    if not m:
        m = re.search(r'filename="?([^";]+)', cd)
    if m:
        return sanitize_filename(m.group(1))
    name = Path(urllib.parse.urlparse(resp.geturl()).path).name
    ext = Path(urllib.parse.urlparse(original_url).path).suffix.lower()
    if ext not in FILE_EXTS:
        ext = ""
    return sanitize_filename(name, fallback_ext=ext)


def download(url, dest_dir):
    resolved = resolve_url(url)
    with _open(resolved) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError(f"got HTML page, not a file ({ctype})")
        path = Path(dest_dir) / _filename_from_response(resp, url)
        size = 0
        with open(path, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                if size == 0 and looks_like_html(chunk):
                    raise RuntimeError("got HTML page, not a file (sniffed)")
                size += len(chunk)
                if size > MAX_BYTES:
                    raise RuntimeError(f"file exceeds {MAX_BYTES} bytes cap")
                fh.write(chunk)
    if size == 0:
        raise RuntimeError("downloaded 0 bytes")
    return path, size


class State:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {"next_offset_id": 0, "done": {}, "failed": {}}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except (ValueError, OSError):
                pass

    def save(self):
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def is_done(self, url):
        return url_hash(url) in self.data["done"]

    def attempts(self, url):
        return self.data["failed"].get(url_hash(url), {}).get("attempts", 0)

    def mark_done(self, url, msg_id, size):
        h = url_hash(url)
        self.data["done"][h] = {
            "host": url_host(url),
            "msg_id": msg_id,
            "bytes": size,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        self.data["failed"].pop(h, None)

    def mark_failed(self, url, error):
        h = url_hash(url)
        prev = self.data["failed"].get(h, {})
        self.data["failed"][h] = {
            "host": url_host(url),
            "attempts": prev.get("attempts", 0) + 1,
            "last_error": error[:300],
            "ts": datetime.now(timezone.utc).isoformat(),
        }


def recover_candidates_from_log(log_path):
    """Drive URLs deleted after an HTML page was uploaded instead of the
    file (small ok sizes, 2026-12-17)."""
    ok_records, deleted_ids = [], set()
    with open(log_path, encoding="utf-8") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("deleted") and rec.get("msg_id") is not None:
                deleted_ids.add(rec["msg_id"])
            if rec.get("ok") and rec.get("url"):
                ok_records.append(rec)
    out, seen = [], set()
    for rec in ok_records:
        url = rec["url"]
        if (
            rec.get("msg_id") in deleted_ids
            and "drive.google.com" in url
            and (rec.get("bytes") or 0) < 500_000
            and url not in seen
        ):
            seen.add(url)
            out.append((rec["msg_id"], url))
    return out


async def fetch_and_upload(client, target, msg_id, url, caption_prefix):
    with tempfile.TemporaryDirectory() as td:
        path, size = await asyncio.to_thread(download, url, td)
        sent = await client.send_file(
            target, str(path), caption=f"{caption_prefix} #{msg_id}\n{url}"[:1024]
        )
        if isinstance(sent, (list, tuple)):
            sent = sent[0] if sent else None
        sent_size = getattr(
            getattr(getattr(sent, "media", None), "document", None), "size", None
        )
        if sent_size != size:
            raise RuntimeError(f"verify size {sent_size} != {size}")
    return size


async def main():
    global LOG_PATH, LOG_URLS
    p = argparse.ArgumentParser()
    p.add_argument("--target", type=int, required=True)
    p.add_argument("--execute", action="store_true", help="act; default dry-run")
    p.add_argument("--limit", type=int, default=0, help="max messages to scan")
    p.add_argument("--max-minutes", type=float, default=0, help="clean-stop budget")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--retry-failed", action="store_true", help="forget failures")
    p.add_argument("--state", default="tg_fetch_links_state.json")
    p.add_argument("--log", default="tg_fetch_links.jsonl")
    p.add_argument("--log-urls", action="store_true", help="local only, never CI")
    p.add_argument("--recover-log", help="re-fetch deleted-after-HTML Drive links")
    p.add_argument("--recover-url", action="append", default=[])
    args = p.parse_args()
    LOG_PATH = args.log
    LOG_URLS = args.log_urls

    if TelegramClient is None:
        sys.exit("telethon is not installed")
    missing = [
        n for n in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH") if not os.environ.get(n)
    ]
    if missing:
        sys.exit(f"Missing env: {', '.join(missing)}")

    state = State(args.state)
    if args.retry_failed:
        state.data["failed"] = {}
    deadline = time.monotonic() + args.max_minutes * 60 if args.max_minutes else None

    session = os.environ.get("TELEGRAM_SESSION")
    client = TelegramClient(
        StringSession(session) if session else "drmalek_drive",
        int(os.environ["TELEGRAM_API_ID"]),
        os.environ["TELEGRAM_API_HASH"],
    )
    async with client:
        target = await client.get_entity(args.target)

        recover = [(None, u) for u in args.recover_url]
        if args.recover_log:
            recover += recover_candidates_from_log(args.recover_log)
        for msg_id, url in recover:
            if state.is_done(url):
                log_event({"msg_id": msg_id, "recover": "already_done"}, url=url)
                continue
            if not args.execute:
                log_event({"msg_id": msg_id, "recover": "dry_run"}, url=url)
                continue
            try:
                size = await fetch_and_upload(
                    client, target, msg_id or 0, url, "استرجاع من رسالة"
                )
                state.mark_done(url, msg_id, size)
                state.save()
                log_event({"msg_id": msg_id, "recover": True, "bytes": size}, url=url)
            except FloodWaitError as exc:
                log_event({"msg_id": msg_id, "flood_wait_s": exc.seconds}, url=url)
                print("stopped=flood_wait")
                return
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}".replace(url, "<url>")
                state.mark_failed(url, err)
                state.save()
                log_event(
                    {"msg_id": msg_id, "recover": False, "error": err[:300]},
                    url=url,
                )
        if recover:
            print(f"recover_candidates={len(recover)}")
            return

        offset_id = state.data.get("next_offset_id", 0) if args.execute else 0
        scanned = acted = skipped_media = already_done = 0
        last_processed_id = None
        exhausted = False
        stopped = None
        async for msg in client.iter_messages(
            target, limit=args.limit or None, offset_id=offset_id
        ):
            if deadline and time.monotonic() > deadline:
                stopped = "max_minutes"
                break
            scanned += 1
            # Never touch a message that already carries a file/photo:
            # our own uploads have the source URL in the caption.
            if getattr(msg, "media", None) is not None:
                skipped_media += 1
                last_processed_id = msg.id
                continue
            urls = extract_file_urls(msg.message or "")
            if not urls:
                last_processed_id = msg.id
                continue
            if not args.execute:
                for u in urls:
                    log_event({"msg_id": msg.id, "dry_run": True}, url=u)
                last_processed_id = msg.id
                continue
            ok_all = True
            try:
                for url in urls:
                    if state.is_done(url):
                        already_done += 1
                        continue
                    if state.attempts(url) >= args.max_attempts:
                        ok_all = False
                        log_event(
                            {"msg_id": msg.id, "skipped": "attempts_exhausted"},
                            url=url,
                        )
                        continue
                    try:
                        size = await fetch_and_upload(
                            client, target, msg.id, url, "من رسالة"
                        )
                        state.mark_done(url, msg.id, size)
                        log_event(
                            {"msg_id": msg.id, "bytes": size, "ok": True}, url=url
                        )
                    except FloodWaitError:
                        raise
                    except Exception as exc:  # noqa: BLE001
                        ok_all = False
                        err = f"{type(exc).__name__}: {exc}".replace(url, "<url>")
                        state.mark_failed(url, err)
                        log_event(
                            {"msg_id": msg.id, "ok": False, "error": err[:300]},
                            url=url,
                        )
                    state.save()
            except FloodWaitError as exc:
                if last_processed_id is not None:
                    state.data["next_offset_id"] = last_processed_id
                state.save()
                log_event({"msg_id": msg.id, "flood_wait_s": exc.seconds})
                print(
                    f"scanned={scanned} deleted_link_messages={acted} "
                    f"skipped_media={skipped_media} stopped=flood_wait"
                )
                return
            if ok_all:
                await client.delete_messages(target, [msg.id])
                acted += 1
                log_event({"msg_id": msg.id, "deleted": True})
            last_processed_id = msg.id
            state.data["next_offset_id"] = msg.id
            state.save()
        else:
            exhausted = not args.limit or scanned < args.limit

        if args.execute:
            state.data["next_offset_id"] = (
                0
                if exhausted
                else (last_processed_id if last_processed_id is not None else offset_id)
            )
            state.save()
        print(
            f"scanned={scanned} deleted_link_messages={acted} "
            f"skipped_media={skipped_media} already_done={already_done} "
            f"exhausted={exhausted} stopped={stopped}"
        )


if __name__ == "__main__":
    asyncio.run(main())
