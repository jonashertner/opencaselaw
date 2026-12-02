#!/usr/bin/env python3
"""Statutes in force, counted the way bgex.ch counts them, canton by canton.

BGEx's NormEx (https://bgex.ch/sr/suche, read 2026-12-02) counts each act
in force once whatever the number of its languages: 5,343 federal acts
(the SR) + 18,303 cantonal = 23,646. This script counts our statutes.db
and cantonal_laws.db on the same rule and writes the comparison:

- an act is one law id (`lexfind_id`), all its language rows together;
- only acts in force (`is_active = 1`; statutes.db holds only those);
- VD's "actes mineurs" (commencement orders, credit decrees, ...) are
  counted, as BGEx counts them, and also reported separately so the
  figure without them is on record too.

Language versions are reported as a second measure (BGEx's search shows
16,212 German, 12,155 French, 5,965 Italian).

Read-only (`mode=ro&immutable=1`). Small DBs, not decisions.db.

    python3 scripts/bgex_parity_statute_counts.py \\
        --cantonal output/cantonal_laws.db --statutes output/statutes.db \\
        --out docs/claude/bgex-parity-2026-12/ws3_counts.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

# bgex.ch/sr/suche filter counts, 2026-12-02.
BGEX_AS_OF = "2026-12-02"
BGEX_FEDERAL = 5343
BGEX_CANTONS = {
    "ZH": 943, "BE": 712, "LU": 630, "UR": 379, "SZ": 426, "OW": 516, "NW": 401,
    "GL": 489, "ZG": 690, "FR": 811, "SO": 540, "BS": 1039, "BL": 860, "SH": 432,
    "AR": 332, "AI": 421, "SG": 731, "GR": 419, "AG": 463, "TG": 461, "TI": 622,
    "VD": 2754, "VS": 693, "NE": 823, "GE": 862, "JU": 854,
}
BGEX_LANGUAGES = {"de": 16212, "fr": 12155, "it": 5965}
MINOR = "%acte mineur%"


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)


def cantonal_counts(path: Path) -> dict:
    con = _ro(path)
    try:
        acts = dict(con.execute(
            "SELECT canton, COUNT(DISTINCT lexfind_id) FROM laws WHERE is_active = 1 "
            "GROUP BY canton"))
        minor = dict(con.execute(
            "SELECT canton, COUNT(DISTINCT lexfind_id) FROM laws WHERE is_active = 1 "
            "AND COALESCE(category, '') LIKE ? GROUP BY canton", (MINOR,)))
        langs = dict(con.execute(
            "SELECT language, COUNT(*) FROM laws WHERE is_active = 1 GROUP BY language"))
        sources = dict(con.execute(
            "SELECT canton || ':' || COALESCE(text_source, '?'), COUNT(*) FROM laws "
            "WHERE is_active = 1 GROUP BY 1"))
    finally:
        con.close()
    return {"acts": acts, "minor": minor, "languages": langs, "sources": sources}


def federal_counts(path: Path) -> dict:
    con = _ro(path)
    try:
        acts = con.execute("SELECT COUNT(*) FROM laws").fetchone()[0]
        langs = dict(con.execute(
            "SELECT lang, COUNT(DISTINCT sr_number) FROM articles GROUP BY lang"))
    finally:
        con.close()
    return {"acts": acts, "languages": langs}


def compare(cant: dict, fed: dict) -> dict:
    rows = []
    for c in sorted(BGEX_CANTONS):
        ours = cant["acts"].get(c, 0)
        minor = cant["minor"].get(c, 0)
        rows.append({"canton": c, "ours": ours, "ours_without_minor": ours - minor,
                     "minor": minor, "bgex": BGEX_CANTONS[c], "delta": ours - BGEX_CANTONS[c]})
    ours_c = sum(r["ours"] for r in rows)
    minor_c = sum(r["minor"] for r in rows)
    bgex_c = sum(BGEX_CANTONS.values())
    lang_total = {k: cant["languages"].get(k, 0) + fed["languages"].get(k, 0)
                  for k in sorted(set(cant["languages"]) | set(fed["languages"]))}
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rule": "acts in force, each counted once across its languages",
        "bgex_as_of": BGEX_AS_OF,
        "federal": {"ours": fed["acts"], "bgex": BGEX_FEDERAL, "delta": fed["acts"] - BGEX_FEDERAL},
        "cantonal": {"ours": ours_c, "ours_without_minor": ours_c - minor_c, "minor": minor_c,
                     "bgex": bgex_c, "delta": ours_c - bgex_c},
        "total": {"ours": fed["acts"] + ours_c,
                  "ours_without_minor": fed["acts"] + ours_c - minor_c,
                  "bgex": BGEX_FEDERAL + bgex_c,
                  "delta": fed["acts"] + ours_c - BGEX_FEDERAL - bgex_c},
        "cantons_behind": [r["canton"] for r in rows if r["delta"] < 0],
        "by_canton": rows,
        "language_versions": {"ours": lang_total, "bgex": BGEX_LANGUAGES},
        "cantonal_text_sources": cant["sources"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--cantonal", type=Path, default=Path("output/cantonal_laws.db"))
    ap.add_argument("--statutes", type=Path, default=Path("output/statutes.db"))
    ap.add_argument("--federal-json", type=Path,
                    help="federal counts as JSON {acts, languages} instead of --statutes "
                         "(a rehearsal without a copy of the 1.3 GB statutes.db)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    fed = (json.loads(args.federal_json.read_text(encoding="utf-8")) if args.federal_json
           else federal_counts(args.statutes))
    result = compare(cantonal_counts(args.cantonal), fed)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    t = result["total"]
    print(f"federal {result['federal']['ours']} vs {BGEX_FEDERAL}; "
          f"cantonal {result['cantonal']['ours']} vs {result['cantonal']['bgex']}; "
          f"total {t['ours']} vs {t['bgex']} ({t['delta']:+d}); "
          f"without VD minor acts {t['ours_without_minor']}")
    behind = result["cantons_behind"]
    print("cantons behind:", ", ".join(behind) if behind else "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
