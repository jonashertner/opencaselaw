#!/usr/bin/env python3
"""Every ruling the Federal Criminal Court's own database (Weblaw API) lists.

Walks the database from 2004 in date windows small enough that each holds
at most 100 results (the API's page), the way the scraper does, and writes
one JSON line per ruling:

  {"doc_id": "1c3511b1-…", "docket_number": "RR.2011.8_A",
   "docket_numbers": ["RR.2011.8_A"], "decision_date": "2013-03-21",
   "publication_date": "…", "decision_type": "…",
   "file_name": "20130321_RR_2011_8_a.pdf"}

11,284 rulings on 2026-12-06. Evidence for scripts/repair_source_dates.py
--court bstger (old rows linked by PDF file name take the date the database
gives that file) and the list to compare the corpus against when counting
missing rulings. Read-only towards the corpus; uses the scraper's own session
and rate limit.

Usage:
  python3 scripts/fetch_bstger_court_records.py --out /root/bstger_court_records.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.bstger import BStGerScraper  # noqa: E402

FIELDS = ("doc_id", "docket_number", "docket_numbers", "decision_date",
          "publication_date", "decision_type", "file_name")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--start", default="2004-01-01", help="first day (ISO)")
    args = ap.parse_args(argv)
    # A throwaway state dir: this script never marks anything scraped.
    s = BStGerScraper(state_dir=Path(tempfile.mkdtemp(prefix="bstger-records-")))
    seen: set[str] = set()
    d, today = date.fromisoformat(args.start), date.today()
    with open(args.out, "w", encoding="utf-8") as fh:
        while d <= today:
            win = 30
            while True:
                docs, total, more, bis = s._fetch_window(d, win)
                if total <= 100 or win <= 1:
                    break
                win //= 2
            got = list(docs)
            while more and len(got) < total:
                page, total, more, _ = s._fetch_window(d, win, len(got))
                if not page:
                    break
                got += page
            for doc in got:
                st = s._parse_document(doc, "records")
                if st and st["doc_id"] not in seen:
                    seen.add(st["doc_id"])
                    fh.write(json.dumps({k: st.get(k) for k in FIELDS}, ensure_ascii=False) + "\n")
            print(d, bis, total, len(got), len(seen), file=sys.stderr, flush=True)
            d = bis + timedelta(days=1)
    print(f"wrote {len(seen)} rulings to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
