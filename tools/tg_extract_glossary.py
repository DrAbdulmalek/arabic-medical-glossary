#!/usr/bin/env python3
"""Extract term pairs from classify JSONL files into organized glossary.
Reads tg_classify_glossary_pairs.jsonl, _grammar, _bilingual_text.
Writes glossary_extracted.jsonl + .csv with provenance msg_id.
"""

import csv
import json
import re

PAIR_RE = re.compile(r"^([^=\n:]{2,80})\s*[=:]\s*(.+)$")


def rows(path):
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                yield json.loads(line)
    except FileNotFoundError:
        return


def main():
    seen = set()
    out = []
    for cls in ("glossary_pairs", "grammar", "bilingual_text"):
        for row in rows(f"tg_classify_{cls}.jsonl"):
            for line in (row.get("text") or "").splitlines():
                m = PAIR_RE.match(line.strip())
                if not m:
                    continue
                term, trans = m.group(1).strip(), m.group(2).strip()
                key = (term.lower(), trans)
                if key in seen:
                    continue
                seen.add(key)
                out.append(
                    {
                        "term": term,
                        "translation": trans,
                        "class": cls,
                        "msg_id": row.get("id"),
                    }
                )
    with open("glossary_extracted.jsonl", "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open("glossary_extracted.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["term", "translation", "class", "msg_id"])
        w.writeheader()
        w.writerows(out)
    print(f"extracted={len(out)}")


if __name__ == "__main__":
    main()
