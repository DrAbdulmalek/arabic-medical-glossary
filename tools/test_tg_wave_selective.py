#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات بلا اتصال لمحرك tg_wave_selective (نسخة d329381 — إزالة التكرار + --seed-seen).

المصدر: مجموعة qwen (21 اختباراً) مكيّفة على محرك النسخ الانتقائي، مع
إضافة اختبارات إزالة التكرار عبر المصادر والبذر من القناة الهدف.

الموضع: بجانب tg_wave_selective.py في tools/ — التشغيل:
  PYTHONPATH=. python3 tools/test_tg_wave_selective.py
"""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from telethon.tl.types import (  # noqa: E402
    Channel,
    Chat,
    PeerChannel,
    PeerChat,
    Message,
    MessageService,
    MessageActionChannelCreate,
    MessageMediaDocument,
    MessageMediaPhoto,
    MessageMediaWebPage,
    MessageMediaDice,
    Document,
    DocumentAttributeAnimated,
    DocumentAttributeAudio,
    DocumentAttributeSticker,
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    InputStickerSetEmpty,
)
from telethon import errors  # noqa: E402

import tg_wave_selective as tg_wave  # noqa: E402

DT = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)


def mkdoc(mime, attrs, size=1234, doc_id=1):
    return Document(
        id=doc_id,
        access_hash=2,
        file_reference=b"ref",
        date=DT,
        mime_type=mime,
        size=size,
        thumbs=None,
        video_thumbs=None,
        dc_id=2,
        attributes=attrs,
    )


def mmsg(mid, text="", media=None):
    return Message(id=mid, peer_id=PeerChannel(10), date=DT, message=text, media=media)


def docmsg(mid, fname, mime="application/pdf", size=1234, doc_id=1):
    return mmsg(
        mid,
        "",
        MessageMediaDocument(
            document=mkdoc(
                mime,
                [DocumentAttributeFilename(file_name=fname)],
                size=size,
                doc_id=doc_id,
            )
        ),
    )


class OnceFlood:
    """استثناء يُرفع مرة واحدة ثم ينجح الإرسال (محاكاة FloodWait)."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.raised = False

    def pop(self):
        if self.raised:
            return None
        self.raised = True
        return errors.FloodWaitError(request=None, capture=self.seconds)


class FakeClient:
    """عميل زائف يكفي لتشغيل منطق المحرك كاملاً دون شبكة."""

    def __init__(self):
        self.entities = {}
        self.chats = {}
        self.sent = []
        self.fwd = []
        self.fail_map = {}
        self._dl_size = {}

    def add(self, key, entity, messages):
        self.entities[self._key(key)] = entity
        self.chats[self._key(entity)] = messages

    def _key(self, key):
        if isinstance(key, PeerChannel):
            return f"c{key.channel_id}"
        if isinstance(key, PeerChat):
            return f"g{key.chat_id}"
        if isinstance(key, Channel):
            return f"c{key.id}"
        if isinstance(key, Chat):
            return f"g{key.id}"
        if isinstance(key, int):
            return f"i{key}"
        if isinstance(key, str) and key.lstrip("-").isdigit():
            return f"i{int(key)}"
        return str(key)

    async def get_entity(self, key):
        return self.entities[self._key(key)]

    async def get_me(self):
        return SimpleNamespace(
            id=1, first_name="مالك", last_name=None, username="owner"
        )

    async def iter_messages(
        self, entity, min_id=0, reverse=False, wait_time=None, limit=None
    ):
        for m in self.chats[self._key(entity)]:
            if m.id > min_id:
                yield m

    async def send_message(self, target, message):
        entry = self.fail_map.get(message.id)
        if entry is not None:
            exc = entry.pop() if hasattr(entry, "pop") else entry
            if exc is not None:
                raise exc
        self.sent.append(message.id)
        # verify_sent يقرأ .message و.media من الناتج
        return SimpleNamespace(
            message=getattr(message, "message", "") or "",
            media=getattr(message, "media", None),
        )

    async def download_media(self, msg, file=None):
        # محاكاة التنزيل الحقيقي في ac9645e: ملف وهمي في مجلد التمرير
        path = Path(file) / f"dl_{msg.id}.bin"
        path.write_bytes(b"media")
        self._dl_size[msg.id] = getattr(getattr(msg, "media", None), "document", None)
        self._dl_size[msg.id] = getattr(self._dl_size[msg.id], "size", None)
        return str(path)

    async def send_file(self, target, path, caption=None):
        mid = int(Path(path).stem.split("_")[-1])
        entry = self.fail_map.get(mid)
        if entry is not None:
            exc = entry.pop() if hasattr(entry, "pop") else entry
            if exc is not None:
                raise exc
        self.sent.append(mid)
        size = self._dl_size.pop(mid, None)
        media = SimpleNamespace(document=SimpleNamespace(size=size)) if size else None
        return SimpleNamespace(message=caption or "", media=media)

    async def forward_messages(self, target, ids, from_peer=None):
        self.fwd.extend(list(ids))
        return True

    async def get_messages(self, entity, ids=None):
        for msgs in self.chats.values():
            for m in msgs:
                if m.id == ids:
                    return [m]
        return [None]


def make_args(**over):
    base = dict(
        mode="copy",
        include_images=False,
        min_text_chars=15,
        delay=0,
        iter_wait=0,
        source_budget_min=0,
        max_per_source=0,
        max_consecutive_errors=15,
        from_date=None,
        dry_run=False,
        target="-100999",
        order="kind",
        allow_users=False,
        join_via_links=False,
        no_recheck=False,
        seen="tg_wave_seen.json",
        seed_seen=False,
        max_minutes=0,
        only_exts=None,
        retry_failed=None,
    )
    base.update(over)
    return SimpleNamespace(**base)


def channel(mid, title, broadcast=True, megagroup=False):
    return Channel(
        id=mid,
        title=title,
        photo=None,
        date=DT,
        broadcast=broadcast,
        megagroup=megagroup,
    )


def run_engine(client, specs, progress_path, seen_path=None, **over):
    progress = tg_wave.ProgressStore(progress_path, dry_run=over.get("dry_run", False))
    engine = tg_wave.WaveEngine(client, make_args(**over), progress)
    engine.seen = tg_wave.SeenIndex(
        seen_path or str(Path(progress_path).parent / "seen.json"),
        dry_run=over.get("dry_run", False),
    )
    return asyncio.run(engine.run(specs)), progress, engine


class TestClassify(unittest.TestCase):
    def test_pdf_document_kept(self):
        v = tg_wave.classify_message(docmsg(1, "book.pdf"))
        self.assertTrue(v["keep"])
        self.assertEqual(v["category"], "document")

    def test_epub_zip_docx_kept(self):
        for fname, mime in (
            ("b.epub", "application/epub+zip"),
            ("a.zip", "application/zip"),
            (
                "d.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
        ):
            self.assertTrue(
                tg_wave.classify_message(docmsg(1, fname, mime))["keep"], fname
            )

    def test_no_extension_document_excluded(self):
        # القاعدة الانتقائية: مستند بلا اسم/امتداد يُستبعد صراحةً (قرار معلن)
        msg = mmsg(1, "", MessageMediaDocument(document=mkdoc("application/pdf", [])))
        v = tg_wave.classify_message(msg)
        self.assertFalse(v["keep"])
        self.assertIn("امتداد مستبعد", v["reason"])

    def test_apk_excluded_mdx_now_allowed_cap(self):
        # قرار 2026-12-18 (ac9645e): mdx/mdd أُضيفت للمسموح بعد مواجهة الترحيل؛
        # apk ما زال مستبعداً، والسقف صار 2GB
        apk = tg_wave.classify_message(
            docmsg(1, "app.apk", "application/vnd.android.package-archive")
        )
        mdx = tg_wave.classify_message(
            docmsg(2, "dict.mdx", "application/octet-stream")
        )
        mdd = tg_wave.classify_message(
            docmsg(3, "dict.mdd", "application/octet-stream")
        )
        big = tg_wave.classify_message(
            docmsg(
                4,
                "huge.rar",
                "application/x-rar-compressed",
                size=tg_wave.MAX_FILE_BYTES + 1,
            )
        )
        self.assertFalse(apk["keep"])
        self.assertIn("apk", apk["reason"])
        self.assertTrue(mdx["keep"])
        self.assertTrue(mdd["keep"])
        self.assertFalse(big["keep"])
        self.assertIn("أكبر من السقف", big["reason"])

    def test_video_skipped(self):
        msg = mmsg(
            1,
            "",
            MessageMediaDocument(
                document=mkdoc(
                    "video/mp4",
                    [
                        DocumentAttributeVideo(duration=60, w=640, h=480),
                        DocumentAttributeFilename(file_name="clip.mp4"),
                    ],
                )
            ),
        )
        v = tg_wave.classify_message(msg)
        self.assertFalse(v["keep"])
        self.assertEqual(v["reason"], "فيديو")

    def test_round_video_skipped_without_MessageMediaRound(self):
        self.assertFalse(
            hasattr(
                __import__("telethon.tl.types", fromlist=["x"]), "MessageMediaRound"
            )
        )
        msg = mmsg(
            1,
            "",
            MessageMediaDocument(
                document=mkdoc(
                    "video/mp4",
                    [
                        DocumentAttributeVideo(
                            duration=30, w=240, h=240, round_message=True
                        )
                    ],
                )
            ),
        )
        self.assertEqual(tg_wave.classify_message(msg)["reason"], "فيديو دائري")

    def test_audio_and_voice_skipped(self):
        audio = mmsg(
            1,
            "",
            MessageMediaDocument(
                document=mkdoc(
                    "audio/mpeg", [DocumentAttributeAudio(duration=100, voice=False)]
                )
            ),
        )
        voice = mmsg(
            2,
            "",
            MessageMediaDocument(
                document=mkdoc(
                    "audio/ogg", [DocumentAttributeAudio(duration=100, voice=True)]
                )
            ),
        )
        self.assertEqual(tg_wave.classify_message(audio)["reason"], "ملف صوتي")
        self.assertEqual(tg_wave.classify_message(voice)["reason"], "رسالة صوتية")

    def test_photo_default_skip_and_flag_include(self):
        msg = mmsg(1, "شرح", MessageMediaPhoto())
        self.assertFalse(tg_wave.classify_message(msg)["keep"])
        self.assertTrue(tg_wave.classify_message(msg, include_images=True)["keep"])

    def test_sticker_and_gif_skipped(self):
        sticker = mmsg(
            1,
            "",
            MessageMediaDocument(
                document=mkdoc(
                    "image/webp",
                    [
                        DocumentAttributeSticker(
                            alt="s", stickerset=InputStickerSetEmpty()
                        )
                    ],
                )
            ),
        )
        gif = mmsg(
            2,
            "",
            MessageMediaDocument(
                document=mkdoc("image/gif", [DocumentAttributeAnimated()])
            ),
        )
        self.assertEqual(tg_wave.classify_message(sticker)["reason"], "ملصق")
        self.assertEqual(tg_wave.classify_message(gif)["reason"], "صورة متحركة (GIF)")

    def test_text_rules(self):
        self.assertTrue(
            tg_wave.classify_message(mmsg(1, "هذا نص طويل كافٍ ليعد مهماً للفهرسة"))[
                "keep"
            ]
        )
        self.assertEqual(
            tg_wave.classify_message(mmsg(2, "شكرا"))["reason"], "نص قصير/غير مهم"
        )
        self.assertTrue(
            tg_wave.classify_message(mmsg(3, "رابط: https://example.com/x"))["keep"]
        )

    def test_webpage_and_service_and_other_media(self):
        wp = mmsg(
            1, "مقال مفيد يستحق الفهرسة في المكتبة", MessageMediaWebPage(webpage=None)
        )
        self.assertTrue(tg_wave.classify_message(wp)["keep"])
        svc = MessageService(
            id=2,
            peer_id=PeerChannel(10),
            date=DT,
            action=MessageActionChannelCreate(title="t"),
        )
        self.assertFalse(tg_wave.classify_message(svc)["keep"])
        dice = mmsg(3, "", MessageMediaDice(value=1, emoticon="🎲"))
        self.assertFalse(tg_wave.classify_message(dice)["keep"])


class TestDedupKeysAndSeen(unittest.TestCase):
    def test_doc_dedup_keys_id_and_normalized_name(self):
        k = tg_wave.doc_dedup_keys(
            docmsg(1, "Oxford_Advanced-Learner's 8.pdf", size=2048)
        )
        self.assertIn("id:1", k)
        self.assertIn("name:oxford advanced learner's 8.pdf|2048", k)

    def test_doc_dedup_keys_photo_empty(self):
        self.assertEqual(tg_wave.doc_dedup_keys(mmsg(1, "x", MessageMediaPhoto())), [])

    def test_seen_add_find_persist(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = str(Path(tmp) / "seen.json")
            idx = tg_wave.SeenIndex(p)
            idx.add(["id:9", "name:a.pdf|10"], "src#1")
            idx2 = tg_wave.SeenIndex(p)
            self.assertEqual(idx2.find(["id:9"]), "src#1")
            self.assertEqual(idx2.find(["name:a.pdf|10"]), "src#1")
            self.assertIsNone(idx2.find(["id:99"]))

    def test_seen_corrupt_file_starts_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "seen.json"
            p.write_text("{not json", encoding="utf-8")
            idx = tg_wave.SeenIndex(str(p))
            idx.add(["id:1"], "w#1")
            self.assertEqual(idx.find(["id:1"]), "w#1")

    def test_seen_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "seen.json"
            idx = tg_wave.SeenIndex(str(p), dry_run=True)
            idx.add(["id:1"], "w#1")
            self.assertFalse(p.exists())


class TestDedupEngine(unittest.TestCase):
    def test_same_document_two_sources_copied_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = FakeClient()
            c.add("-100999", channel(999, "DrMalekDrive"), [])
            c.add(
                "a1",
                channel(1, "قناة أولى"),
                [docmsg(1, "book.pdf", doc_id=7), mmsg(2, "نص أول طويل كفاية للفحص")],
            )
            c.add(
                "a2",
                channel(2, "قناة ثانية"),
                [docmsg(1, "book.pdf", doc_id=7), mmsg(2, "نص ثانٍ طويل كفاية للفحص")],
            )
            f = Path(tmp) / "s.txt"
            f.write_text("@a1\n@a2\n", encoding="utf-8")
            code, progress, _ = run_engine(
                c, tg_wave.parse_sources(f)[0], str(Path(tmp) / "p.json")
            )
            self.assertEqual(code, 0)
            # النصوص بلا مفاتيح dedup (تصميم موثق) — تُرسل من كل مصدر؛
            # المستند نفسه (doc_id=7) يُنسخ مرة واحدة فقط
            self.assertEqual(c.sent, [1, 2, 2])
            st2 = progress.data["sources"]["@a2"]
            self.assertEqual(st2["by_reason"].get("مكرر (نُسخ من مصدر آخر)"), 1)
            self.assertEqual(st2["sent"], 1)

    def test_same_file_name_size_reupload_skipped(self):
        # إعادة رفع بمعرّف مستند مختلف لكن الاسم والحجم متطابقان
        with tempfile.TemporaryDirectory() as tmp:
            c = FakeClient()
            c.add("-100999", channel(999, "DrMalekDrive"), [])
            c.add(
                "a1", channel(1, "أولى"), [docmsg(1, "ortho.pdf", doc_id=11, size=500)]
            )
            c.add(
                "a2", channel(2, "ثانية"), [docmsg(1, "ortho.pdf", doc_id=22, size=500)]
            )
            f = Path(tmp) / "s.txt"
            f.write_text("@a1\n@a2\n", encoding="utf-8")
            code, progress, _ = run_engine(
                c, tg_wave.parse_sources(f)[0], str(Path(tmp) / "p.json")
            )
            self.assertEqual(code, 0)
            self.assertEqual(c.sent, [1])
            st2 = progress.data["sources"]["@a2"]
            self.assertEqual(st2["by_reason"].get("مكرر (نُسخ من مصدر آخر)"), 1)

    def test_seed_seen_from_target_prevents_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = FakeClient()
            c.add(
                "-100999",
                channel(999, "DrMalekDrive"),
                [docmsg(50, "book.pdf", doc_id=7)],
            )
            c.add("a1", channel(1, "قناة مصدر"), [docmsg(1, "book.pdf", doc_id=7)])
            f = Path(tmp) / "s.txt"
            f.write_text("@a1\n", encoding="utf-8")
            code, progress, _ = run_engine(
                c,
                tg_wave.parse_sources(f)[0],
                str(Path(tmp) / "p.json"),
                seed_seen=True,
            )
            self.assertEqual(code, 0)
            self.assertEqual(c.sent, [])
            st = progress.data["sources"]["@a1"]
            self.assertEqual(st["by_reason"].get("مكرر (نُسخ من مصدر آخر)"), 1)

    def test_seen_file_persists_across_engine_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = FakeClient()
            c.add("-100999", channel(999, "DrMalekDrive"), [])
            c.add("a1", channel(1, "أولى"), [docmsg(1, "b.pdf", doc_id=7)])
            c.add("a2", channel(2, "ثانية"), [docmsg(1, "b.pdf", doc_id=7)])
            f = Path(tmp) / "s.txt"
            f.write_text("@a1\n@a2\n", encoding="utf-8")
            spath = str(Path(tmp) / "seen.json")
            code1, _, _ = run_engine(
                c,
                tg_wave.parse_sources(f)[0],
                str(Path(tmp) / "p1.json"),
                seen_path=spath,
            )
            self.assertEqual(code1, 0)
            self.assertEqual(len(c.sent), 1)  # المستند نفسه نُسخ مرة واحدة في الدورة
            # تشغيل جديد بنفس الفهرس → كلا المصدرين يُتخطيان كمكرر
            code2, progress2, _ = run_engine(
                c,
                tg_wave.parse_sources(f)[0],
                str(Path(tmp) / "p2.json"),
                seen_path=spath,
            )
            self.assertEqual(code2, 0)
            self.assertEqual(len(c.sent), 1)  # لا إرسال جديد
            self.assertEqual(progress2.data["totals"]["sent"], 0)


class TestRescanModes(unittest.TestCase):
    def test_parse_only_exts(self):
        self.assertEqual(tg_wave.parse_only_exts("mdx, mdd"), {"mdx", "mdd"})
        self.assertEqual(tg_wave.parse_only_exts(".PDF"), {"pdf"})
        self.assertIsNone(tg_wave.parse_only_exts(""))
        self.assertIsNone(tg_wave.parse_only_exts(None))

    def test_only_exts_rescans_from_start_without_advancing_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = FakeClient()
            c.add("-100999", channel(999, "DrMalekDrive"), [])
            msgs = [
                docmsg(1, "book.pdf", doc_id=11),
                docmsg(2, "ortho.rar", "application/x-rar-compressed", doc_id=12),
                mmsg(3, "نص طويل كافٍ ليعد مهماً للفحص هنا"),
            ]
            c.add("a1", channel(1, "قناة مصدر"), msgs)
            f = Path(tmp) / "s.txt"
            f.write_text("@a1\n", encoding="utf-8")
            specs = tg_wave.parse_sources(f)[0]
            # دورة عادية: الثلاثة تُنسخ (pdf وrar مسموحان الآن)
            code1, progress, _ = run_engine(
                c,
                specs,
                str(Path(tmp) / "p.json"),
                seen_path=str(Path(tmp) / "seen.json"),
            )
            self.assertEqual(code1, 0)
            st = progress.data["sources"]["@a1"]
            self.assertEqual(st["sent"], 3)
            self.assertEqual(st["last_msg_id"], 3)
            n_before = len(c.sent)
            # دورة --only-exts rar: تمسح من الأول، والفهرس يمنع إعادة نسخه؛
            # لا إرسال جديد ولا تحرك لنقطة الحفظ
            code2, progress2, _ = run_engine(
                c,
                specs,
                str(Path(tmp) / "p2.json"),
                seen_path=str(Path(tmp) / "seen.json"),
                only_exts="rar",
            )
            self.assertEqual(code2, 0)
            self.assertEqual(len(c.sent), n_before)  # الفهرس منع التكرار
            st2 = progress2.data["sources"]["@a1"]
            self.assertEqual(st2["by_reason"].get("مكرر (نُسخ من مصدر آخر)"), 1)
            self.assertEqual(st2.get("last_msg_id", 0), 0)  # نقطة الحفظ لم تتحرك
            # فهرس جديد بلا بذر → rescan ينسخ rar فقط
            c2 = FakeClient()
            c2.add("-100999", channel(999, "DrMalekDrive"), [])
            c2.add("a1", channel(1, "قناة مصدر"), msgs)
            code3, progress3, _ = run_engine(
                c2,
                specs,
                str(Path(tmp) / "p3.json"),
                seen_path=str(Path(tmp) / "seen3.json"),
                only_exts="rar",
            )
            self.assertEqual(code3, 0)
            self.assertEqual(c2.sent, [2])
            self.assertEqual(progress3.data["sources"]["@a1"].get("last_msg_id", 0), 0)


class TestParseSources(unittest.TestCase):
    def test_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sources.txt"
            f.write_text(
                "# تعليق\n"
                "@channel_a\n"
                "https://t.me/channel_b\n"
                "https://t.me/joinchat/ABCDEF123456\n"
                "-1001234567890\n"
                "t.me/c/1234567/5\n"
                "bad line here\n"
                "-55555\n",
                encoding="utf-8",
            )
            specs, errs = tg_wave.parse_sources(f)
        got = [(s.kind, s.value) for s in specs]
        self.assertIn(("username", "channel_a"), got)
        self.assertIn(("username", "channel_b"), got)
        self.assertIn(("invite", "ABCDEF123456"), got)
        self.assertIn(("channel_id", "-1001234567890"), got)
        self.assertIn(("channel_id", "-1001234567"), got)
        self.assertIn(("group_id", "-55555"), got)
        self.assertEqual(len(errs), 1)

    def test_peer_mapping(self):
        self.assertEqual(
            tg_wave.SourceSpec("-1001234567890").peer(), PeerChannel(1234567890)
        )
        self.assertEqual(tg_wave.SourceSpec("-55555").peer(), PeerChat(55555))


class TestEngine(unittest.TestCase):
    def _client(self, n=5):
        c = FakeClient()
        msgs = [
            mmsg(i, f"نص رسالة رقم {i} فيه تفاصيل كافية", None) for i in range(1, n + 1)
        ]
        c.add("-100999", channel(999, "DrMalekDrive"), [])
        c.add("med", channel(1, "قناة طبية"), msgs)
        return c, msgs

    def _specs(self, tmp):
        f = Path(tmp) / "sources.txt"
        f.write_text("@med\n", encoding="utf-8")
        return tg_wave.parse_sources(f)[0]

    def test_run_then_resume_without_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, msgs = self._client(5)
            ppath = str(Path(tmp) / "p.json")
            code, progress, _ = run_engine(c, self._specs(tmp), ppath)
            self.assertEqual(code, 0)
            st = progress.data["sources"]["@med"]
            self.assertEqual(st["status"], "done")
            self.assertEqual(st["sent"], 5)
            self.assertEqual(len(c.sent), 5)
            msgs.extend(
                [
                    mmsg(6, "نص جديد سادس طويل بما يكفي للفحص"),
                    mmsg(7, "نص جديد سابع طويل بما يكفي للفحص"),
                ]
            )
            code, progress, _ = run_engine(c, self._specs(tmp), ppath)
            st = progress.data["sources"]["@med"]
            self.assertEqual(code, 0)
            self.assertEqual(st["last_msg_id"], 7)
            self.assertEqual(st["sent"], 7)
            self.assertEqual(len(c.sent), 7)
            before = len(c.sent)
            code, progress, _ = run_engine(c, self._specs(tmp), ppath, no_recheck=True)
            self.assertEqual(len(c.sent), before)

    def test_dry_run_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(4)
            ppath = Path(tmp) / "p.json"
            code, progress, _ = run_engine(
                c, self._specs(tmp), str(ppath), dry_run=True
            )
            self.assertEqual(code, 0)
            self.assertEqual(c.sent, [])
            self.assertEqual(progress.data["totals"]["kept"], 4)
            self.assertFalse(ppath.exists())

    def test_flood_wait_retries_same_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, msgs = self._client(3)
            c.fail_map = {2: OnceFlood(1)}
            code, progress, _ = run_engine(
                c, self._specs(tmp), str(Path(tmp) / "p.json")
            )
            self.assertEqual(code, 0)
            self.assertEqual(c.sent, [1, 2, 3])
            self.assertEqual(progress.data["totals"]["errors"], 0)

    def test_budget_pause_then_resume(self):
        class SlowFirstSend(FakeClient):
            _slowed = False

            async def send_message(self, target, message):
                if not self._slowed:
                    self._slowed = True
                    await asyncio.sleep(0.02)
                return await super().send_message(target, message)

        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(5)
            c = SlowFirstSend()
            c.add("-100999", channel(999, "DrMalekDrive"), [])
            c.add(
                "med",
                channel(1, "قناة طبية"),
                [
                    mmsg(i, f"نص رسالة رقم {i} فيه تفاصيل كافية", None)
                    for i in range(1, 6)
                ],
            )
            code, progress, _ = run_engine(
                c,
                self._specs(tmp),
                str(Path(tmp) / "p.json"),
                source_budget_min=0.00001,
            )
            st = progress.data["sources"]["@med"]
            self.assertEqual(code, 0)
            self.assertEqual(st["status"], "in_progress")
            self.assertIn("ميزانية", st["paused_reason"])
            self.assertLess(st["sent"], 5)
            code, progress, _ = run_engine(
                c, self._specs(tmp), str(Path(tmp) / "p.json")
            )
            st = progress.data["sources"]["@med"]
            self.assertEqual(st["status"], "done")
            self.assertEqual(st["sent"], 5)

    def test_max_per_source_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(5)
            code, progress, _ = run_engine(
                c, self._specs(tmp), str(Path(tmp) / "p.json"), max_per_source=2
            )
            st = progress.data["sources"]["@med"]
            self.assertEqual(st["sent"], 2)
            self.assertIn("حد الرسائل", st["paused_reason"])

    def test_fatal_write_forbidden_stops_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(3)
            c.fail_map = {1: errors.ChatWriteForbiddenError(request=None)}
            code, progress, _ = run_engine(
                c, self._specs(tmp), str(Path(tmp) / "p.json")
            )
            self.assertEqual(code, 2)
            self.assertEqual(progress.data["totals"]["errors"], 1)

    def test_queue_orders_channels_before_megagroups(self):
        c = FakeClient()
        c.add("-100999", channel(999, "Target"), [])
        mega = channel(3, "مجموعة نقاش ضخمة", broadcast=False, megagroup=True)
        grp = Chat(
            id=2,
            title="مجموعة عادية",
            photo=None,
            date=DT,
            participants_count=10,
            version=1,
        )
        ch = channel(1, "قناة محتوى")
        specs = (
            tg_wave.SourceSpec("@mega"),
            tg_wave.SourceSpec("@grp"),
            tg_wave.SourceSpec("@ch"),
        )
        ents = [mega, grp, ch]
        progress = tg_wave.ProgressStore(
            str(Path(tempfile.gettempdir()) / "unused.json"), dry_run=True
        )
        engine = tg_wave.WaveEngine(c, make_args(), progress)
        queue = engine.plan_queue(list(zip(specs, ents, [None] * 3)))
        self.assertEqual(
            [e.title for _s, e, _err in queue],
            ["قناة محتوى", "مجموعة عادية", "مجموعة نقاش ضخمة"],
        )

    def test_invite_link_skipped_without_join_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(1)
            f = Path(tmp) / "sources.txt"
            f.write_text("https://t.me/joinchat/ABCDEF123456\n", encoding="utf-8")
            code, progress, _ = run_engine(
                c, tg_wave.parse_sources(f)[0], str(Path(tmp) / "p.json")
            )
            st = progress.data["sources"]["https://t.me/joinchat/ABCDEF123456"]
            self.assertEqual(code, 0)
            self.assertEqual(st["status"], "skipped")
            self.assertIn("رابط دعوة", st["error"])

    def test_progress_summary_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            c, _ = self._client(3)
            ppath = str(Path(tmp) / "p.json")
            run_engine(c, self._specs(tmp), ppath)
            progress = tg_wave.ProgressStore(ppath)
            lines = progress.summary_lines()
            self.assertTrue(any("نُسخ فعلياً 3" in ln for ln in lines))
            args = make_args(progress=ppath, log=str(Path(tmp) / "x.log"))
            tg_wave.cmd_status(args)


class TestCliSmoke(unittest.TestCase):
    def test_parser_defaults_and_status_main(self):
        parser = tg_wave.build_parser()
        argv = ["--sources", "s.txt", "--target", "-1001", "--dry-run"]
        args = parser.parse_args(argv)
        self.assertEqual(args.mode, "copy")
        self.assertEqual(args.min_text_chars, 15)
        self.assertFalse(args.seed_seen)
        self.assertEqual(args.seen, "tg_wave_seen.json")
        with tempfile.TemporaryDirectory() as tmp:
            lg = str(Path(tmp) / "lg.log")
            rc = tg_wave.main(
                ["--status", "--progress", str(Path(tmp) / "np.json"), "--log", lg]
            )
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
