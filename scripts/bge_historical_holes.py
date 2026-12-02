#!/usr/bin/env python3
"""Printed BGE rulings of volumes 1-79 that DFR does not list on their own.

DFR's volume index is the only listing of the historical volumes, so a ruling it never
listed is invisible to a count against it. The printed volumes number their rulings
(per volume part: "110. Urteil vom 27. Dezember 1893"), and every DFR scan is the page
range a listed ruling is printed on, in double-page spreads: a ruling printed between two
listed ones usually stands, in whole or in part, inside a neighbour's scan.

This script
  1. reads each held ruling's own serial number (its header, bge_historical_segment);
  2. finds the serial numbers missing between two consecutive held rulings of a volume part;
  3. reads the scans of the two neighbours (text layer, www.fallrecht.ch) and looks for a
     ruling header with a missing serial number, and the printed page it stands on.

A missing serial found as a header in a neighbour's scan is a confirmed hole: printed,
on a scan DFR publishes, but not in its index and so not in our corpus (nor in BGEx's).
A missing serial not found is listed as unconfirmed (an OCR-garbled serial, a ruling on
pages no neighbour scan covers, or numbering the volume skips).

Read-only towards production: input is a parquet/JSONL/DB copy, scans are cached.

Usage:
    python scripts/bge_historical_holes.py --input bge.parquet --cache /tmp/dfr_pdf \
        --out docs/claude/bgex-parity-2026-12/bge_historical_holes.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bge_historical_ocr_audit import FALLRECHT, UA, dfr_code, fetch_pdf, load_historical  # noqa: E402
from bge_historical_segment import page_marks, ruling_headers  # noqa: E402

MAX_GAP = 6  # a wider jump is a numbering restart or a misread serial, not a hole


def own_serial(text: str) -> int | None:
    hs = ruling_headers(text[:1500])
    return hs[0].serial if hs and hs[0].pos < 400 else None


def find_gaps(rows: list[dict]) -> list[dict]:
    parts: dict[tuple[int, str], list[tuple[int, int | None]]] = defaultdict(list)
    for r in rows:
        parts[(r["volume"], r["section"])].append((r["page"], own_serial(r["full_text"])))
    gaps = []
    for (v, sec), lst in sorted(parts.items()):
        lst.sort()
        known = [(p, s) for p, s in lst if s is not None]
        for (p1, s1), (p2, s2) in zip(known, known[1:]):
            unknown_between = sum(1 for p, s in lst if p1 < p < p2 and s is None)
            missing = s2 - s1 - 1 - unknown_between
            if 0 < missing <= MAX_GAP and s2 > s1:
                gaps.append({"volume": v, "part": sec, "after": [p1, s1], "before": [p2, s2],
                             "missing_serials": list(range(s1 + 1, s2)),
                             "unknown_rows_between": unknown_between})
    return gaps


def check_gap(gap: dict, cache: Path, session) -> dict:
    import fitz
    found = {}
    for page, _serial in (gap["after"], gap["before"]):
        code = dfr_code(gap["volume"], gap["part"], page)
        pdf = fetch_pdf(code, cache, session)
        if pdf is None:
            continue
        text = "\n".join(p.get_text() for p in fitz.open(pdf))
        marks = page_marks(text, page - 1 if gap["after"][0] == page else gap["after"][0])
        for h in ruling_headers(text):
            if h.serial in gap["missing_serials"] and h.serial not in found:
                printed_page = None
                for off, n in marks:
                    if off <= h.pos:
                        printed_page = n
                line = text[h.pos:h.pos + 160].split("\n")
                found[h.serial] = {"scan": FALLRECHT.format(code=code), "printed_page": printed_page,
                                   "strong": h.strong, "header": " ".join(line[:2]).strip()}
    return {**gap, "found": {str(k): v for k, v in sorted(found.items())},
            "unconfirmed": [s for s in gap["missing_serials"] if s not in found]}


def main(argv: list[str] | None = None) -> int:
    import requests
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    args.cache.mkdir(parents=True, exist_ok=True)
    rows = load_historical(args.input)
    gaps = find_gaps(rows)
    session = requests.Session()
    session.headers["User-Agent"] = UA
    checked = [check_gap(g, args.cache, session) for g in gaps]
    confirmed = [{"volume": c["volume"], "part": c["part"], "serial": int(s), **f}
                 for c in checked for s, f in c["found"].items()]
    out = {
        "rows": len(rows),
        "rows_without_own_serial": sum(1 for r in rows if own_serial(r["full_text"]) is None),
        "gaps": len(gaps),
        "missing_serials": sum(len(g["missing_serials"]) for g in gaps),
        "confirmed_holes": len(confirmed),
        "unconfirmed": sum(len(c["unconfirmed"]) for c in checked),
        "holes": confirmed,
        "detail": checked,
    }
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    tmp.replace(args.out)
    print(f"{out['gaps']} gaps, {out['missing_serials']} missing serials, "
          f"{out['confirmed_holes']} confirmed in a neighbour's scan", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
