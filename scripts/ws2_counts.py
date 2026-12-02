#!/usr/bin/env python3
"""WS2 counts for the BGEx-parity scoreboard, from the built sidecars.

    python scripts/ws2_counts.py --versions-db output/statute_versions.db \\
        [--as-db output/amtliche_sammlung.db] --out docs/claude/bgex-parity-2026-12/ws2_counts.json

Reads the DBs read-only (mode=ro&immutable=1). Counts:
  * statute versions: dated texts (editions) per tier and language, acts
    with at least one dated text, editions per act, and for the big four
    (ZGB 210, OR 220, SchKG 281.1, StGB 311.0) the earliest dated text and
    the earliest verbatim one;
  * Amtliche Sammlung (when --as-db is given): publications per year.
"""
from __future__ import annotations

import argparse
import collections
import datetime as _dt
import json
import os
import sqlite3
from pathlib import Path

BIG_FOUR = {"210": "ZGB", "220": "OR", "281.1": "SchKG", "311.0": "StGB"}


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)


def versions_counts(db: Path) -> dict:
    c = _ro(db)
    by_tier = collections.defaultdict(dict)
    for tier, lang, n in c.execute(
            "SELECT tier, lang, COUNT(*) FROM editions GROUP BY tier, lang"):
        by_tier[tier][lang] = n
    tied = c.execute(
        "SELECT tier, COUNT(*) FROM editions WHERE work_uri IS NOT NULL GROUP BY tier").fetchall()
    # An act = a Fedlex work; an untied BS act counts under its BAR file.
    per_act = collections.Counter()
    for key, n in c.execute(
            "SELECT COALESCE(work_uri, bar_file), COUNT(DISTINCT date_applicability) "
            "FROM editions WHERE lang = 'de' GROUP BY 1"):
        per_act[key] = n
    hist = collections.Counter()
    for n in per_act.values():
        hist["1" if n == 1 else "2-4" if n < 5 else "5-9" if n < 10 else "10-24" if n < 25 else "25+"] += 1
    fedlex_dates = c.execute("SELECT COUNT(*) FROM consolidation_dates").fetchone()[0]
    big = {}
    for sr, abbr in BIG_FOUR.items():
        rows = c.execute(
            "SELECT tier, MIN(stand_date), COUNT(DISTINCT date_applicability) FROM editions "
            "WHERE work_uri IN (SELECT work_uri FROM work_srs WHERE sr = ?) AND lang = 'de' "
            "GROUP BY tier", (sr,)).fetchall()
        tiers = {t: {"earliest": d, "dated_texts": n} for t, d, n in rows}
        all_dates = c.execute(
            "SELECT COUNT(*) FROM consolidation_dates WHERE work_uri IN "
            "(SELECT work_uri FROM work_srs WHERE sr = ?)", (sr,)).fetchone()[0]
        big[abbr] = {
            "sr": sr,
            "tiers": tiers,
            "earliest_dated_text": min((v["earliest"] for v in tiers.values()), default=None),
            "earliest_verbatim_text": (tiers.get("fedlex_xml") or {}).get("earliest"),
            "fedlex_dated_consolidations": all_dates,
        }
    meta = dict(c.execute("SELECT key, value FROM meta"))
    c.close()
    return {
        "built_at": meta.get("built_at"),
        "listing_collected_at": meta.get("listing_collected_at"),
        "editions_by_tier_and_language": by_tier,
        "editions_tied_to_a_fedlex_work": dict(tied),
        "acts_with_a_dated_text_de": len(per_act),
        "dated_texts_per_act_de": dict(sorted(hist.items())),
        "fedlex_dated_consolidations_listed": fedlex_dates,
        "big_four": big,
        "counting_rule": (
            "An edition is one dated text of one act in one language: a Fedlex "
            "consolidation with an XML file (verbatim), or the act's text in the "
            "Bereinigte Sammlung as of 1 January 1948 (OCR). Fedlex consolidations "
            "with no file are listed but not counted as texts."),
    }


def as_counts(db: Path) -> dict:
    c = _ro(db)
    per_year = dict(c.execute("SELECT year, COUNT(*) FROM publications GROUP BY year ORDER BY year"))
    total = sum(per_year.values())
    c.close()
    return {"publications_total": total, "publications_by_year": per_year}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--versions-db", type=Path)
    ap.add_argument("--as-db", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    out = {"generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "bgex_reference": {"as_publications_since_1948": 45490,
                              "statute_history": "ZGB/OR/SchKG/StGB since 1947, OR since 1881"}}
    if args.versions_db:
        out["statute_versions"] = versions_counts(args.versions_db)
    if args.as_db:
        out["amtliche_sammlung"] = as_counts(args.as_db)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, args.out)
    print(json.dumps(out, ensure_ascii=False, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
