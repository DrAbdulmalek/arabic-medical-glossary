#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tg_wave.py — محرك «الموجة الطبية-الترجمية» لنسخ محتوى قنوات تيليجرام إلى قناة خاصة.

مُعاد بناؤه وفق ما وثّقه أرشيف المحادثة (2026-12-16) مع معالجة أسباب التعليق
المسجّلة فيه:
  - مجموعات النقاش الضخمة توضع في آخر الطابور ولا توقف الموجة
    (ميزانية وقت لكل مصدر + حد رسائل لكل مصدر + استئناف من نقطة الحفظ).
  - التشغيل في الخلفية بلا أنابيب مثل «| head» التي كانت تقتل العملية عبر SIGPIPE
    (يُتجاهَل SIGPIPE ويُكتب السجل في ملف).
  - نبض مراقبة دوري يحدّث ملف التقدم والسجل حتى في فترات غياب التقدم.
  - فحص أنواع الوسائط عبر السمات (DocumentAttributeVideo.round_message) بدل
    استيراد MessageMediaRound غير الموجود في telethon 1.46.
  - نقطة حفظ بعد كل رسالة معالجة → استئناف دون تكرار أو فقد.

الاستخدام السريع:
  # بيانات التطبيق (من my.telegram.org) — لا تلصقها في أي محادثة أو ملف مشترك:
  export TG_API_ID=xxxx
  export TG_API_HASH=xxxx

  python3 tg_wave.py --login                     # تسجيل دخول تفاعلي مرة واحدة
  python3 tg_wave.py --sources sources.txt --target -100xxxxxxxxxx --dry-run
  nohup python3 tg_wave.py --sources sources.txt --target -100xxxxxxxxxx > wave.out 2>&1 &
  python3 tg_wave.py --status

تنبيه أمني: ملف الجلسة (*.session) يكفي لدخول حسابك بالكامل. احفظه محلياً فقط،
لا تنسخه في أي محادثة أو مستودع، وأضف «*.session» إلى .gitignore.
إذا تسربت سلسلة/ملف جلسة: إنهِ الجلسة من تيليجرام (الإعدادات > الأجهزة) ثم سجّل من جديد.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from telethon import TelegramClient, errors
    from telethon.tl.functions.messages import (
        CheckChatInviteRequest,
        ImportChatInviteRequest,
    )
    from telethon.tl.types import (
        Channel,
        Chat,
        User,
        PeerChannel,
        PeerChat,
        Message,
        MessageService,
        MessageEmpty,
        MessageMediaDocument,
        MessageMediaPhoto,
        MessageMediaWebPage,
        MessageMediaContact,
        MessageMediaDice,
        MessageMediaGame,
        MessageMediaGeo,
        MessageMediaGeoLive,
        MessageMediaGiveaway,
        MessageMediaInvoice,
        MessageMediaPaidMedia,
        MessageMediaPoll,
        MessageMediaStory,
        MessageMediaUnsupported,
        MessageMediaVenue,
        MessageMediaEmpty,
        DocumentAttributeAnimated,
        DocumentAttributeAudio,
        DocumentAttributeSticker,
        DocumentAttributeVideo,
        Document,
    )
except ImportError:  # pragma: no cover - رسالة عربية واضحة
    print(
        'خطأ: مكتبة telethon غير مثبتة. ثبّتها بأمر: pip install "telethon>=1.46"',
        file=sys.stderr,
    )
    raise SystemExit(2)

VERSION = "2.0"

log = logging.getLogger("tg_wave")

# أنماط/ثوابت عامة
URL_RE = re.compile(r"(https?://|t\.me/)", re.I)
INVITE_RE = re.compile(r"(?:joinchat/|\+)([A-Za-z0-9_-]{10,})")
C_LINK_RE = re.compile(r"t\.me/c/(\d+)")
MEGAGROUP_RANK, GROUP_RANK, CHANNEL_RANK = 2, 1, 0

SKIP_OTHER_MEDIA = (
    (MessageMediaPoll, "استطلاع رأي"),
    (MessageMediaContact, "بطاقة جهة اتصال"),
    (MessageMediaDice, "رمز نرد متحرك"),
    (MessageMediaGame, "لعبة"),
    (MessageMediaGeo, "موقع جغرافي"),
    (MessageMediaGeoLive, "موقع جغرافي مباشر"),
    (MessageMediaVenue, "مكان"),
    (MessageMediaGiveaway, "مسابقة/هدية"),
    (MessageMediaInvoice, "فاتورة"),
    (MessageMediaPaidMedia, "وسائط مدفوعة"),
    (MessageMediaStory, "قصة (story)"),
    (MessageMediaUnsupported, "وسائط غير مدعومة"),
    (MessageMediaEmpty, "وسائط فارغة"),
)


# ─────────────────────────────────────────────────────────────────────────────
# أدوات مساعدة
# ─────────────────────────────────────────────────────────────────────────────


def now_iso():
    """طابع زمني محلي بصيغة ISO (بدون نطاق زمني طويل)."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


ALLOWED_EXTS = {
    "pdf",
    "epub",
    "docx",
    "doc",
    "zip",
    "rar",
    "7z",
    "xlsx",
    "xls",
    "pptx",
    "txt",
    "md",
    "csv",
    "json",
    "mobi",
    "azw3",
    "chm",
    "djvu",
    "mdx",
    "mdd",
}
MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024


# ── إزالة التكرار عبر المصادر (قاعدة التدقيق 2026-12-17) ──
# المفتاحان: معرّف مستند تيليجرام نفسه، و(اسم ملف مطبّع + حجم بالبايت).
# الفهرس يُحفظ في tg_wave_seen.json بجانب ملف التقدم ويبقى عبر الاستئنافات،
# فلا يُنسخ الكتاب نفسه من خمس قنوات خمس مرات إلى DrMalekDrive.
def doc_dedup_keys(msg):
    media = getattr(msg, "media", None)
    doc = getattr(media, "document", None)
    if doc is None:
        return []
    keys = []
    if getattr(doc, "id", None):
        keys.append(f"id:{doc.id}")
    fname = ""
    for a in getattr(doc, "attributes", []) or []:
        fname = getattr(a, "file_name", "") or fname
    size = getattr(doc, "size", 0) or 0
    if fname and size:
        norm = re.sub(r"[\s_\-]+", " ", fname.strip().lower())
        keys.append(f"name:{norm}|{size}")
    return keys


class SeenIndex:
    def __init__(self, path, dry_run=False):
        self.path = Path(path)
        self.dry_run = dry_run
        self.seen = {}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.seen = loaded
            except (json.JSONDecodeError, OSError) as exc:
                log.warning(
                    "تعذر قراءة فهرس التكرار %s (%s) — يبدأ فارغاً", self.path, exc
                )

    def find(self, keys):
        for k in keys:
            if k in self.seen:
                return self.seen[k]
        return None

    def add(self, keys, where):
        for k in keys:
            self.seen.setdefault(k, where)
        if not self.dry_run:
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.seen, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)


def classify_message(
    msg,
    include_images=False,
    min_text_chars=15,
    max_file_bytes=MAX_FILE_BYTES,
    allowed_exts=ALLOWED_EXTS,
):
    """يصنّف رسالة واحدة وفق قاعدة «مهم/غير مهم» الموثقة في الأرشيف.

    المطلوب: نصوص وكتب وملفات، دون الفيديو والصوتيات (والصور افتراضياً —
    قرار قابل للتعديل بـ --include-images لأن كتباً كثيرة تُنشر كألبومات صور).

    يعيد dict: {keep, reason, category, text, has_url}
    """
    text = getattr(msg, "message", None) or ""
    has_url = bool(URL_RE.search(text))

    # رسائل خدمية/فارغة
    if isinstance(msg, (MessageService, MessageEmpty)):
        return {
            "keep": False,
            "reason": "رسالة خدمية/فارغة",
            "category": "service",
            "text": text,
            "has_url": has_url,
        }

    media = getattr(msg, "media", None)

    # معاينة ويب: تُعامل كنص/رابط (يُعاد إرسال النص والمعاينة)
    if isinstance(media, MessageMediaWebPage):
        if len(text.strip()) >= min_text_chars or has_url:
            return {
                "keep": True,
                "reason": "رابط/نص مع معاينة",
                "category": "link",
                "text": text,
                "has_url": True,
            }
        return {
            "keep": False,
            "reason": "نص قصير/غير مهم",
            "category": "short_text",
            "text": text,
            "has_url": has_url,
        }

    if isinstance(media, MessageMediaDocument) and isinstance(
        getattr(media, "document", None), Document
    ):
        attrs = getattr(media.document, "attributes", []) or []
        mime = (getattr(media.document, "mime_type", "") or "").lower()
        if any(isinstance(a, DocumentAttributeAnimated) for a in attrs):
            return {
                "keep": False,
                "reason": "صورة متحركة (GIF)",
                "category": "gif",
                "text": text,
                "has_url": has_url,
            }
        if any(isinstance(a, DocumentAttributeSticker) for a in attrs):
            return {
                "keep": False,
                "reason": "ملصق",
                "category": "sticker",
                "text": text,
                "has_url": has_url,
            }
        for a in attrs:
            if isinstance(a, DocumentAttributeVideo):
                # التعديل الموثق في الأرشيف: لا يوجد MessageMediaRound في telethon 1.46؛
                # الفيديو الدائري يُكشف عبر DocumentAttributeVideo.round_message
                if getattr(a, "round_message", False):
                    return {
                        "keep": False,
                        "reason": "فيديو دائري",
                        "category": "round_video",
                        "text": text,
                        "has_url": has_url,
                    }
                return {
                    "keep": False,
                    "reason": "فيديو",
                    "category": "video",
                    "text": text,
                    "has_url": has_url,
                }
        for a in attrs:
            if isinstance(a, DocumentAttributeAudio):
                if getattr(a, "voice", False):
                    return {
                        "keep": False,
                        "reason": "رسالة صوتية",
                        "category": "voice",
                        "text": text,
                        "has_url": has_url,
                    }
                return {
                    "keep": False,
                    "reason": "ملف صوتي",
                    "category": "audio",
                    "text": text,
                    "has_url": has_url,
                }
        if mime.startswith("video/"):
            return {
                "keep": False,
                "reason": "فيديو",
                "category": "video",
                "text": text,
                "has_url": has_url,
            }
        if mime.startswith("audio/"):
            return {
                "keep": False,
                "reason": "ملف صوتي",
                "category": "audio",
                "text": text,
                "has_url": has_url,
            }
        # قواعد النسخ الانتقائي (تدقيق 2026-12-17): امتدادات كتب/بيانات فقط
        # وسقف حجم، حتى لا تُنسخ تطبيقات أو أرشيفات عملاقة
        fname = ""
        for a in attrs:
            fname = getattr(a, "file_name", "") or fname
        ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
        if allowed_exts is not None and ext not in allowed_exts:
            return {
                "keep": False,
                "reason": f"امتداد مستبعد ({ext or '?'})",
                "category": "ext_excluded",
                "text": text,
                "has_url": has_url,
            }
        size = getattr(media.document, "size", 0) or 0
        if max_file_bytes and size > max_file_bytes:
            return {
                "keep": False,
                "reason": f"أكبر من السقف ({size//1048576}MB)",
                "category": "too_large",
                "text": text,
                "has_url": has_url,
            }
        return {
            "keep": True,
            "reason": "ملف/كتاب",
            "category": "document",
            "text": text,
            "has_url": has_url,
        }

    if isinstance(media, MessageMediaPhoto):
        if include_images:
            return {
                "keep": True,
                "reason": "صورة",
                "category": "photo",
                "text": text,
                "has_url": has_url,
            }
        return {
            "keep": False,
            "reason": "صورة",
            "category": "photo",
            "text": text,
            "has_url": has_url,
        }

    for media_cls, reason in SKIP_OTHER_MEDIA:
        if isinstance(media, media_cls):
            return {
                "keep": False,
                "reason": reason,
                "category": "other_media",
                "text": text,
                "has_url": has_url,
            }

    if media is None:
        # نص مجرد
        if len(text.strip()) >= min_text_chars or has_url:
            return {
                "keep": True,
                "reason": "نص",
                "category": "text",
                "text": text,
                "has_url": has_url,
            }
        return {
            "keep": False,
            "reason": "نص قصير/غير مهم",
            "category": "short_text",
            "text": text,
            "has_url": has_url,
        }

    return {
        "keep": False,
        "reason": "وسائط غير معروفة",
        "category": "other_media",
        "text": text,
        "has_url": has_url,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ملف المصادر وملف التقدم
# ─────────────────────────────────────────────────────────────────────────────


class SourceSpec:
    """سطر واحد في ملف المصادر."""

    def __init__(self, raw):
        self.raw = raw.strip()
        self.kind = None  # username | invite | channel_id | group_id | c_link
        self.value = None
        self._parse()

    def _parse(self):
        s = self.raw
        if not s or s.startswith("#"):
            self.kind, self.value = "empty", ""
            return
        m = C_LINK_RE.search(s)
        if m:  # رابط داخلي قناة خاصة t.me/c/<id>/...
            self.kind, self.value = "channel_id", "-100" + m.group(1)
            return
        m = INVITE_RE.search(s)
        if m:  # رابط دعوة خاص
            self.kind, self.value = "invite", m.group(1)
            return
        s2 = s
        if s2.startswith("@"):
            self.kind, self.value = "username", s2[1:]
            return
        if s2.lower().startswith("http"):
            s2 = s2.split("?", 1)[0].rstrip("/")
            s2 = re.sub(r"^https?://(www\.)?t\.me/", "", s2, flags=re.I)
        if re.fullmatch(r"-100\d{6,}", s2):
            self.kind, self.value = "channel_id", s2
            return
        if re.fullmatch(r"-\d+", s2):
            self.kind, self.value = "group_id", s2
            return
        if re.fullmatch(r"\d{6,}", s2):
            self.kind, self.value = "channel_id", "-100" + s2
            return
        self.kind, self.value = "username", s2.lstrip("@")

    def peer(self):
        if self.kind == "channel_id":
            return PeerChannel(int(self.value[4:]))
        if self.kind == "group_id":
            return PeerChat(int(self.value[1:]))
        return None


def parse_sources(path):
    """يقرأ ملف المصادر: سطر لكل قناة/مجموعة؛ # تعليق؛ الصيغ مدعومة في README."""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"خطأ: ملف المصادر غير موجود: {p}")
    specs, errors = [], []
    for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        spec = SourceSpec(line)
        if spec.kind in ("empty", None):
            continue
        if spec.kind == "username" and (" " in spec.value or "/" in spec.value):
            errors.append(f"سطر {lineno}: صيغة غير مفهومة: {line!r}")
            continue
        specs.append(spec)
    return specs, errors


def append_jsonl(path, record):
    """سجل أحداث/إعادة محاولة بصيغة JSONL — سطر لكل حدث، قابل للتحليل."""
    record = {"ts": datetime.now(timezone.utc).isoformat(), **record}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


import re as _re
import urllib.parse as _up
import urllib.request as _ur

_LINK_RE = _re.compile(r"https?://[^\s<>\")\]]+")
_LINK_EXTS = (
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
_LINK_HOSTS = (
    "drive.google.com",
    "dropbox.com",
    "mediafire.com",
    "archive.org/download",
    "cloud.freemdict.com",
)


def file_links(text):
    out = []
    for u in _LINK_RE.findall(text or ""):
        u = u.rstrip(".,;")
        if _up.urlparse(u).path.lower().endswith(_LINK_EXTS) or any(
            h in u for h in _LINK_HOSTS
        ):
            out.append(u)
    return out


def direct_url(url):
    m = _re.search(r"drive\.google\.com/(?:file/d/|open\?id=)([\w-]+)", url)
    if m:
        return (
            "https://drive.usercontent.google.com/download"
            f"?id={m.group(1)}&export=download&confirm=t"
        )
    if "dropbox.com" in url:
        return url.replace("dl=0", "dl=1")
    return url


def download_link(url, dest_dir):
    from pathlib import Path as _P

    req = _ur.Request(direct_url(url), headers={"User-Agent": "Mozilla/5.0"})
    with _ur.urlopen(req, timeout=120) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError(f"got HTML page, not a file ({ctype})")
        name = _P(_up.urlparse(resp.geturl()).path).name
        if not name or "." not in name:
            cd = resp.headers.get("Content-Disposition", "")
            m = _re.search(r'filename="?([^";]+)', cd)
            name = m.group(1) if m else "downloaded_file"
        path = _P(dest_dir) / name
        size = 0
        with open(path, "wb") as fh:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                size += len(chunk)
                if size > 2 * 1024 * 1024 * 1024:
                    raise RuntimeError("link file exceeds 2GB cap")
                fh.write(chunk)
    return path, size


def parse_only_exts(value):
    """يحول "mdx,mdd" إلى مجموعة امتدادات، أو None عند غياب الخيار."""
    if not value:
        return None
    exts = {e.strip().lower().lstrip(".") for e in str(value).split(",") if e.strip()}
    return exts or None


def doc_ext(msg):
    """امتداد اسم ملف المستند بحروف صغيرة، أو سلسلة فارغة."""
    doc = getattr(getattr(msg, "media", None), "document", None)
    fname = ""
    for a in getattr(doc, "attributes", []) or []:
        fname = getattr(a, "file_name", "") or fname
    return fname.rsplit(".", 1)[-1].lower() if "." in fname else ""


def load_retry_entries(path):
    """يقرأ tg_wave_retry.jsonl ويعيد إدخالات فريدة (source, msg_id) بترتيب ظهورها.

    الأسطر التالفة أو الناقصة تُتخطى ولا توقف إعادة المحاولة.
    """
    entries, seen_keys = [], set()
    p = Path(path)
    if not p.exists():
        return entries
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            source, msg_id = str(rec["source"]), int(rec["msg_id"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
        if (source, msg_id) in seen_keys:
            continue
        seen_keys.add((source, msg_id))
        entries.append({"source": source, "msg_id": msg_id, "title": rec.get("title")})
    return entries


def load_retry_done(path):
    """(source, msg_id) التي انتهت بنجاح أو كُمكررة في محاولات سابقة."""
    done = set()
    p = Path(path)
    if not p.exists():
        return done
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("status") in ("sent", "duplicate"):
            try:
                done.add((str(rec["source"]), int(rec["msg_id"])))
            except (KeyError, TypeError, ValueError):
                continue
    return done


class ProgressStore:
    """ملف تقدم (JSON) يُكتب ذرياً؛ نقطة الحفظ = last_msg_id لكل مصدر."""

    def __init__(self, path, dry_run=False):
        self.path = Path(path)
        self.dry_run = dry_run
        self.data = {
            "version": VERSION,
            "target": None,
            "updated_at": None,
            "heartbeat_at": None,
            "totals": {
                "scanned": 0,
                "kept": 0,
                "sent": 0,
                "skipped": 0,
                "errors": 0,
                "by_reason": {},
            },
            "sources": {},
            "order": [],
        }
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and "sources" in loaded:
                    self.data.update(loaded)
                    self.data.setdefault("totals", {}).setdefault("by_reason", {})
            except (json.JSONDecodeError, OSError) as exc:
                log.warning(
                    "تعذر قراءة ملف التقدم %s (%s) — يبدأ من الصفر", self.path, exc
                )
        self._dirty = False
        self._last_flush = 0.0

    def ensure(self, spec, title=None, kind=None):
        defaults = {
            "status": "pending",
            "kind": kind or spec.kind,
            "title": title,
            "last_msg_id": 0,
            "scanned": 0,
            "kept": 0,
            "sent": 0,
            "skipped": 0,
            "errors": 0,
            "by_reason": {},
            "started_at": None,
            "finished_at": None,
            "paused_reason": None,
            "error": None,
        }
        st = self.data["sources"].setdefault(spec.raw, dict(defaults))
        # تطبيع الحقول إذا كان الملف بصيغة قديمة (مثل progress.json السابق)
        for key, val in defaults.items():
            st.setdefault(key, val)
        if title:
            st["title"] = title
        if kind:
            st["kind"] = kind
        if spec.raw not in self.data["order"]:
            self.data["order"].append(spec.raw)
        return st

    def bump(self, state, field, reason=None):
        state[field] = state.get(field, 0) + 1
        self.data["totals"][field] = self.data["totals"].get(field, 0) + 1
        if reason:
            for bucket in (state["by_reason"], self.data["totals"]["by_reason"]):
                bucket[reason] = bucket.get(reason, 0) + 1
        self._dirty = True

    def flush(self, force=False):
        """كتابة ذرية (tmp + replace) مع خفض عدد الكتابات (كل ثانيتين على الأقل)."""
        if self.dry_run or not self._dirty:
            return
        if not force and (time.monotonic() - self._last_flush) < 2.0:
            return
        self.data["updated_at"] = now_iso()
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        os.replace(tmp, self.path)
        self._dirty = False
        self._last_flush = time.monotonic()

    def summary_lines(self):
        lines = []
        done = sum(1 for s in self.data["sources"].values() if s["status"] == "done")
        in_prog = sum(
            1 for s in self.data["sources"].values() if s["status"] == "in_progress"
        )
        failed = sum(
            1 for s in self.data["sources"].values() if s["status"] == "failed"
        )
        skipped = sum(
            1 for s in self.data["sources"].values() if s["status"] == "skipped"
        )
        pending = sum(
            1 for s in self.data["sources"].values() if s["status"] == "pending"
        )
        lines.append(
            f"مصادر: {len(self.data['sources'])} — مكتملة {done}، "
            f"قيد التنفيذ {in_prog}، متعثرة {failed}، مستبعدة {skipped}، "
            f"بالانتظار {pending}"
        )
        t = self.data["totals"]
        lines.append(
            f"الإجمالي: فُحص {t.get('scanned', 0)}، مهم {t.get('kept', 0)}، "
            f"نُسخ فعلياً {t.get('sent', 0)}، استُبعد {t.get('skipped', 0)}، "
            f"أخطاء {t.get('errors', 0)}"
        )
        reasons = t.get("by_reason", {})
        if reasons:
            top = sorted(reasons.items(), key=lambda kv: -kv[1])[:8]
            lines.append("أسباب الاستبعاد: " + "، ".join(f"{k}: {v}" for k, v in top))
        return lines


# ─────────────────────────────────────────────────────────────────────────────
# المحرك
# ─────────────────────────────────────────────────────────────────────────────


class StopRun(Exception):
    """خطأ قاتل في الهدف (مثلاً لا صلاحية كتابة) — توقف كامل بعد الحفظ."""


class WaveEngine:
    def __init__(self, client, args, progress):
        self.client = client
        self.args = args
        self.seen = SeenIndex(
            getattr(args, "seen", "tg_wave_seen.json"), dry_run=args.dry_run
        )
        self.progress = progress
        self.stop = False
        self.target = None
        self.target_kind = None

    # ── الحل والترتيب ──

    async def resolve_target(self, raw):
        s = (raw or "").strip()
        if not s:
            raise StopRun("لم يُحدد الهدف (--target)")
        try:
            ent = await self.client.get_entity(
                int(s) if re.fullmatch(r"-?\d+", s) else s
            )
        except (ValueError, TypeError):
            ent = await self.client.get_entity(s)
        if isinstance(ent, Channel) and ent.broadcast:
            self.target_kind = "قناة"
        elif isinstance(ent, Channel):
            self.target_kind = "مجموعة نقاش"
        elif isinstance(ent, Chat):
            self.target_kind = "مجموعة"
        else:
            raise StopRun(f"الهدف ليس قناة/مجموعة: {type(ent).__name__}")
        return ent

    async def resolve_source(self, spec):
        """يحوّل سطر المصادر إلى كيان تيليجرام، مع دعم روابط الدعوة الاختياري."""
        if spec.kind == "invite":
            if not self.args.join_via_links:
                return (
                    None,
                    "رابط دعوة خاص: مطلوب الانضمام أولاً أو تمرير --join-via-links",
                )
            invite = await self.client(CheckChatInviteRequest(spec.value))
            if hasattr(invite, "chat") and invite.chat is not None:
                return invite.chat, None
            updates = await self.client(ImportChatInviteRequest(spec.value))
            for chat in getattr(updates, "chats", []) or []:
                return chat, None
            return None, "انضمام عبر رابط الدعوة لم يُعد كياناً"
        peer = spec.peer()
        if peer is not None:
            return await self.client.get_entity(peer), None
        return await self.client.get_entity(spec.value), None

    def kind_of(self, ent):
        if isinstance(ent, Channel):
            return (
                ("قناة", CHANNEL_RANK)
                if ent.broadcast
                else ("مجموعة نقاش", MEGAGROUP_RANK)
            )
        if isinstance(ent, Chat):
            return "مجموعة", GROUP_RANK
        return "مستخدم", 3

    def plan_queue(self, resolved):
        """القنوات أولاً ثم المجموعات ثم مجموعات النقاش الضخمة آخراً (درس الأرشيف)."""
        items = list(resolved)  # (spec, entity|None, err|None)
        if self.args.order == "file":
            return items

        def key(item):
            spec, ent, _err = item
            if ent is None:
                return (9, 0)
            _kind, rank = self.kind_of(ent)
            return (rank, 0)

        return sorted(items, key=key)

    # ── الإرسال ──

    async def send_copy(self, msg):
        """نسخ حقيقي: المستندات تُنزَّل ثم تُرفع من جديد، لأن إعادة استخدام
        مرجع الوسائط خادمياً يجعل تيليجرام يعرض «لا يمكن عرض هذه الرسالة
        بسبب انتهاك حقوق النشر» للمحتوى المحمي. النصوص والصور كما هي."""
        links = file_links(msg.message or "")
        if links and not getattr(msg, "media", None):
            import tempfile

            sent = None
            for url in links:
                with tempfile.TemporaryDirectory() as td:
                    path, size = await asyncio.to_thread(download_link, url, td)
                    sent = await self.client.send_file(
                        self.target,
                        str(path),
                        caption=f"{(msg.message or '')[:900]}\n{url}"[:1024],
                    )
                    sent_size = getattr(
                        getattr(getattr(sent, "media", None), "document", None),
                        "size",
                        None,
                    )
                    if sent_size != size:
                        raise RuntimeError(f"verify link size {sent_size} != {size}")
            return sent
        if getattr(msg, "media", None):
            import tempfile

            with tempfile.TemporaryDirectory() as td:
                path = await self.client.download_media(msg, file=td)
                if not path:
                    raise RuntimeError("download_media returned nothing")
                caption = (msg.message or "")[:1024] or None
                return await self.client.send_file(self.target, path, caption=caption)
        return await self.client.send_message(self.target, msg)

    async def send_forward(self, msg):
        sent = await self.client.forward_messages(
            self.target, msg.id, from_peer=self.target_peer_of(msg)
        )
        return sent[0] if isinstance(sent, list) and sent else sent

    def target_peer_of(self, msg):
        return getattr(msg, "peer_id", None) or self.target

    @staticmethod
    def verify_sent(src, sent):
        """مقارنة المصدر بالواصل: وجود الوسائط وحجم المستند واسمه والتعليق.
        عدم التطابق يرفع خطأ يُسجَّل وتُتخطى الرسالة، ولا تُعدّ منسوخة."""
        if sent is None:
            raise RuntimeError("verify: no sent message returned")
        src_doc = getattr(getattr(src, "media", None), "document", None)
        sent_doc = getattr(getattr(sent, "media", None), "document", None)
        if src_doc is not None:
            if sent_doc is None:
                raise RuntimeError("verify: document missing in target")
            if getattr(src_doc, "size", None) != getattr(sent_doc, "size", None):
                raise RuntimeError(
                    f"verify: size mismatch {src_doc.size} != {sent_doc.size}"
                )
        elif getattr(src, "media", None) is not None and not getattr(
            sent, "media", None
        ):
            raise RuntimeError("verify: media missing in target")
        src_text = (src.message or "")[:1024]
        if src_text and src_text not in (sent.message or ""):
            raise RuntimeError("verify: caption/text mismatch")

    async def send_one(self, msg):
        """إرسال رسالة مهمة مع معالجة الأخطاء المعروفة وإعادة المحاولة."""
        waits = 0
        refetched = False
        while True:
            try:
                if self.args.mode == "forward":
                    sent = await self.send_forward(msg)
                else:
                    sent = await self.send_copy(msg)
                self.verify_sent(msg, sent)
                return True
            except (errors.FloodWaitError, errors.SlowModeWaitError) as exc:
                waits += 1
                if waits > 20:
                    raise
                delay = int(getattr(exc, "seconds", 5) or 5) + 1
                log.warning(
                    "انتظار مطلوب من الخادم %s ثانية (رسالة #%s)", delay, msg.id
                )
                await asyncio.sleep(min(delay, 900))
                self.progress.flush()
            except errors.FileReferenceExpiredError:
                if refetched:
                    raise
                refetched = True
                fresh = await self.client.get_messages(
                    self.target_peer_of(msg), ids=msg.id
                )
                if fresh:
                    msg = fresh[0]
                log.info("انتهت صلاحية مرجع الملف — أُعيد جلب الرسالة #%s", msg.id)
            except (
                errors.ChatWriteForbiddenError,
                errors.UserBannedInChannelError,
                errors.BotGroupsBlockedError,
            ):
                raise StopRun(
                    "لا صلاحية كتابة في القناة الهدف — أوقف التشغيل بعد الحفظ"
                )

    # ── إعادة محاولة الفاشل من سجل tg_wave_retry.jsonl ──

    async def retry_failed(self):
        """يعيد محاولة كل رسالة فاشلة مسجلة، مرة واحدة لكل إدخال فريد.

        النتائج تُكتب في ملف نتائج منفصل ولا يُعدَّل سجل الفشل الأصلي؛
        ما نجح أو تبيّن أنه مكرر لا يُعاد إرساله في تشغيل لاحق.
        الرسالة كانت «مهمة» عند فشلها، فلا تُعاد عليها قواعد النص/الصور،
        لكن تبقى قواعد الامتداد والسقف والفيديو/الصوت سارية.
        """
        retry_path = getattr(self.args, "retry_failed", None) or "tg_wave_retry.jsonl"
        results_path = (
            getattr(self.args, "retry_results", None) or "tg_wave_retry_results.jsonl"
        )
        entries = load_retry_entries(retry_path)
        done = load_retry_done(results_path)
        todo = [e for e in entries if (e["source"], e["msg_id"]) not in done]
        log.info(
            "إعادة المحاولة: %s إدخالاً فريداً في %s، %s منجز سابقاً، %s للتجربة الآن",
            len(entries),
            retry_path,
            len(entries) - len(todo),
            len(todo),
        )
        counts = {"sent": 0, "duplicate": 0, "still_failed": 0, "not_kept": 0}
        entities = {}
        for entry in todo:
            if self.stop:
                break
            source, msg_id = entry["source"], entry["msg_id"]
            result = {"source": source, "msg_id": msg_id, "title": entry.get("title")}
            try:
                if source not in entities:
                    ent, err = await self.resolve_source(SourceSpec(source))
                    if ent is None:
                        raise RuntimeError(err or "تعذر حل المصدر")
                    entities[source] = ent
                found = await self.client.get_messages(entities[source], ids=[msg_id])
                msg = found[0] if found else None
                if msg is None:
                    raise RuntimeError("الرسالة غير موجودة في المصدر")
                verdict = classify_message(msg, include_images=True, min_text_chars=0)
                if not verdict["keep"]:
                    result.update(status="not_kept", reason=verdict["reason"])
                    counts["not_kept"] += 1
                else:
                    keys = doc_dedup_keys(msg)
                    first_seen = self.seen.find(keys) if keys else None
                    if first_seen:
                        result.update(status="duplicate", first_seen=first_seen)
                        counts["duplicate"] += 1
                    elif self.args.dry_run:
                        result.update(status="would_retry")
                    else:
                        await self.send_one(msg)
                        if keys:
                            self.seen.add(keys, f"{source}#{msg_id}")
                        result.update(status="sent")
                        counts["sent"] += 1
                        if self.args.delay:
                            await asyncio.sleep(self.args.delay)
            except StopRun:
                raise
            except Exception as exc:  # noqa: BLE001 - فشل رسالة لا يوقف الباقي
                result.update(
                    status="still_failed", error=f"{type(exc).__name__}: {exc}"
                )
                counts["still_failed"] += 1
                log.warning("إعادة المحاولة فشلت مجدداً %s#%s: %s", source, msg_id, exc)
            if not self.args.dry_run:
                append_jsonl(results_path, result)
            log.info("إعادة محاولة %s#%s: %s", source, msg_id, result["status"])
        log.info("انتهت إعادة المحاولة: %s", counts)
        return 0

    # ── معالجة مصدر واحد ──

    async def run_source(self, spec, entity, state):
        budget_deadline = None
        if self.args.source_budget_min:
            budget_deadline = time.monotonic() + self.args.source_budget_min * 60
        only_exts = parse_only_exts(getattr(self.args, "only_exts", None))
        saved_state = (
            {k: state.get(k) for k in ("status", "paused_reason", "finished_at")}
            if only_exts
            else None
        )
        if not only_exts:
            state["status"] = "in_progress"
            state["paused_reason"] = None
        if not state.get("started_at"):
            state["started_at"] = now_iso()
        sent_start = state.get("sent", 0)
        consecutive_errors = 0
        min_dt = None
        if self.args.from_date:
            try:
                min_dt = datetime.fromisoformat(self.args.from_date).replace(
                    tzinfo=timezone.utc
                )
            except ValueError:
                log.warning(
                    "تجاهل --from-date: صيغة غير صحيحة (%s)", self.args.from_date
                )

        async for msg in self.client.iter_messages(
            entity,
            # إعادة مسح امتدادات محددة تبدأ من أول المصدر لالتقاط ما استُبعد
            # قبل إضافتها لقائمة المسموح، دون المساس بنقطة حفظ التشغيل الرئيسي
            min_id=0 if only_exts else (state.get("last_msg_id", 0) or 0),
            reverse=True,
            wait_time=self.args.iter_wait,
        ):
            if self.stop:
                log.info("إيقاف مطلوب — حفظ التقدم قبل الخروج")
                break
            if (
                getattr(self, "deadline", None) is not None
                and time.monotonic() > self.deadline
            ):
                log.info(
                    "بلغ الحد الزمني الإجمالي (%s د) — حفظ التقدم وخروج نظيف",
                    self.args.max_minutes,
                )
                self.stop = True
                break
            if only_exts and doc_ext(msg) not in only_exts:
                if budget_deadline is not None and time.monotonic() > budget_deadline:
                    log.info("انتقال إلى المصدر التالي: انتهت ميزانية وقت %s", spec.raw)
                    break
                continue
            if min_dt is not None and getattr(msg, "date", None) and msg.date < min_dt:
                if not only_exts:
                    state["last_msg_id"] = msg.id
                    self.progress._dirty = True
                continue
            if not only_exts:
                state["last_msg_id"] = msg.id
            self.progress.bump(state, "scanned")
            verdict = classify_message(
                msg, self.args.include_images, self.args.min_text_chars
            )
            dedup_keys = doc_dedup_keys(msg) if verdict["keep"] else []
            first_seen = self.seen.find(dedup_keys) if dedup_keys else None
            if verdict["keep"] and first_seen:
                self.progress.bump(state, "skipped", "مكرر (نُسخ من مصدر آخر)")
                log.info("تخطي مكرر #%s — سبق نسخه من %s", msg.id, first_seen)
            elif verdict["keep"]:
                self.progress.bump(state, "kept", verdict["reason"])
                if self.args.dry_run and dedup_keys:
                    self.seen.add(
                        dedup_keys, f"{state.get('title') or spec.raw}#{msg.id}"
                    )
                if not self.args.dry_run:
                    try:
                        ok = await self.send_one(msg)
                        if ok:
                            self.progress.bump(state, "sent")
                            if dedup_keys:
                                self.seen.add(
                                    dedup_keys,
                                    f"{state.get('title') or spec.raw}#{msg.id}",
                                )
                            consecutive_errors = 0
                            if self.args.delay:
                                await asyncio.sleep(self.args.delay)
                    except StopRun:
                        self.progress.bump(state, "errors")
                        state["error"] = "لا صلاحية كتابة في القناة الهدف"
                        raise
                    except errors.ChatForwardsRestrictedError:
                        self.progress.bump(state, "skipped", "محتوى محمي يمنع النقل")
                        consecutive_errors = 0
                    except errors.RPCError as exc:
                        self.progress.bump(state, "errors")
                        state["error"] = f"{type(exc).__name__}: {exc}"
                        consecutive_errors += 1
                        append_jsonl(
                            "tg_wave_retry.jsonl",
                            {
                                "source": spec.raw,
                                "title": state.get("title"),
                                "msg_id": msg.id,
                                "error": f"{type(exc).__name__}: {exc}",
                            },
                        )
                        log.warning(
                            "خطأ RPC في مصدر %s رسالة #%s: %s",
                            state.get("title") or spec.raw,
                            msg.id,
                            exc,
                        )
                        if consecutive_errors >= self.args.max_consecutive_errors:
                            state["paused_reason"] = (
                                f"توقف مؤقت بعد {consecutive_errors} خطأ متتالياً — استئناف لاحق"
                            )
                            log.warning(
                                "استبعاد مؤقت للمصدر %s بسبب تكرار الأخطاء", spec.raw
                            )
                            break
                    except (
                        Exception
                    ) as exc:  # noqa: BLE001 - رسالة واحدة لا تُسقط الموجة
                        # أخطاء غير RPC من التنزيل/الرفع (شبكة، قرص،
                        # download_media بلا نتيجة...) كانت تنهي التشغيل كله
                        # بـexit 1. تُسجَّل وتُعدّ وتستمر الموجة.
                        self.progress.bump(state, "errors")
                        state["error"] = f"{type(exc).__name__}: {exc}"
                        consecutive_errors += 1
                        append_jsonl(
                            "tg_wave_retry.jsonl",
                            {
                                "source": spec.raw,
                                "title": state.get("title"),
                                "msg_id": msg.id,
                                "error": f"{type(exc).__name__}: {exc}",
                            },
                        )
                        log.warning(
                            "خطأ غير RPC في مصدر %s رسالة #%s: %s: %s",
                            state.get("title") or spec.raw,
                            msg.id,
                            type(exc).__name__,
                            exc,
                        )
                        if consecutive_errors >= self.args.max_consecutive_errors:
                            state["paused_reason"] = (
                                f"توقف مؤقت بعد {consecutive_errors} خطأ متتالياً — استئناف لاحق"
                            )
                            break
            else:
                self.progress.bump(state, "skipped", verdict["reason"])

            if budget_deadline is not None and time.monotonic() > budget_deadline:
                state["paused_reason"] = (
                    f"استُهلكت ميزانية الوقت لهذا المصدر ({self.args.source_budget_min} د) — يُستأنف لاحقاً"
                )
                log.info("انتقال إلى المصدر التالي: انتهت ميزانية وقت %s", spec.raw)
                break
            if (
                self.args.max_per_source
                and state.get("sent", 0) - sent_start >= self.args.max_per_source
            ):
                state["paused_reason"] = (
                    f"بلغ حد الرسائل لهذا المصدر ({self.args.max_per_source}) — يُستأنف لاحقاً"
                )
                break
            self.progress.flush()

        if only_exts:
            state.update(saved_state)  # إعادة المسح لا تغيّر حالة المصدر ولا نقطة حفظه
        elif state.get("paused_reason"):
            state["status"] = "in_progress"
        elif self.stop:
            state["status"] = "in_progress"
        else:
            state["status"] = "done"
            state["finished_at"] = now_iso()
        self.progress.flush(force=True)

    # ── التشغيل الكامل ──

    async def run(self, specs):
        self.deadline = (
            (time.monotonic() + self.args.max_minutes * 60)
            if getattr(self.args, "max_minutes", 0)
            else None
        )
        self.target = await self.resolve_target(self.args.target)
        self.progress.data["target"] = self.args.target
        if getattr(self.args, "seed_seen", False):
            seeded = 0
            try:
                async for tmsg in self.client.iter_messages(self.target):
                    keys = doc_dedup_keys(tmsg)
                    if keys and not self.seen.find(keys):
                        self.seen.add(keys, f"DrMalekDrive#{tmsg.id}")
                        seeded += 1
            except Exception as exc:  # noqa: BLE001 - البذر تحسين لا شرط
                log.warning(
                    "تعذر إكمال بذر فهرس التكرار (%s: %s) — المتابعة بالفهرس المحفوظ",
                    type(exc).__name__,
                    exc,
                )
            log.info(
                "بُذر فهرس التكرار من القناة الهدف: %s ملفاً موجوداً أصلاً", seeded
            )
        me = await self.client.get_me()
        log.info(
            "الحساب: %s (المعرّف %s) — الهدف: %s [%s]",
            (getattr(me, "first_name", "") or "")
            + (" " + (me.last_name or "") if getattr(me, "last_name", None) else ""),
            getattr(me, "id", "?"),
            self.target.title if hasattr(self.target, "title") else self.args.target,
            self.target_kind,
        )

        if getattr(self.args, "retry_failed", None):
            return await self.retry_failed()

        resolved = []
        for spec in specs:
            if self.stop:
                break
            try:
                ent, err = await self.resolve_source(spec)
            except (errors.ChannelPrivateError, errors.ChannelInvalidError):
                ent, err = None, "قناة/مجموعة خاصة غير متاحة لهذا الحساب"
            except errors.UsernameNotOccupiedError:
                ent, err = None, "المعرف غير موجود"
            except (errors.InviteHashExpiredError, errors.InviteHashInvalidError):
                ent, err = None, "رابط الدعوة منتهٍ أو غير صالح"
            except errors.UserAlreadyParticipantError:
                ent, err = (
                    None,
                    "الحساب عضو أصلاً — أعد المحاولة بعد تحديث الكاش أو استخدم المعرف الرقمي",
                )
            except errors.RPCError as exc:
                ent, err = None, f"{type(exc).__name__}: {exc}"
            if ent is None:
                st = self.progress.ensure(spec)
                st["status"] = "failed" if "رابط دعوة" not in (err or "") else "skipped"
                st["error"] = err
                log.warning("تعذر حل المصدر %s: %s", spec.raw, err)
                self.progress.flush()
                continue
            kind, _ = self.kind_of(ent)
            if kind == "مستخدم" and not self.args.allow_users:
                st = self.progress.ensure(
                    spec, title=getattr(ent, "first_name", None), kind=kind
                )
                st["status"] = "skipped"
                st["error"] = (
                    "محادثة مستخدم فردي — مستبعدة افتراضياً (--allow-users لتضمينها)"
                )
                self.progress.flush()
                continue
            title = (
                getattr(ent, "title", None)
                or getattr(ent, "username", None)
                or spec.raw
            )
            self.progress.ensure(spec, title=title, kind=kind)
            resolved.append((spec, ent, None))
            log.info("حُلّ المصدر: %s → %s [%s]", spec.raw, title, kind)
            self.progress.flush()

        queue = self.plan_queue(resolved)
        log.info(
            "طابور الموجة: %d مصدراً (القنوات أولاً، مجموعات النقاش آخراً)", len(queue)
        )

        for spec, ent, _err in queue:
            if self.stop:
                break
            state = self.progress.ensure(spec)
            if state["status"] == "done" and self.args.no_recheck:
                continue
            log.info(
                "▶ بدء المصدر: %s [%s]",
                state.get("title") or spec.raw,
                state.get("kind"),
            )
            try:
                await self.run_source(spec, ent, state)
            except StopRun as exc:
                log.error("توقف كامل: %s", exc)
                self.progress.flush(force=True)
                return 2
            except Exception as exc:  # noqa: BLE001 - مصدر واحد لا يُسقط الموجة
                # مثال: خطأ أثناء iter_messages نفسه خارج معالجة الرسائل.
                log.exception(
                    "خطأ غير متوقع في المصدر %s — حفظ وتجاوز إلى التالي: %s",
                    state.get("title") or spec.raw,
                    exc,
                )
                state["status"] = "in_progress"
                state["paused_reason"] = (
                    f"خطأ غير متوقع {type(exc).__name__}: {exc} — يُستأنف لاحقاً"
                )
                state["error"] = f"{type(exc).__name__}: {exc}"
                self.progress.flush(force=True)
            st = self.progress.data["sources"][spec.raw]
            log.info(
                "✔ انتهى المصدر %s: الحالة=%s فحص=%s مهم=%s نُسخ=%s استبعد=%s أخطاء=%s",
                st.get("title") or spec.raw,
                st["status"],
                st.get("scanned", 0),
                st.get("kept", 0),
                st.get("sent", 0),
                st.get("skipped", 0),
                st.get("errors", 0),
            )
        return 0


# ─────────────────────────────────────────────────────────────────────────────
# نبض المراقبة والإشارات
# ─────────────────────────────────────────────────────────────────────────────


async def heartbeat_loop(engine, interval):
    started = time.monotonic()
    while not engine.stop:
        await asyncio.sleep(interval)
        engine.progress.data["heartbeat_at"] = now_iso()
        engine.progress.flush(force=True)
        t = engine.progress.data["totals"]
        rate = t.get("scanned", 0) / max(1e-9, (time.monotonic() - started) / 60.0)
        log.info(
            "نبض: فحص=%s مهم=%s نُسخ=%s استبعد=%s أخطاء=%s (%.0f رسالة/دقيقة)",
            t.get("scanned", 0),
            t.get("kept", 0),
            t.get("sent", 0),
            t.get("skipped", 0),
            t.get("errors", 0),
            rate,
        )


def install_signal_handlers(engine):
    def handler(signum, _frame):
        engine.stop = True
        log.info("استُلمت إشارة %s — إيقاف نظيف بعد الرسالة الحالية", signum)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            pass
    if hasattr(signal, "SIGPIPE"):
        try:
            signal.signal(signal.SIGPIPE, signal.SIG_IGN)
        except (ValueError, OSError):
            pass


# ─────────────────────────────────────────────────────────────────────────────
# الأوامر
# ─────────────────────────────────────────────────────────────────────────────


def build_client(args):
    api_id = (
        args.api_id or os.environ.get("TG_API_ID") or os.environ.get("TELEGRAM_API_ID")
    )
    api_hash = (
        args.api_hash
        or os.environ.get("TG_API_HASH")
        or os.environ.get("TELEGRAM_API_HASH")
    )
    if not api_id or not api_hash:
        print(
            "خطأ: يحتاج المحرك TG_API_ID وTG_API_HASH (متغيرات البيئة أو --api-id/--api-hash).\n"
            "يؤخذان من my.telegram.org > API development tools. لا تلصقهما في أي محادثة.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    proxy = None
    if args.proxy:
        proxy = parse_proxy(args.proxy)
    session = args.session
    env_session = os.environ.get("TELEGRAM_SESSION")
    if env_session:
        from telethon.sessions import StringSession

        session = StringSession(env_session)
    return (
        TelegramClient(
            session,
            int(api_id),
            api_hash,
            connection_retries=args.conn_retries,
            retry_delay=args.retry_delay,
            request_retries=3,
            timeout=args.timeout,
            auto_reconnect=True,
            flood_sleep_threshold=args.flood_sleep_threshold,
            proxy=proxy,
        ),
        api_id,
        api_hash,
    )


def parse_proxy(url):
    """socks5://[user:pass@]host:port أو http://... — يتطلب pysocks."""
    m = re.fullmatch(
        r"(socks5|socks4|http)://(?:([^:@]+)(?::([^@]+))?@)?([^:]+):(\d+)", url
    )
    if not m:
        raise SystemExit(
            "خطأ: صيغة --proxy غير صحيحة (مثال: socks5://user:pass@host:port)"
        )
    scheme, user, pwd, host, port = m.groups()
    try:
        import socks  # noqa: F401
    except ImportError:
        raise SystemExit(
            "خطأ: بروكسي SOCKS/HTTP يتطلب حزمة pysocks: pip install pysocks"
        )
    kind = {"socks5": socks.SOCKS5, "socks4": socks.SOCKS4, "http": socks.HTTP}[scheme]
    return (kind, host, int(port), True, user, pwd)


def setup_logging(args):
    handlers = [logging.StreamHandler(sys.stderr)]
    if args.log:
        handlers.append(logging.FileHandler(args.log, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )
    logging.getLogger("telethon").setLevel(logging.INFO)


async def cmd_login(args):
    client, _api_id, _api_hash = build_client(args)
    await client.connect()
    if not await client.is_user_authorized():
        await client.start()  # يطلب الرقم والرمز وكلمة 2FA تفاعلياً في الطرفية فقط
    me = await client.get_me()
    name = " ".join(
        x
        for x in [getattr(me, "first_name", None), getattr(me, "last_name", None)]
        if x
    )
    log.info(
        "تم تسجيل الدخول: %s (@%s)", name, getattr(me, "username", None) or "بلا معرف"
    )
    log.info(
        "الجلسة محفوظة محلياً في: %s — لا تنسخها ولا ترفعها إلى أي مكان", args.session
    )
    await client.disconnect()


async def cmd_run(args):
    specs, errors = ([], [])
    if args.sources:
        specs, errors = parse_sources(args.sources)
    if errors:
        for e in errors:
            log.warning("سطر مصادر مرفوض: %s", e)
    if not specs and not getattr(args, "retry_failed", None):
        print(f"خطأ: لا مصادر صالحة في {args.sources}", file=sys.stderr)
        raise SystemExit(2)
    client, _api_id, _api_hash = build_client(args)
    progress = ProgressStore(args.progress, dry_run=args.dry_run)
    engine = WaveEngine(client, args, progress)
    install_signal_handlers(engine)
    hb_task = None
    try:
        await client.connect()
        if not await client.is_user_authorized():
            print(
                "الجلسة غير مصرحة — شغّل --login أولاً (أو الجلسة أُلغيت من تيليجرام).",
                file=sys.stderr,
            )
            raise SystemExit(2)
        hb_task = asyncio.create_task(heartbeat_loop(engine, args.heartbeat))
        code = await engine.run(specs)
        return code
    finally:
        engine.stop = True
        if hb_task:
            hb_task.cancel()
        progress.flush(force=True)
        if not args.dry_run:
            log.info("حُفظ التقدم في %s", args.progress)
        await client.disconnect()


def cmd_status(args):
    progress = ProgressStore(args.progress, dry_run=True)
    if not progress.data["sources"]:
        print("لا توجد بيانات تقدم بعد في", args.progress)
        return
    print("الهدف:", progress.data.get("target"))
    print(
        "آخر تحديث:",
        progress.data.get("updated_at"),
        "| آخر نبض:",
        progress.data.get("heartbeat_at"),
    )
    for line in progress.summary_lines():
        print(line)
    rows = sorted(
        progress.data["sources"].items(),
        key=lambda kv: {
            "in_progress": 0,
            "pending": 1,
            "done": 2,
            "failed": 3,
            "skipped": 4,
        }.get(kv[1]["status"], 5),
    )
    print(f"{'الحالة':<12} {'نُسخ':>6} {'مهم':>6} {'فحص':>7}  المصدر")
    for raw, st in rows[:40]:
        print(
            f"{st['status']:<12} {st.get('sent', 0):>6} {st.get('kept', 0):>6} "
            f"{st.get('scanned', 0):>7}  {st.get('title') or raw}"
        )
    if len(rows) > 40:
        print(f"... و{len(rows) - 40} مصدراً آخر (التفاصيل في {args.progress})")


def build_parser():
    p = argparse.ArgumentParser(
        prog="tg_wave.py",
        description="محرك نسخ محتوى قنوات تيليجرام (نصوص وكتب وملفات بلا فيديو/صوتيات) إلى قناة خاصة، قابل للاستئناف.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"tg_wave {VERSION}")
    p.add_argument(
        "--sources", help="ملف المصادر: سطر لكل قناة/مجموعة (@معرف أو رابط أو -100معرف)"
    )
    p.add_argument(
        "--target",
        help="القناة الهدف: المعرّف الرقمي -100… (مثل DrMalekDrive بعد صارت خاصة)",
    )
    p.add_argument(
        "--login",
        action="store_true",
        help="تسجيل دخول تفاعلي واحد ثم خروج (في الطرفية، لا في محادثة)",
    )
    p.add_argument("--status", action="store_true", help="عرض ملخص التقدم ثم خروج")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="فحص وتصنيف بلا إرسال (لا يعدّل ملف التقدم)",
    )
    p.add_argument(
        "--session",
        default="drmalek_drive.session",
        help="ملف الجلسة المحلي (افتراضي: drmalek_drive.session)",
    )
    p.add_argument("--api-id", default=None, help=argparse.SUPPRESS)
    p.add_argument("--api-hash", default=None, help=argparse.SUPPRESS)
    p.add_argument(
        "--proxy",
        default=None,
        help="بروكسي اختياري socks5://user:pass@host:port أو http://…",
    )
    p.add_argument(
        "--mode",
        choices=["copy", "forward"],
        default="copy",
        help="copy=إعادة إرسال بلا ترويسة التوجيه (افتراضي)، forward=توجيه يُظهر المصدر",
    )
    p.add_argument(
        "--include-images",
        action="store_true",
        help="تضمين الصور (افتراضياً مستبعدة لأن الطلب نصوص/كتب/ملفات بلا فيديو وصوتيات)",
    )
    p.add_argument(
        "--allow-users",
        action="store_true",
        help="تضمين محادثات الأفراد (مستبعدة افتراضياً)",
    )
    p.add_argument(
        "--join-via-links",
        action="store_true",
        help="الانضمام تلقائياً عبر روابط الدعوة الخاصة الموجودة في ملف المصادر",
    )
    p.add_argument(
        "--min-text-chars",
        type=int,
        default=15,
        help="أقل طول لنص بلا رابط حتى يعد مهماً (افتراضي 15)",
    )
    p.add_argument(
        "--from-date", default=None, help="تجاهل الرسائل الأقدم من تاريخ YYYY-MM-DD"
    )
    p.add_argument(
        "--max-per-source",
        type=int,
        default=0,
        help="حد رسائل مهمة لكل مصدر في الدورة (0 = بلا حد)",
    )
    p.add_argument(
        "--max-minutes",
        type=int,
        default=0,
        help="حد زمني إجمالي للتشغيل بالدقائق (0=بلا حد) — خروج نظيف وحفظ قبل مهلة GitHub Actions",
    )
    p.add_argument(
        "--source-budget-min",
        type=int,
        default=10,
        help="ميزانية دقائق لكل مصدر في الدورة ثم الانتقال لغيره (0 = بلا ميزانية)",
    )
    p.add_argument(
        "--max-consecutive-errors",
        type=int,
        default=15,
        help="توقف مؤقت عن المصدر بعد هذا العدد من الأخطاء المتتالية",
    )
    p.add_argument(
        "--order",
        choices=["kind", "file"],
        default="kind",
        help="ترتيب الطابور: kind=قنوات ثم مجموعات ثم نقاشات ضخمة (افتراضي) أو file=ترتيب الملف",
    )
    p.add_argument(
        "--no-recheck",
        action="store_true",
        help="تجاهل المصادر المكتملة سابقاً (استئناف سريع بلا بحث عن رسائل جديدة)",
    )
    p.add_argument(
        "--delay", type=float, default=1.2, help="مهلة ثوان بين الرسائل المرسلة"
    )
    p.add_argument(
        "--iter-wait", type=float, default=0.2, help="مهلة بين دفعات جلب التاريخ"
    )
    p.add_argument(
        "--heartbeat", type=int, default=60, help="فاصل النبض بالثوان (افتراضي 60)"
    )
    p.add_argument("--conn-retries", type=int, default=5, help="محاولات إعادة الاتصال")
    p.add_argument(
        "--retry-delay", type=int, default=3, help="مهلة بين محاولات الاتصال"
    )
    p.add_argument("--timeout", type=int, default=15, help="مهلة الشبكة بالثوان")
    p.add_argument(
        "--flood-sleep-threshold",
        type=int,
        default=120,
        help="انتظار تلقائي صامت حتى هذا العدد من ثوان FloodWait",
    )
    p.add_argument(
        "--progress",
        default="tg_wave_progress.json",
        help="ملف التقدم (افتراضي tg_wave_progress.json)",
    )
    p.add_argument(
        "--seen",
        default="tg_wave_seen.json",
        help="فهرس إزالة التكرار عبر المصادر (افتراضي tg_wave_seen.json)",
    )
    p.add_argument(
        "--seed-seen",
        action="store_true",
        help="بذر فهرس التكرار من ملفات القناة الهدف قبل البدء (يمنع نسخ ما هو موجود أصلاً)",
    )
    p.add_argument(
        "--log", default="tg_wave.log", help="ملف السجل (افتراضي tg_wave.log)"
    )
    p.add_argument(
        "--retry-failed",
        nargs="?",
        const="tg_wave_retry.jsonl",
        default=None,
        metavar="FILE",
        help="إعادة محاولة الرسائل الفاشلة من سجل JSONL (افتراضي tg_wave_retry.jsonl) ثم خروج؛ لا يحتاج --sources",
    )
    p.add_argument(
        "--retry-results",
        default="tg_wave_retry_results.jsonl",
        help="ملف نتائج إعادة المحاولة (افتراضي tg_wave_retry_results.jsonl)",
    )
    p.add_argument(
        "--only-exts",
        default=None,
        metavar="EXTS",
        help="إعادة مسح المصادر من أولها لامتدادات محددة فقط مثل mdx,mdd، دون المساس بنقطة الحفظ أو حالة المصدر",
    )
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    setup_logging(args)
    if args.status:
        cmd_status(args)
        return 0
    if args.login:
        return asyncio.run(cmd_login(args))
    if not args.target or (not args.sources and not args.retry_failed):
        print(
            "خطأ: --target مطلوب، و--sources مطلوب إلا مع --retry-failed (أو استخدم --login / --status)",
            file=sys.stderr,
        )
        return 2
    return asyncio.run(cmd_run(args))


if __name__ == "__main__":
    sys.exit(main())
