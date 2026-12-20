"""
Parse glossary entries from raw text using multiple strategies.
Supports Arabic and English medical terms.

The comma-separated and Markdown-bold patterns were adapted from the
MIT-licensed Omni Medical Suite GlossaryParser
(DrAbdulmalek/omni-medical-dictionaries, commit
c648d7dd4fe8a89662fba3e8f1f29fd302967649), with local changes:
- preserve the existing TermEntry API;
- detect language per extracted term, not per whole OCR page;
- retain distinct definitions for the same term;
- attach pattern provenance tags;
- do not persist raw OCR text.
"""

import re
from typing import List
from dataclasses import dataclass

from collectors.base import TermEntry


_ARABIC = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF"


def parse_glossary_from_text(text: str, source: str = "unknown") -> List[TermEntry]:
    """Extract candidate entries without asserting clinical correctness."""
    if not text or len(text) < 10:
        return []

    entries = []
    entries.extend(_pattern_colon(text, source))
    entries.extend(_pattern_numbered(text, source))
    entries.extend(_pattern_table(text, source))
    entries.extend(_pattern_parentheses(text, source))
    entries.extend(_pattern_en_ar_comma(text, source))
    entries.extend(_pattern_ar_en_comma(text, source))
    entries.extend(_pattern_bold_dict(text, source))

    seen = set()
    filtered = []
    for entry in entries:
        key = f"{entry.term.lower().strip()}:{entry.definition[:50]}"
        if key not in seen and len(entry.term) > 1 and len(entry.definition) > 5:
            seen.add(key)
            filtered.append(entry)

    return filtered


def _entry(term: str, definition: str, source: str, confidence: float, pattern: str) -> TermEntry:
    term = term.strip()
    definition = definition.strip()
    return TermEntry(
        term=term,
        definition=definition,
        source=source,
        language=_detect_language(term),
        confidence=confidence,
        tags=[f"parser_pattern:{pattern}"],
    )


def _pattern_colon(text: str, source: str) -> List[TermEntry]:
    entries = []
    pattern = r"([^\n:]{2,80})[:：]\s*([^\n]{5,500})"
    for term, definition in re.findall(pattern, text):
        term = term.strip()
        if term.startswith(("**", "__")):
            continue
        if re.match(r"^(الفصل|Chapter|Section|القسم)", term):
            continue
        entries.append(_entry(term, definition, source, 0.8, "colon"))
    return entries


def _pattern_numbered(text: str, source: str) -> List[TermEntry]:
    entries = []
    pattern = r"(?:^|\n)\s*\d+[.)]\s*([^\n-]{2,80})\s*[-–]\s*([^\n]{5,500})"
    for term, definition in re.findall(pattern, text):
        entries.append(_entry(term, definition, source, 0.75, "numbered"))
    return entries


def _pattern_table(text: str, source: str) -> List[TermEntry]:
    entries = []
    for line in text.split("\n"):
        parts = re.split(r"\s*[|\t]\s*", line.strip())
        if len(parts) == 2 and len(parts[0]) > 1 and len(parts[1]) > 5:
            entries.append(_entry(parts[0], parts[1], source, 0.7, "table"))
    return entries


def _pattern_parentheses(text: str, source: str) -> List[TermEntry]:
    entries = []
    pattern = r"([^\n(]{2,50})\s*\(\s*([^\)]{5,200})\s*\)"
    for term, definition in re.findall(pattern, text):
        if len(definition) < 20:
            continue
        entries.append(_entry(term, definition, source, 0.6, "parentheses"))
    return entries


def _pattern_en_ar_comma(text: str, source: str) -> List[TermEntry]:
    """English term, Arabic definition; one pair per line."""
    pattern = re.compile(
        rf"^([A-Za-z][A-Za-z\s\-/().]{{1,120}}?)\s*[,،]\s*"
        rf"([{_ARABIC}\s\d\-/().،,]+?)$",
        re.MULTILINE,
    )
    return [
        _entry(term, definition, source, 0.9, "en_ar_comma")
        for term, definition in pattern.findall(text)
        if len(term.strip()) > 1 and len(definition.strip()) > 1
    ]


def _pattern_ar_en_comma(text: str, source: str) -> List[TermEntry]:
    """Arabic term, English definition; one pair per line."""
    pattern = re.compile(
        rf"^([{_ARABIC}\s\d\-/().،,]+?)\s*[,،]\s*"
        rf"([A-Za-z][A-Za-z\s\-/().]{{1,120}}?)$",
        re.MULTILINE,
    )
    return [
        _entry(term, definition, source, 0.9, "ar_en_comma")
        for term, definition in pattern.findall(text)
        if len(term.strip()) > 1 and len(definition.strip()) > 1
    ]


def _pattern_bold_dict(text: str, source: str) -> List[TermEntry]:
    """Markdown bold term followed by a definition and separator."""
    pattern = re.compile(
        r"(?:^|\n)\s*(\*{2}|_{2})(.+?)\1\s*[-–—:：]\s*(.+?)(?=\n|$)"
    )
    entries = []
    for _marker, term, definition in pattern.findall(text):
        if term.strip() and definition.strip():
            entries.append(_entry(term, definition, source, 0.85, "bold_dict"))
    return entries


def _detect_language(text: str) -> str:
    arabic_chars = len(re.findall(rf"[{_ARABIC}]", text))
    total_chars = len(re.findall(rf"[a-zA-Z{_ARABIC}]", text))

    if total_chars == 0:
        return "unknown"

    ratio = arabic_chars / total_chars
    return "ar" if ratio > 0.3 else "en"
