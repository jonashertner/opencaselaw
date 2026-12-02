#!/usr/bin/env python3
"""Like-for-like literature count against BGEx's LiterEx (WS4, Dec 2026).

BGEx (bgex.ch/info/quellen, 2 Dec 2026): 71,185 works from free library
catalogues and publication servers, the oldest from 1507.

This script counts OUR works the same way: every record of the scholarship
corpus, merged across sources into works by DOI, ISBN or normalised
title + year (scrapers/scholarship/works.py), then split by what a reader
can get: full text we hold, a free online copy at the source, or a
catalogue record only. A work counts in the best class any of its records
reaches.

Inputs (any combination; records are read, never written):
  --db        a built legal_scholarship.db, opened ?mode=ro&immutable=1
  --jsonl-dir shard directory(ies) (*.jsonl), e.g. shards not yet built in

Usage:
  python3 scripts/scholarship_ws4_counts.py --db output/legal_scholarship.db
  python3 scripts/scholarship_ws4_counts.py --jsonl-dir A --jsonl-dir B \
      --out docs/claude/bgex-parity-2026-12/ws4_counts.json
  python3 scripts/scholarship_ws4_counts.py --db ... --sample 25 --seed 7
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scrapers.scholarship.works import (  # noqa: E402
    ACCESS_ORDER, UnionFind, classify_access, clean_year, work_keys,
)

BGEX = {"works": 71_185, "oldest_year": 1507,
        "source": "https://bgex.ch/info/quellen", "as_of": "2026-12-02"}
DEFAULT_OUT = REPO / "docs" / "claude" / "bgex-parity-2026-12" / "ws4_counts.json"


def iter_db(db: Path):
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        cur = conn.execute(
            "SELECT pub_id, source, title, authors, year, doi, isbn, url, "
            "pdf_url, license, has_full_text, raw_metadata, pub_type "
            "FROM publications")
        for (pub_id, source, title, authors, year, doi, isbn, url, pdf_url,
             lic, hft, raw, pub_type) in cur:
            try:
                rec = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                rec = {}
            rec.update({k: v for k, v in (
                ("title", title), ("year", year), ("doi", doi), ("url", url),
                ("pdf_url", pdf_url), ("license", lic), ("pub_type", pub_type),
            ) if v is not None})
            if isbn:
                rec["isbn"] = isbn
            if authors and not rec.get("authors"):
                rec["authors"] = authors
            yield pub_id, source, rec, bool(hft)
    finally:
        conn.close()


def iter_jsonl(d: Path):
    for p in sorted(d.glob("*.jsonl")):
        with p.open(encoding="utf-8") as fh:
            for i, line in enumerate(fh):
                if not line.strip():
                    continue
                rec = json.loads(line)
                if "_removed" in rec:
                    continue
                src = rec.get("source") or p.stem
                rid = rec.get("source_record_id") or f"{p.stem}:{i}"
                yield f"{src}:{rid}", src, rec, bool(rec.get("full_text"))


def count(records, *, max_year: int) -> tuple[dict, list[dict]]:
    uf = UnionFind()
    key_owner: dict[str, int] = {}
    meta: list[dict] = []
    seen_ids: set[str] = set()
    merged_by = collections.Counter()
    for pub_id, source, rec, hft in records:
        if pub_id in seen_ids:           # same record in DB and a shard
            continue
        seen_ids.add(pub_id)
        i = uf.add()
        year = clean_year(rec.get("year"), max_year=max_year)
        meta.append({
            "pub_id": pub_id, "source": source, "year": year,
            "title": (rec.get("title") or "")[:300],
            "url": rec.get("url"), "pub_type": rec.get("pub_type"),
            "license": rec.get("license"),
            "access": classify_access(rec, has_full_text=hft, source=source),
        })
        for k in work_keys(rec, max_year=max_year):
            j = key_owner.get(k)
            if j is None:
                key_owner[k] = i
            else:
                if uf.find(i) != uf.find(j):
                    merged_by[k[0]] += 1
                uf.union(i, j)

    works: dict[int, list[int]] = collections.defaultdict(list)
    for i in range(len(meta)):
        works[uf.find(i)].append(i)

    rank = {a: n for n, a in enumerate(ACCESS_ORDER)}
    by_access = collections.Counter()
    rec_by_access = collections.Counter(m["access"] for m in meta)
    by_source = collections.Counter(m["source"] for m in meta)
    only_here = collections.Counter()           # works held by one source only
    cross_source = 0
    oldest: list[dict] = []
    for members in works.values():
        best = min((meta[i]["access"] for i in members), key=rank.__getitem__)
        by_access[best] += 1
        srcs = {meta[i]["source"] for i in members}
        if len(srcs) == 1:
            only_here[next(iter(srcs))] += 1
        else:
            cross_source += 1
        years = [meta[i]["year"] for i in members if meta[i]["year"]]
        if years:
            y = min(years)
            m = next(meta[i] for i in members if meta[i]["year"] == y)
            oldest.append({"year": y, "title": m["title"], "source": m["source"],
                           "url": m["url"], "access": best})
    oldest.sort(key=lambda r: (r["year"], r["title"]))

    n_works = len(works)
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "bgex_literex": BGEX,
        "records": len(meta),
        "works_deduplicated": n_works,
        "works_by_access": {a: by_access.get(a, 0) for a in ACCESS_ORDER},
        "records_by_access": {a: rec_by_access.get(a, 0) for a in ACCESS_ORDER},
        "merges_by_key": {"doi": merged_by["d"], "isbn": merged_by["i"],
                          "title_year": merged_by["t"]},
        "works_in_more_than_one_source": cross_source,
        "oldest_year": oldest[0]["year"] if oldest else None,
        "oldest_works": oldest[:15],
        "works_before_1507": sum(1 for r in oldest if r["year"] < 1507),
        "records_by_source": dict(by_source.most_common()),
        "works_only_in_source": dict(only_here.most_common()),
        "ahead_of_bgex": {
            "works": n_works > BGEX["works"],
            "works_margin": n_works - BGEX["works"],
            "oldest": bool(oldest) and oldest[0]["year"] < BGEX["oldest_year"],
        },
        "counting_rule": (
            "One work per cluster of records sharing a DOI, an ISBN-13, or a "
            "normalised title + publication year (title + year + first author "
            "for titles under 20 characters or 3 words and for generic titles). "
            "Access class of a work = best of its records: full_text (text held "
            "by OpenCaseLaw) > oa_link (free online copy at the source) > "
            "catalogue_only (bibliographic record only). Years outside "
            "1400..next year are treated as unknown."),
    }
    return out, meta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", type=Path, action="append", default=[])
    ap.add_argument("--jsonl-dir", type=Path, action="append", default=[])
    ap.add_argument("--out", type=Path, default=None,
                    help=f"write JSON here (e.g. {DEFAULT_OUT.relative_to(REPO)})")
    ap.add_argument("--sample", type=int, default=0,
                    help="print N random records for a spot check")
    ap.add_argument("--seed", type=int, default=20261202)
    args = ap.parse_args()
    if not args.db and not args.jsonl_dir:
        ap.error("give --db and/or --jsonl-dir")

    def records():
        for db in args.db:
            yield from iter_db(db)
        for d in args.jsonl_dir:
            yield from iter_jsonl(d)

    max_year = datetime.now(timezone.utc).year + 1
    out, meta = count(records(), max_year=max_year)
    out["inputs"] = {"db": [str(p) for p in args.db],
                     "jsonl_dir": [str(p) for p in args.jsonl_dir]}
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.out.with_suffix(".tmp")
        tmp.write_text(text + "\n", encoding="utf-8")
        tmp.replace(args.out)
    print(text if not args.sample else json.dumps(
        {k: out[k] for k in ("records", "works_deduplicated", "works_by_access",
                             "oldest_year")}, indent=2))
    if args.sample:
        rng = random.Random(args.seed)
        for m in rng.sample(meta, min(args.sample, len(meta))):
            print(json.dumps(m, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
