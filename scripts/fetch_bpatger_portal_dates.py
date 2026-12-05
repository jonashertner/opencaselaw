#!/usr/bin/env python3
"""The Federal Patent Court's own date for every ruling on its portal.

One empty database search lists every detail page (233 on 2026-12-05); each
page states the ruling's Entscheiddatum and links its PDF. Writes one JSON
line per page:

  {"url": ".../entscheidanzeige/13/", "docket": "O2012_025",
   "date": "2012-07-16", "pdf_url": ".../O2012_025.pdf"}

Evidence for scripts/repair_source_dates.py --court bpatger: held rows whose
date disagrees with the page (O2012_025 held as 2008-05-13, four years before
the court existed) are what made backfill_docket_collisions.py take the
same ruling for a second one. Read-only towards the corpus; polite (the
scraper's own session and 3 s delay).

Usage:
  python3 scripts/fetch_bpatger_portal_dates.py --out /root/bpatger_portal_dates.jsonl
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.bpatger import FORM_DATA, HOST, SEARCH_URL, BPatGerScraper  # noqa: E402
from models import parse_date  # noqa: E402


def detail_urls(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    seen: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "entscheidanzeige" not in href:
            continue
        url = href if href.startswith("http") else f"{HOST}{href}"
        if url not in seen:
            seen.append(url)
    return seen


def parse_detail(html: str) -> dict:
    """Prozessnummer, Entscheiddatum and the PDF link of one detail page."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="tx-is-courtcases")
    if table is None:
        table = next((t for t in soup.find_all("table") if "Prozessnummer" in t.get_text()), None)
    out: dict = {"docket": None, "date": None, "pdf_url": None}
    if table is None:
        return out
    for row in table.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        label = cells[0].get_text()
        if "Prozessnummer" in label:
            out["docket"] = cells[1].get_text(strip=True)
        elif "Entscheiddatum" in label:
            out["date"] = parse_date(cells[1].get_text(strip=True))
        elif "Entscheid als PDF" in label:
            a = cells[1].find("a")
            href = a.get("href") if a else None
            if href:
                out["pdf_url"] = href if href.startswith("http") else f"{HOST}{href}"
    if out["date"] is not None:
        out["date"] = out["date"].isoformat()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max", type=int, default=0, help="stop after N pages (testing)")
    args = ap.parse_args(argv)
    # A throwaway state dir: this script never marks anything scraped.
    scraper = BPatGerScraper(state_dir=Path(tempfile.mkdtemp(prefix="bpatger-evidence-")))
    r = scraper.post(SEARCH_URL, data=dict(FORM_DATA))
    if r.status_code != 200:
        raise SystemExit(f"database search: HTTP {r.status_code}")
    urls = detail_urls(r.text)
    print(f"{len(urls)} detail pages", file=sys.stderr)
    n = missing = 0
    with open(args.out, "w", encoding="utf-8") as fh:
        for url in urls:
            if args.max and n >= args.max:
                break
            page = scraper.get(url)
            rec = {"url": url, **parse_detail(page.text)} if page.status_code == 200 else {
                "url": url, "docket": None, "date": None, "pdf_url": None,
                "error": f"HTTP {page.status_code}"}
            missing += rec["date"] is None
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    print(f"wrote {n} pages to {args.out} ({missing} without a date)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
