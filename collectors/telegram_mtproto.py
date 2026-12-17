"""
Telegram collector using Telethon (MTProto) for private channel access.
Bypasses 20MB Bot API limit and can read full channel history.
Supports StringSession for CI/CD environments.
"""

import os
import re
import json
import asyncio
from datetime import datetime
from telethon import TelegramClient
from telethon.sessions import StringSession

from collectors.base import BaseCollector, TermEntry

# --- Publication guard -------------------------------------------------------
# This collector reads a PRIVATE channel and its output is merged into a
# PUBLIC repository in the same workflow run, with no review point between
# collection and publication. Two protections therefore apply:
#   1. Secret-like entries are dropped before they can reach the source file.
#   2. Dry-run is the default: counts are logged, but no source file is
#      written (so nothing can be merged/published) until the owner enables
#      publishing by committing collectors/telegram_publish.enabled.
SECRET_PATTERNS = [
    ("github_token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("hf_token", re.compile(r"\bhf_[A-Za-z0-9]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")),
    ("url_credentials", re.compile(r"://[^/\s:@]+:[^/\s:@]+@")),
    ("telegram_invite", re.compile(r"t\.me/\+[A-Za-z0-9_-]{8,}")),
    (
        "secret_keyword",
        re.compile(
            r"(?i)\b(token|password|passwd|secret|api[_-]?key|access[_-]?key"
            r"|private[_-]?key|توكن|كلمة المرور|كلمه المرور|مفتاح)\b\s*[:=]",
        ),
    ),
    ("long_hex", re.compile(r"\b[0-9a-fA-F]{32,}\b")),
    (
        "long_base64",
        re.compile(
            r"\b(?=[A-Za-z0-9+/=_-]{40,}\b)(?=.*[A-Z])(?=.*[a-z])(?=.*[0-9])[A-Za-z0-9+/=_-]+\b"
        ),
    ),
    ("phone", re.compile(r"\+\d{10,15}\b")),
]

PUBLISH_FLAG = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "telegram_publish.enabled"
)


def secret_pattern_hit(text: str):
    """Return the name of the first secret pattern matching text, else None."""
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text or ""):
            return name
    return None


class TelegramCollector(BaseCollector):
    """
    مجمع مصطلحات من قناة تيليجرام خاصة
    يستخدم Telethon للوصول الكامل
    يدعم StringSession للعمل في CI/CD
    """

    def __init__(self, config: dict = None):
        super().__init__("Telegram_Channel", "telegram", config)

        self.api_id = int(os.getenv("TELEGRAM_API_ID", "0"))
        self.api_hash = os.getenv("TELEGRAM_API_HASH", "")
        self.phone = os.getenv("TELEGRAM_PHONE", "")
        self.channel_id = os.getenv("TELEGRAM_CHANNEL_ID", "")
        self.session_string = os.getenv("TELEGRAM_SESSION", "")

        self.download_dir = os.path.join("data", "telegram_files")
        os.makedirs(self.download_dir, exist_ok=True)

        self.processed_log = os.path.join(self.progress_dir, "telegram_processed.json")
        self.publish_enabled = os.path.exists(PUBLISH_FLAG)
        self.accepted_count = 0
        self.redacted_counts = {}

    def add_term(self, entry: TermEntry) -> bool:
        hit = secret_pattern_hit(f"{entry.term} {entry.definition}")
        if hit:
            self.redacted_counts[hit] = self.redacted_counts.get(hit, 0) + 1
            return False
        added = super().add_term(entry)
        if added:
            self.accepted_count += 1
        return added

    def save_source_data(self, data: dict):
        if not self.publish_enabled:
            # Dry-run: never write a mergeable source file.
            return
        super().save_source_data(data)

    def _create_session(self):
        """إنشاء جلسة Telethon — تدعم StringSession وملف الجلسة"""
        if self.session_string:
            return StringSession(self.session_string)

        # محاولة فك تشفير الجلسة من base64 (للتوافق مع الإعدادات القديمة)
        session_b64 = os.getenv("TELEGRAM_SESSION_B64", "")
        if session_b64:
            import base64

            try:
                decoded = base64.b64decode(session_b64).decode("utf-8")
                return StringSession(decoded)
            except Exception as e:
                self.logger.error(f"فشل فك تشفير TELEGRAM_SESSION_B64: {e}")

        # Fallback: ملف جلسة محلي (للتشغيل اليدوي فقط)
        return "glossary_session"

    def load_processed(self) -> set:
        try:
            with open(self.processed_log, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(data.get("file_ids", []))
        except FileNotFoundError:
            return set()

    def save_processed(self, file_ids: set):
        with open(self.processed_log, "w", encoding="utf-8") as f:
            json.dump(
                {"file_ids": list(file_ids), "last_update": datetime.now().isoformat()},
                f,
                ensure_ascii=False,
                indent=2,
            )

    async def _process_message(self, client, message, processed: set) -> int:
        new_terms = 0

        if message.document or (message.media and hasattr(message.media, "document")):
            doc = message.document or message.media.document

            if doc.size > 100 * 1024 * 1024:
                self.logger.warning(f"⚠️ ملف كبير جداً متجاهل: {doc.id}")
                return 0

            file_id = str(doc.id)

            if file_id not in processed:
                try:
                    file_path = await client.download_media(
                        message, file=os.path.join(self.download_dir, file_id)
                    )

                    if file_path:
                        self.logger.info(
                            f"📥 تم التحميل: {os.path.basename(file_path)}"
                        )

                        from processors.text_extractor import extract_text_from_file
                        from processors.glossary_parser import parse_glossary_from_text

                        text = extract_text_from_file(file_path)

                        if text:
                            entries = parse_glossary_from_text(
                                text, source=f"telegram:{file_id}"
                            )

                            for entry in entries:
                                if self.add_term(entry):
                                    new_terms += 1

                        # حذف الملف بعد المعالجة
                        try:
                            os.remove(file_path)
                        except OSError:
                            pass
                        processed.add(file_id)

                except Exception as e:
                    self.logger.error(f"❌ خطأ في معالجة الملف {file_id}: {e}")

        elif message.text:
            from processors.glossary_parser import parse_glossary_from_text

            entries = parse_glossary_from_text(
                message.text, source=f"telegram:message:{message.id}"
            )
            for entry in entries:
                if self.add_term(entry):
                    new_terms += 1

        return new_terms

    async def _collect_async(self) -> int:
        total_new = 0
        processed = self.load_processed()

        session = self._create_session()

        async with TelegramClient(session, self.api_id, self.api_hash) as client:
            if not await client.is_user_authorized():
                self.logger.error(
                    "❌ Telegram session غير صالح أو منتهي. "
                    "أنشئ session string جديد وضعه في TELEGRAM_SESSION."
                )
                return 0

            entity = await client.get_entity(int(self.channel_id))
            self.logger.info(f"📡 متصل بالقناة: {entity.title}")

            async for message in client.iter_messages(entity, reverse=True):
                new = await self._process_message(client, message, processed)
                total_new += new

                if len(processed) % 10 == 0:
                    self.save_processed(processed)

            self.save_processed(processed)

        return total_new

    def collect(self) -> int:
        total = asyncio.run(self._collect_async())
        mode = "PUBLISH" if self.publish_enabled else "DRY-RUN (nothing written)"
        self.logger.info(f"Telegram collector mode: {mode}")
        self.logger.info(f"Accepted entries: {self.accepted_count}")
        self.logger.info(
            f"Redacted secret-like entries: {sum(self.redacted_counts.values())} "
            f"{self.redacted_counts}"
        )
        if not self.publish_enabled:
            self.logger.info(
                "To publish after reviewing these counts, commit "
                "collectors/telegram_publish.enabled."
            )
        return total
