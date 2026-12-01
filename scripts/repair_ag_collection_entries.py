#!/usr/bin/env python3
"""
repair_ag_collection_entries.py — cut each Aargau Leitentscheid down to its own
entry of the yearbook.

Why (Mnemosyne report 2026-11-30): ag.ch serves a published ruling as the PDF of
its yearbook pages (AGVE, the courts' collections), and a page holds the end of
the previous entry or the start of the next. Zivilgericht AG ZOR.2014.81 ends
with "51 Art. 570 Abs. 3 ZGB, Art. 59 Abs. 2 lit. a ZPO. Ausschlagung der
Erbschaft …" and the start of ZBE.2013.5; its statutes field (built from the
text) names Art. 570 ZGB and Art. 59 ZPO, and a quotation from the end of the
text comes from another ruling. Counted 2026-11-30 on the HF mirror: 132 rows
with a unique own entry among two or more (131 with a foreign tail, 2 with a
foreign head), 2 where no single entry names the docket (left alone).

Rule (scrapers/cantonal/ag_gerichte.own_collection_entry, which the scraper
now applies to every new PDF): the entries are the line-leading collection
numbers in consecutive order, each followed within 1,500 characters by its
trailer "Aus dem Entscheid … (<docket>)". The row keeps the one entry whose
trailer names its own docket; nothing else changes.

Per changed row: full_text = the own entry, cited_decisions re-extracted from
it, and a `text_trim` stamp {method, at, from_len, to_len, head, tail} holding
the removed text verbatim, so the cut is exactly reversible. Dedup keys
(court, docket, date) are untouched.

Writing: every temp file (<shard>.tmp) is written and checked first (same line
count; only full_text / cited_decisions / text_trim differ), then each shard is
hard-linked to <shard>.bak-agtrim-<UTC date> (no *.jsonl name, so the build
never reads it) and replaced atomically. Idempotent: a second run changes
nothing. Run while nothing appends to the shards (after the 01:00 UTC scrape,
before the 03:30 build).

Usage:
    python3 scripts/repair_ag_collection_entries.py output/decisions/ag_gerichte.jsonl \
        output/decisions/es_ag_gerichte.jsonl --examples 5          # dry run
    python3 scripts/repair_ag_collection_entries.py ... --apply
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import extract_citations  # noqa: E402
from scrapers.cantonal.ag_gerichte import own_collection_entry  # noqa: E402

METHOD = "ag_collection_own_entry_2026_11_30"
CHANGED_FIELDS = {"full_text", "cited_decisions", "text_trim"}


def decide(rec: dict) -> tuple[str, tuple[int, int] | None]:
    if not str(rec.get("decision_id") or "").startswith(("ag_", "es_ag_")) and rec.get("canton") != "AG":
        return "not_ag", None
    text = rec.get("full_text") or ""
    span = own_collection_entry(text, rec.get("docket_number"))
    if not span:
        return "unchanged", None
    return "trimmed", span


def apply_change(rec: dict, span: tuple[int, int], now: str) -> dict:
    text = rec["full_text"]
    start, end = span
    own = text[start:end].strip()
    out = dict(rec)
    out["full_text"] = own
    out["cited_decisions"] = extract_citations(own) if len(own) > 200 else []
    out["text_trim"] = {"method": METHOD, "at": now, "from_len": len(text), "to_len": len(own),
                        "head": text[:start], "tail": text[end:],
                        **({"prev": rec["text_trim"]} if rec.get("text_trim") else {})}
    return out


def _write_tmp(shard: Path, now: str, counts: Counter, examples: list, n_examples: int) -> Path:
    tmp = shard.with_name(shard.name + ".tmp")
    with shard.open(encoding="utf-8") as src, tmp.open("w", encoding="utf-8") as dst:
        for line in src:
            if not line.strip():
                dst.write(line)
                continue
            rec = json.loads(line)
            reason, span = decide(rec)
            counts[reason] += 1
            if span:
                new = apply_change(rec, span, now)
                if len(examples) < n_examples:
                    examples.append((rec["decision_id"], len(rec["full_text"]), len(new["full_text"]),
                                     new["full_text"][-120:].replace("\n", " | ")))
                dst.write(json.dumps(new, ensure_ascii=False) + "\n")
            else:
                dst.write(line if line.endswith("\n") else line + "\n")
    return tmp


def _check_tmp(shard: Path, tmp: Path) -> int:
    """Same line count, and only the repair's fields differ. Returns the number
    of changed lines."""
    changed = 0
    with shard.open(encoding="utf-8") as a, tmp.open(encoding="utf-8") as b:
        for la, lb in zip(a, b, strict=True):
            if la == lb or la.rstrip("\n") == lb.rstrip("\n"):
                continue
            ra, rb = json.loads(la), json.loads(lb)
            diff = {k for k in set(ra) | set(rb) if ra.get(k) != rb.get(k)}
            if not diff <= CHANGED_FIELDS:
                raise SystemExit(f"{tmp}: unexpected change in {sorted(diff - CHANGED_FIELDS)} "
                                 f"for {ra.get('decision_id')}")
            changed += 1
    return changed


def run(shards: list[Path], apply: bool, n_examples: int = 0) -> Counter:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    total = Counter()
    tmps = []
    for shard in shards:
        counts, examples = Counter(), []
        tmp = _write_tmp(shard, now, counts, examples, n_examples)
        changed = _check_tmp(shard, tmp)
        if changed != counts["trimmed"]:
            raise SystemExit(f"{shard}: {changed} changed lines, {counts['trimmed']} planned")
        print(f"{shard}: {dict(counts)}", flush=True)
        for e in examples:
            print("   ", e)
        total.update(counts)
        tmps.append((shard, tmp, counts["trimmed"]))
    if not apply:
        for _, tmp, _ in tmps:
            tmp.unlink()
        print(f"dry run: {total['trimmed']} rows would be trimmed (nothing written)")
        return total
    stamp = time.strftime("%Y%m%d", time.gmtime())
    for shard, tmp, n in tmps:
        if not n:
            tmp.unlink()
            continue
        mode = stat.S_IMODE(shard.stat().st_mode)
        os.chmod(tmp, mode)
        backup = shard.with_name(f"{shard.name}.bak-agtrim-{stamp}")
        if not backup.exists():
            os.link(shard, backup)
        os.replace(tmp, shard)
        print(f"{shard}: {n} rows trimmed; backup {backup.name}", flush=True)
    return total


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("shards", nargs="+", type=Path)
    ap.add_argument("--apply", action="store_true", help="rewrite the shards (default: dry run)")
    ap.add_argument("--examples", type=int, default=0, help="print this many trimmed rows per shard")
    args = ap.parse_args(argv)
    run(args.shards, args.apply, args.examples)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
