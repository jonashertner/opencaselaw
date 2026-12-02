#!/usr/bin/env python3
"""Check joint-sitting (V) pages of curia_vista.db against the printed volume.

The Parlamentsdienste publish the printed Bulletin of each session's
joint sittings as ``parlament.ch/centers/documents/de/VB_<session id>_<yymm>.pdf``
(found for sessions from 2013 on). Their running heads carry the page and
the sitting date ("21.215 Chambres réunies 2768 8 décembre 2021"); the
first page of a sitting carries no number and is skipped.

The Geschäft-restricted matching of ``curia_vista_printed_check.py`` does
not fit V: elections recur under the same Geschäft with the same formulas
("Ausgeteilte Wahlzettel …"), so shingles are matched only against the V
passages of the head's own sitting date.

    python scripts/curia_vista_v_check.py --db curia_vista.db --pdf VB_*.pdf --out v_check.json
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curia_vista_golden import norm, norm_with_map, page_at  # noqa: E402
from curia_vista_printed_check import K, MIN_SHINGLES, pdf_pages, running_head  # noqa: E402

MONTHS = {
    "januar": 1, "janvier": 1, "februar": 2, "février": 2, "fevrier": 2, "märz": 3, "mars": 3,
    "april": 4, "avril": 4, "mai": 5, "juni": 6, "juin": 6, "juli": 7, "juillet": 7,
    "august": 8, "août": 8, "aout": 8, "september": 9, "septembre": 9, "oktober": 10,
    "octobre": 10, "november": 11, "novembre": 11, "dezember": 12, "décembre": 12, "decembre": 12,
}
DATE_RE = re.compile(r"\b(\d{1,2})\.?\s+([A-Za-zÄÖÜäöüéû]+)\s+((?:19|20)\d\d)\b")


def head_date(text: str) -> str | None:
    head = "\n".join([ln.strip() for ln in text.splitlines() if ln.strip()][:6])
    for d, mon, y in DATE_RE.findall(head):
        m = MONTHS.get(mon.lower())
        if m:
            return f"{y}-{m:02d}-{int(d):02d}"
    return None


def sitting_index(conn, date: str):
    idx: dict[str, list] = collections.defaultdict(list)
    for start, breaks, text, certain in conn.execute(
            """SELECT p.page_start, p.page_breaks, p.text, p.page_certain FROM passages p
                 JOIN debates d ON d.debate_id = p.debate_id
                WHERE d.council = 'V' AND d.date = ? AND p.page_start IS NOT NULL""", (date,)):
        breaks = json.loads(breaks) if breaks else []
        n, mp = norm_with_map(text)
        words = [(m.start(), m.group()) for m in re.finditer(r"\S+", n)]
        for i in range(len(words) - K + 1):
            sh = " ".join(w for _, w in words[i:i + K])
            idx[sh].append(page_at(start, breaks, mp[words[i][0]]) if certain else None)
    return idx


def check(db: Path, pdfs: list[Path]) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    pages, skipped = [], collections.Counter()
    cache: dict = {}
    for pdf in pdfs:
        for i, text in enumerate(pdf_pages(pdf)):
            head = running_head(text)
            if not head:
                skipped["no page number in head"] += 1
                continue
            council, year, printed, _ = head
            date = head_date(text)
            if council not in (None, "V") or not date:
                skipped["not a dated V page"] += 1
                continue
            if date not in cache:
                cache[date] = sitting_index(conn, date)
            idx = cache[date]
            votes = collections.Counter()
            withheld = 0
            for ln in text.splitlines()[3:]:
                words = norm(ln).split()
                for j in range(len(words) - K + 1):
                    hits = idx.get(" ".join(words[j:j + K]))
                    if hits and len(hits) == 1:
                        if hits[0] is None:
                            withheld += 1
                        else:
                            votes[hits[0]] += 1
            n = sum(votes.values())
            if n < MIN_SHINGLES:
                skipped["below min shingles" if not withheld else "text withheld (no page)"] += 1
                continue
            top = votes.most_common(1)[0][0]
            pages.append({"pdf": pdf.name, "pdf_page": i + 1, "date": date, "printed": printed,
                          "derived_majority": top, "shingles": n,
                          "on_printed": votes.get(printed, 0), "agree": top == printed})
    sh = sum(p["shingles"] for p in pages)
    return {
        "summary": {
            "pages": len(pages), "pages_agree": sum(p["agree"] for p in pages),
            "sittings": len({p["date"] for p in pages}),
            "years": dict(collections.Counter(p["date"][:4] for p in pages)),
            "shingles": sh, "shingles_on_printed_page": sum(p["on_printed"] for p in pages),
            "skipped": dict(skipped),
        },
        "pages": pages,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--pdf", nargs="+", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    res = check(args.db, args.pdf)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res["summary"], indent=1))
    for p in res["pages"]:
        if not p["agree"]:
            print("DISAGREE", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
