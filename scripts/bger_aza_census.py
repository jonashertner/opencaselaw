#!/usr/bin/env python3
"""How many judgments the Federal Supreme Court's own AZA search lists, per year.

One request per year (or per month with ``--monthly``) to the AZA search on
search.bger.ch, reading the "N Urteile gefunden" header: the universe of BGer
judgments since 2000 as the court publishes it. ``scripts/bgex_parity_ws5_counts.py``
sets our holdings against it.

Uses BgerScraper's session (proof-of-work cookie, Incapsula) against search.bger.ch
only; www.bger.ch sends a leaf-only certificate chain. Read-only; writes nothing to
scraper state (the scraper is given a throwaway state directory). Run from the Mac
(the tunnel's exit) or another address search.bger.ch serves.

Usage:
    python scripts/bger_aza_census.py --out docs/claude/bgex-parity-2026-12/bger_aza_census.json
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import logging
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bs4 import BeautifulSoup  # noqa: E402

from scrapers.bger import SEARCH_HOST, BgerScraper  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--first-year", type=int, default=2000)
    ap.add_argument("--last-year", type=int, default=dt.date.today().year)
    ap.add_argument("--monthly", action="store_true")
    ap.add_argument("--delay", type=float, default=3.0)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    today = dt.date.today()
    windows: list[tuple[str, dt.date, dt.date]] = []
    for y in range(args.first_year, args.last_year + 1):
        if args.monthly:
            for m in range(1, 13):
                a = dt.date(y, m, 1)
                if a > today:
                    break
                windows.append((f"{y}-{m:02d}", a, dt.date(y, m, calendar.monthrange(y, m)[1])))
        else:
            windows.append((str(y), dt.date(y, 1, 1), min(dt.date(y, 12, 31), today)))

    with tempfile.TemporaryDirectory() as state:
        s = BgerScraper(state_dir=Path(state))
        s._init_session()
        counts: dict[str, int | None] = {}
        for label, a, b in windows:
            url = s._aza_url(SEARCH_HOST, a.strftime("%d.%m.%Y"), b.strftime("%d.%m.%Y"))
            n = None
            for attempt in range(3):
                try:
                    soup = BeautifulSoup(s._get_with_pow(url).text, "html.parser")
                    n = s._get_hit_count(soup)
                    if n is None and s._is_no_results(soup):
                        n = 0
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"{label}: {e}", file=sys.stderr)
                    time.sleep(args.delay * 5)
            counts[label] = n
            print(f"{label}: {n}", file=sys.stderr)
            time.sleep(args.delay)

    out = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "search.bger.ch AZA, top_subcollection_aza=all, 'N Urteile gefunden'",
        "granularity": "month" if args.monthly else "year",
        "counts": counts,
        "total": sum(v for v in counts.values() if v),
        "failed": [k for k, v in counts.items() if v is None],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1))
    tmp.replace(args.out)
    print(f"total {out['total']}; failed {out['failed']}", file=sys.stderr)
    return 1 if out["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
