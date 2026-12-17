"""
Collect medical terms from ICF via WHO ICD-API.
ICF is a linearization in the ICD-API (same credentials as ICD-11).

API Docs: https://icd.who.int/docs/icd-api/APIDoc-Version2/
Register: https://icd.who.int/icdapi
"""

import os
import re
import time
from collectors.base import BaseCollector, TermEntry


class ICFCollector(BaseCollector):
    """
    مجمع مصطلحات من ICF (WHO)
    يستخدم بيانات ICD-API نفسها (ICD11_CLIENT_ID/ICD11_CLIENT_SECRET)
    """

    def __init__(self, config: dict = None):
        super().__init__("ICF", "https://icd.who.int/", config)
        self.api_base = "https://id.who.int/icd"
        self.auth_url = "https://icdaccessmanagement.who.int/connect/token"
        self.client_id = os.getenv("ICD11_CLIENT_ID", "")
        self.client_secret = os.getenv("ICD11_CLIENT_SECRET", "")
        self.access_token = None
        self.token_expiry = 0

        if not self.client_id or not self.client_secret:
            self.logger.warning(
                "⚠️ ICD11_CLIENT_ID/ICD11_CLIENT_SECRET غير موجود. "
                "سجّل مجاناً في https://icd.who.int/icdapi"
            )

    def _get_access_token(self) -> str:
        """الحصول على Access Token عبر OAuth2"""
        if self.access_token and time.time() < self.token_expiry:
            return self.access_token

        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": "icdapi_access",
        }

        response = self.session.post(self.auth_url, data=data, timeout=30)
        response.raise_for_status()

        token_data = response.json()
        self.access_token = token_data.get("access_token", "")
        expires_in = token_data.get("expires_in", 3600)
        self.token_expiry = time.time() + expires_in - 60  # buffer

        self.logger.info("✅ تم الحصول على ICF Access Token")
        return self.access_token

    def _make_authenticated_request(self, url: str, params: dict = None) -> dict:
        """طلب مع مصادقة OAuth2"""
        token = self._get_access_token()

        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Accept-Language": "en",
            "API-Version": "v2",
        }

        response = self.session.get(url, params=params, headers=headers, timeout=30)

        if response.status_code == 401:
            self.access_token = None
            token = self._get_access_token()
            headers["Authorization"] = f"Bearer {token}"
            response = self.session.get(url, params=params, headers=headers, timeout=30)

        response.raise_for_status()
        return response.json()

    def collect(self) -> int:
        if not self.client_id or not self.client_secret:
            self.logger.warning("⏭️ بيانات ICD-API غير موجودة. يتم التخطي.")
            return 0

        new_count = 0

        # استعلامات بحث ICF (الوظائف والإعاقة والمشاركة)
        search_terms = [
            "mobility",
            "self-care",
            "communication",
            "memory",
            "pain",
            "vision",
            "hearing",
            "walking",
            "learning",
            "interpersonal",
            "domestic life",
            "environmental factors",
        ]

        for term in search_terms:
            try:
                search_url = f"{self.api_base}/release/11/2025-01/icf/search"
                params = {"q": term, "useFlexisearch": "true", "flatResults": "true"}

                data = self._make_authenticated_request(search_url, params)

                for result in data.get("destinationEntities", []):
                    code = result.get("theCode", "")
                    # WHO CC BY-ND 3.0 IGO: code, title and URI stay together
                    uri = result.get("id", "")
                    title = (
                        result.get("title", "").get("@value", "")
                        if isinstance(result.get("title"), dict)
                        else result.get("title", "")
                    )
                    # Search titles carry <em class='found'> highlight markup
                    title = re.sub(r"<[^>]+>", "", title).strip()
                    definition = (
                        result.get("definition", "").get("@value", "")
                        if isinstance(result.get("definition"), dict)
                        else ""
                    )

                    if not code or not title:
                        continue

                    attribution = f"ICF Code: {code}"
                    if uri:
                        attribution += f" — {uri}"
                    entry = TermEntry(
                        term=title,
                        definition=(
                            f"{definition} [{attribution}]"
                            if definition
                            else attribution
                        ),
                        source="ICF",
                        language="en",
                        confidence=0.94,
                        tags=["icf", code],
                    )

                    if self.add_term(entry):
                        new_count += 1

                self.rate_limit(0.5)

            except Exception as e:
                self.logger.error(f"خطأ في البحث عن '{term}': {e}")
                continue

        self.logger.info(f"✅ ICF: {new_count} مصطلح جديد")
        return new_count
