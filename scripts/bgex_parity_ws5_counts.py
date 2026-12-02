#!/usr/bin/env python3
"""Federal Supreme Court holdings counted the way BGEx counts them (WS5 of the BGEx parity programme).

BGEx (bgex.ch/info/quellen, 2 Dec 2026): 214,556 Federal Supreme Court documents =
34,449 BGE (volumes 1-152, since 1875) + 180,107 other judgments since 2000, with
8,059 BGE of 1996 on deduplicated against the judgments. This script counts ours on
the same rules:

* BGE: one per (volume, part, first page), volumes 1-152, Ia/Ib as printed; set
  against the publishers' own volume listings (``bge_toc.json`` from
  scripts/bge_toc_census.py), with every listed ruling we lack and every ruling we
  hold that the listing lacks.
* BGer: one per judgment = (normalised docket, decision date). The docket is normalised
  so that "B 100/00" and "B_100/2000" (the EVG dual ids) and the "-D<date>" second-ruling
  ids fold to one judgment. Set per year against the court's own AZA totals
  (``bger_aza_census.json`` from scripts/bger_aza_census.py).
* Overlap: a judgment counts as published as BGE when a BGE names its docket in the
  Urteilskopf (volumes 128-) or, failing that, when a BGE of the same date shares most of
  its 8-word shingles with it (volumes 126-127 print no docket).
* Like for like: BGE + judgments since 2000 not published as BGE.

Input: parquet files of the HuggingFace mirror, JSONL shards, or a COPY of decisions.db
(opened mode=ro&immutable=1). Never point --db at the live production file while
opencaselaw-publish is active (CLAUDE.md invariant 9): the script refuses when it can see
that unit running.

Usage:
    python scripts/bgex_parity_ws5_counts.py --bge data/bge.parquet --bger data/bger.parquet \
        --toc docs/claude/bgex-parity-2026-12/bge_toc.json \
        --aza docs/claude/bgex-parity-2026-12/bger_aza_census.json \
        --out docs/claude/bgex-parity-2026-12/ws5_counts.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

BGEX = {
    "as_of": "2026-12-02",
    "source": "https://bgex.ch/info/quellen",
    "federal_supreme_court_total": 214_556,
    "bge_volumes_1_152": 34_449,
    "bger_other_since_2000": 180_107,
    "bge_1996_deduplicated": 8_059,
    "bge_pre_1954": 13_533,
    "kantex_decisions": 622_154,
    "kantex_bodies": 141,
}

BGE_RE = re.compile(r"^(?:BGE[ _])?(\d+)[ _](IA|IB|Ia|Ib|I|II|III|IV|V)[ _](\d+)$")
DOCKET_RE = re.compile(r"^\s*([0-9]*[A-Z]+)[\s._]*(\d+)\s*/\s*(\d{2,4})\s*$")
# a BGer docket as printed in a BGE Urteilskopf: 4A_47/2016, 5P.323/1999, B 100/00, I 345/02
HEADER_DOCKET_RE = re.compile(
    r"\b(\d{1,2}[A-Z]{1,2}[_.]\d{1,5}/(?:19|20)\d\d|[A-Z]{1,2}[ _]\d{1,5}/\d{2}(?:\d{2})?)\b")


def bge_key(docket: str) -> tuple[int, str, int] | None:
    m = BGE_RE.match((docket or "").strip())
    if not m:
        return None
    return int(m[1]), m[2].upper(), int(m[3])


def docket_key(docket: str) -> str | None:
    """'B 100/00', 'B_100/2000', 'B.100/2000' -> 'B|100|2000'."""
    m = DOCKET_RE.match((docket or "").upper())
    if not m:
        return None
    y = m[3]
    if len(y) == 2:
        y = ("20" if int(y) < 30 else "19") + y
    return f"{m[1]}|{int(m[2])}|{y}"


# --------------------------------------------------------------------------- input

def read_rows(path: Path | None, db: Path | None, courts: tuple[str, ...], cols: list[str]):
    if db is not None:
        con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
        con.row_factory = sqlite3.Row
        q = (f"SELECT {', '.join(cols)} FROM decisions WHERE court IN "
             f"({','.join('?' * len(courts))})")
        for r in con.execute(q, courts):
            yield dict(r)
        return
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq
        pf = pq.ParquetFile(path)
        have = [c for c in cols if c in pf.schema_arrow.names]
        for batch in pf.iter_batches(columns=have, batch_size=5000):
            for r in batch.to_pylist():
                if r.get("court") in courts:
                    yield r
        return
    with path.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("court") in courts:
                yield {c: r.get(c) for c in cols}


def publish_active() -> bool:
    try:
        out = subprocess.run(["systemctl", "is-active", "opencaselaw-publish"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False
    return out in ("active", "activating")


# --------------------------------------------------------------------------- BGE

def count_bge(rows: list[dict], toc: dict | None) -> dict:
    ours: dict[int, set[tuple[str, int]]] = defaultdict(set)
    unparsed = []
    for r in rows:
        k = bge_key(r["docket_number"])
        if k is None:
            unparsed.append(r["docket_number"]); continue
        ours[k[0]].add((k[1], k[2]))
    per_volume = {}
    holes, extras = [], []
    for v in sorted(set(ours) | {int(x) for x in (toc or {}).get("volumes", {})}):
        listed = set()
        if toc and str(v) in toc["volumes"]:
            for part, pages in toc["volumes"][str(v)]["parts"].items():
                listed |= {(part.upper(), p) for p in pages}
        have = ours.get(v, set())
        miss = sorted(listed - have) if listed else []
        extra = sorted(have - listed) if listed else []
        holes += [f"BGE {v} {p} {pg}" for p, pg in miss]
        extras += [f"BGE {v} {p} {pg}" for p, pg in extra]
        per_volume[v] = {"ours": len(have), "listed": len(listed) if listed else None,
                         "missing": len(miss), "not_listed": len(extra)}
    tot = lambda lo, hi, k: sum(x[k] or 0 for v, x in per_volume.items() if lo <= v <= hi)  # noqa: E731
    return {
        "rows": len(rows), "unparsed": unparsed[:20],
        "ours_total": tot(1, 999, "ours"), "listed_total": tot(1, 999, "listed"),
        "ours_vol_1_79": tot(1, 79, "ours"), "listed_vol_1_79": tot(1, 79, "listed"),
        "ours_vol_80_on": tot(80, 999, "ours"), "listed_vol_80_on": tot(80, 999, "listed"),
        "missing": holes, "not_listed": extras,
        "per_volume": per_volume,
    }


# --------------------------------------------------------------------------- BGer

def shingles(text: str, n: int = 8) -> set[int]:
    w = re.findall(r"\w+", (text or "").lower())
    return {hash(" ".join(w[i:i + n])) for i in range(0, max(0, len(w) - n + 1))}


def count_bger(bger: list[dict], bge: list[dict], aza: dict | None) -> dict:
    judgments: dict[tuple[str, str], list[str]] = defaultdict(list)
    unparsed = 0
    for r in bger:
        k = docket_key(r["docket_number"])
        if k is None:
            unparsed += 1
            k = r["docket_number"]
        judgments[(k, r["decision_date"] or "")].append(r["decision_id"])
    by_docket: dict[str, list[tuple[str, str]]] = defaultdict(list)
    by_date: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key in judgments:
        by_docket[key[0]].append(key); by_date[key[1]].append(key)

    # ---- overlap with BGE
    text_of = {r["decision_id"]: r.get("full_text") or "" for r in bger}
    published: dict[tuple[str, str], str] = {}
    how = Counter()
    unmatched_bge = []
    for r in bge:
        k = bge_key(r["docket_number"])
        date = r.get("decision_date") or ""
        if k is None or k[0] < 122 or date < "2000-01-01":
            continue
        ref = f"BGE {k[0]} {k[1]} {k[2]}"
        cands = []
        for d in filter(None, [r.get("docket_number_2")] +
                        HEADER_DOCKET_RE.findall((r.get("full_text") or "")[:800])):
            dk = docket_key(d)
            if dk and dk in by_docket:
                cands += by_docket[dk]
        if cands:
            # several rulings under one docket: the one of the BGE's date, else the nearest
            best = min(cands, key=lambda j: (j[1] != date, abs(_days(j[1]) - _days(date))))
            published.setdefault(best, ref); how["docket"] += 1
            continue
        sh = shingles((r.get("full_text") or "")[-6000:])
        best, score = None, 0.0
        for j in by_date.get(date, []):
            t = text_of.get(judgments[j][0], "")
            if not t or not sh:
                continue
            s = len(sh & shingles(t)) / len(sh)
            if s > score:
                best, score = j, s
        if best is not None and score >= 0.3:
            published.setdefault(best, ref); how["text"] += 1
        else:
            unmatched_bge.append(ref)

    years = Counter(k[1][:4] for k in judgments)
    since = {k for k in judgments if k[1] >= "2000-01-01"}
    not_bge_since = since - set(published)
    out = {
        "rows": len(bger), "unparsed_dockets": unparsed,
        "judgments": len(judgments), "surplus_rows_folded": len(bger) - len(judgments),
        "judgments_before_2000": len(judgments) - len(since),
        "judgments_since_2000": len(since),
        "published_as_bge": len(published), "overlap_matched_by": dict(how),
        "bge_since_2000_without_bger_twin": len(unmatched_bge),
        "bge_without_twin_sample": unmatched_bge[:50],
        "judgments_since_2000_not_bge": len(not_bge_since),
        "by_year": {y: {"ours": n} for y, n in sorted(years.items())},
    }
    if aza:
        per_year: Counter = Counter()
        for label, n in aza["counts"].items():
            per_year[label[:4]] += n or 0
        for y, n in per_year.items():
            out["by_year"].setdefault(y, {"ours": 0})["aza"] = n
        for y, d in out["by_year"].items():
            if "aza" in d:
                d["ours_minus_aza"] = d["ours"] - d["aza"]
        out["aza_total"] = sum(per_year.values())
        out["aza_months"] = {k: {"aza": v} for k, v in aza["counts"].items()}
        months = Counter(k[1][:7] for k in judgments)
        for m, d in out["aza_months"].items():
            d["ours"] = months.get(m, 0)
            d["ours_minus_aza"] = d["ours"] - (d["aza"] or 0)
    return out


def _days(iso: str) -> int:
    try:
        return dt.date.fromisoformat(iso).toordinal()
    except ValueError:
        return 0


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bge", type=Path, help="bge parquet/jsonl (with bge_historical rows)")
    ap.add_argument("--bger", type=Path, help="bger parquet/jsonl")
    ap.add_argument("--db", type=Path, help="a COPY of decisions.db instead of --bge/--bger")
    ap.add_argument("--toc", type=Path)
    ap.add_argument("--aza", type=Path)
    ap.add_argument("--bodies", type=Path, help="bodies count JSON from scripts/count_deciding_bodies.py")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.db and publish_active():
        print("opencaselaw-publish is active: run against a copy or after the build", file=sys.stderr)
        return 2

    bge_cols = ["decision_id", "court", "docket_number", "docket_number_2", "decision_date", "full_text"]
    bger_cols = ["decision_id", "court", "docket_number", "decision_date", "full_text"]
    bge = list(read_rows(args.bge, args.db, ("bge", "bge_historical"), bge_cols))
    bger = list(read_rows(args.bger, args.db, ("bger",), bger_cols))
    toc = json.loads(args.toc.read_text()) if args.toc else None
    aza = json.loads(args.aza.read_text()) if args.aza else None

    b = count_bge(bge, toc)
    g = count_bger(bger, bge, aza)
    sum_rule = b["ours_total"] + g["judgments_since_2000"]
    net_rule = b["ours_total"] + g["judgments_since_2000_not_bge"]
    bgex_total = BGEX["federal_supreme_court_total"]
    bgex_net = bgex_total - BGEX["bge_1996_deduplicated"]
    out = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {k: str(v) for k, v in vars(args).items() if v is not None and k != "out"},
        "bgex": BGEX,
        "like_for_like": {
            # BGEx's total is exactly BGE + judgments since 2000 (34,449 + 180,107 = 214,556):
            # the 8,059 BGE it calls deduplicated are not subtracted from it.
            "rule_bgex_sum": {
                "rule": "BGE vol. 1-152 + every BGer judgment since 2000 (one per docket and date), "
                        "the arithmetic of BGEx's own total",
                "ours": sum_rule, "bgex": bgex_total, "lead": sum_rule - bgex_total,
            },
            "rule_net_of_overlap": {
                "rule": "BGE vol. 1-152 + BGer judgments since 2000 not published as BGE; "
                        "BGEx's total less the 8,059 BGE it says it deduplicated",
                "ours": net_rule, "bgex": bgex_net, "lead": net_rule - bgex_net,
            },
            "ours_bge": b["ours_total"], "bgex_bge": BGEX["bge_volumes_1_152"],
            "ours_bge_vol_1_79": b["ours_vol_1_79"], "bgex_bge_pre_1954": BGEX["bge_pre_1954"],
            "ours_bge_vol_80_on": b["ours_vol_80_on"],
            "bgex_bge_vol_80_on": BGEX["bge_volumes_1_152"] - BGEX["bge_pre_1954"],
            "ours_bger_since_2000": g["judgments_since_2000"],
            "bgex_bger_since_2000": BGEX["bger_other_since_2000"],
            "court_aza_since_2000": g.get("aza_total"),
            "ours_bger_published_as_bge": g["published_as_bge"],
            "bgex_bge_deduplicated": BGEX["bge_1996_deduplicated"],
            "ours_bger_before_2000": g["judgments_before_2000"],
        },
        "bge": b,
        "bger": g,
    }
    if args.bodies:
        out["bodies"] = json.loads(args.bodies.read_text())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    tmp.replace(args.out)
    lf = out["like_for_like"]["rule_bgex_sum"]
    nf = out["like_for_like"]["rule_net_of_overlap"]
    print(f"like for like: ours {lf['ours']:,} vs BGEx {lf['bgex']:,} ({lf['lead']:+,}); "
          f"net of overlap {nf['ours']:,} vs {nf['bgex']:,} ({nf['lead']:+,}); "
          f"BGE {b['ours_total']:,} (listed {b['listed_total']:,}, missing {len(b['missing'])}); "
          f"BGer since 2000 not BGE {g['judgments_since_2000_not_bge']:,}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
