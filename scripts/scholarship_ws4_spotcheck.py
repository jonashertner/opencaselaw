#!/usr/bin/env python3
"""Spot-check random WS4 scholarship records against their source (LIVE).

For each sampled record, re-fetch it from where it came from and compare:
  * Alma SRU catalogues (helveticat_law, swisscovery_law): query the
    catalogue by MMS id, compare title, year and ISBN;
  * OAI sources (erara_law, lory_unilu_law, fernuni_law, …): GetRecord by
    OAI identifier, compare title and year;
and check that the record's public URL answers (HTTP < 400).

Writes a Markdown table. Network access, polite pacing (1 request/s).

Usage:
  python3 scripts/scholarship_ws4_spotcheck.py SHARD_DIR --per-source helveticat_law=10 \
      --per-source swisscovery_law=10 --per-source erara_law=6 --out report.md
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.scholarship import oai_pmh, sru_alma  # noqa: E402
from scrapers.scholarship.sources import by_key  # noqa: E402
from scrapers.scholarship.works import norm_title  # noqa: E402

UA = "OpenCaseLaw-scholarship/0.1 (+https://opencaselaw.ch)"


def _get(url: str, timeout: int = 60) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def check_sru(rec: dict) -> dict:
    cat = sru_alma.CATALOGUES[rec["source"]]
    mms = rec["source_record_id"].split(":", 1)[1]
    _, body = _get(sru_alma._sru_url(cat.base_url, f"alma.mms_id={mms}", start=1, maximum=1))
    n, recs = sru_alma._parse_response(body)
    if not recs:
        return {"found": False}
    live = sru_alma.marc_to_dict(recs[0], cat)
    return {"found": True, "title": live["title"], "year": live["year"],
            "isbn": live["isbn"]}


def check_oai(rec: dict) -> dict:
    src = by_key(rec["source"])
    url = src.base_url + "?" + urllib.parse.urlencode({
        "verb": "GetRecord", "metadataPrefix": "oai_dc",
        "identifier": rec["source_record_id"]})
    _, body = _get(url)
    from xml.etree import ElementTree as ET
    root = ET.fromstring(oai_pmh._STRIP_INVALID_XML.sub(b"", body))
    r = root.find(f".//{{{oai_pmh.OAI_NS}}}record")
    if r is None:
        return {"found": False}
    live = oai_pmh._record_to_dict(r, rec["source"])
    return {"found": live is not None, "title": live and live["title"],
            "year": live and live["year"], "isbn": None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("shard_dir", type=Path)
    ap.add_argument("--per-source", action="append", default=[],
                    help="source=N (repeatable)")
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    rows = []
    for spec in args.per_source:
        key, n = spec.split("=")
        recs = [json.loads(l) for l in (args.shard_dir / f"{key}.jsonl").open()
                if l.strip()]
        for rec in rng.sample(recs, min(int(n), len(recs))):
            live = check_sru(rec) if key in sru_alma.CATALOGUES else check_oai(rec)
            time.sleep(1)
            status, _ = _get(rec["url"]) if rec.get("url") else (None, b"")
            time.sleep(1)
            ok_title = live.get("found") and norm_title(live["title"]) == norm_title(rec["title"])
            ok_year = live.get("found") and live["year"] == rec.get("year")
            ok_isbn = live.get("isbn") == rec.get("isbn") if key in sru_alma.CATALOGUES else True
            rows.append({
                "source": key, "id": rec["source_record_id"], "year": rec.get("year"),
                "title": rec["title"][:90], "url": rec.get("url"), "http": status,
                "title_ok": bool(ok_title), "year_ok": bool(ok_year), "isbn_ok": bool(ok_isbn),
                "access": rec.get("access"),
            })
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    ok = sum(1 for r in rows if r["title_ok"] and r["year_ok"] and r["isbn_ok"]
             and r["http"] and r["http"] < 400)
    lines = [f"# WS4 spot check — {len(rows)} random records against the source\n",
             f"Seed {args.seed}. All fields agree and the URL answers: **{ok}/{len(rows)}**.\n",
             "| # | Source | Year | Title | Title | Year | ISBN | URL |",
             "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        mark = lambda b: "ok" if b else "**diff**"
        lines.append(f"| {i} | {r['source']} | {r['year'] or '—'} | {r['title'].replace('|', '/')} "
                     f"| {mark(r['title_ok'])} | {mark(r['year_ok'])} | {mark(r['isbn_ok'])} "
                     f"| [{r['http']}]({r['url']}) |")
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
