#!/usr/bin/env python3
"""
repair_zg_gvp_entries.py — cut each Zug GVP decision down to its own entry of
the yearbook, and complete the entries whose PDF misses part of them.

Why (2026-12-20): DecWork (bgs.zg.ch / decwork.zg.ch) serves a GVP decision as
a page range of the printed yearbook, split out whole page by whole page, and
scrapers/cantonal/zg_gvp.py stored the whole range. Measured on the HF mirror
(voilaj/swiss-caselaw @ 475c8cce, 1,354 GVP rows under seven ZG court codes):
903 rows carry another entry's text before and/or after their own (head only
267, tail only 299, both 337; S 2023 6-8 opens with the end of S 2022 38 and
closes with a BGFA regeste). 52 of them also lack part of their own entry
because DecWork's page range starts or ends one entry off (BZ 2011 101 holds
the end of its own entry and the start of the next one; its opening pages sit
in other decrees' PDFs).

Rule (scrapers/cantonal/zg_gvp.own_gvp_entry, which the scraper now applies to
every new PDF): the entry starts at its regeste (the court-authored
guidance_summary, printed under the entry's heading) widened over its heading
lines, and ends with its signature (deciding body + decision date, or the
printed docket) and the trailer lines after it. A side is cut only when what
lies beyond is demonstrably another entry. Where the own PDF holds only part of
the entry, the entry is cut from the volume reassembled out of all GVP rows of
the same publication year (entry_from_volume: every printed page once, pages
two PDFs disagree on dropped, no gap allowed inside the entry).

Per changed row: full_text = the own entry, cited_decisions re-extracted from
it, and a `text_trim` stamp {method, at, from_len, to_len, ...} that makes the
change reversible: a slice keeps the removed `head` and `tail` verbatim
(head + full_text + tail == the old full_text, byte for byte), a
recovery from the volume keeps the whole `original` text. Dedup keys (court,
docket, date) are untouched. Rows already stamped by this method are skipped
(idempotent).

Left alone: born-digital PDFs (published 2026 on, no page numbers), the 54
"(cid:N)" glyph rows of the 2006/2007 volumes, the Datenschutzstelle notes (no
regeste, no dated signature), and any row whose entry cannot be located.

Writing: as scripts/repair_ag_collection_entries.py — a temp file per shard,
checked (same line count; only full_text / cited_decisions / text_trim differ),
then the shard is hard-linked to <shard>.bak-zggvp-<UTC date> (no *.jsonl
name, so the build never reads it) and replaced atomically. Run while nothing
appends to the shard (after the 01:00 UTC scrape, before the 03:30 build).

Usage:
    python3 scripts/repair_zg_gvp_entries.py output/decisions/zg_gvp.jsonl \
        --examples 5 --report /tmp/zg_gvp_repair.jsonl         # dry run
    python3 scripts/repair_zg_gvp_entries.py output/decisions/zg_gvp.jsonl --apply
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import extract_citations
from scrapers.cantonal.zg_gvp import (
    assemble_pages,
    entry_from_volume,
    gvp_pages,
    own_entry_whole,
    own_gvp_entry,
)

METHOD = "zg_gvp_own_entry_2026_12_20"
CHANGED_FIELDS = {"full_text", "cited_decisions", "text_trim"}


def is_gvp(rec: dict) -> bool:
    urls = f"{rec.get('source_url') or ''} {rec.get('pdf_url') or ''}"
    return "bgs.zg.ch" in urls or "decwork.zg.ch" in urls


def _date(rec: dict) -> str:
    return str(rec.get("decision_date") or "")[:10]


def _pub_year(rec: dict) -> str | None:
    pub = str(rec.get("publication_date") or "")
    return pub[:4] if len(pub) >= 4 and pub[:4].isdigit() else None


def _original_text(rec: dict) -> str:
    """The text as scraped, also for a row an earlier run already trimmed."""
    trim = rec.get("text_trim") or {}
    if trim.get("method") == METHOD:
        if "original" in trim:
            return trim["original"]
        return trim.get("head", "") + rec.get("full_text", "") + trim.get("tail", "")
    return rec.get("full_text") or ""


def volume_pages(shards: list[Path]) -> dict[str, dict[int, str]]:
    """Printed pages per publication year, from every GVP row's original text."""
    by_year: dict[str, list] = defaultdict(list)
    for shard in shards:
        with shard.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                year = _pub_year(rec)
                text = _original_text(rec)
                if is_gvp(rec) and year and "(cid:" not in text:
                    by_year[year].append(gvp_pages(text))
    return {year: assemble_pages(lists) for year, lists in by_year.items()}


def decide(rec: dict, pages: dict[str, dict[int, str]]) -> tuple[str, dict | None]:
    """(reason, change) for one record; change is None when nothing changes."""
    if not is_gvp(rec):
        return "not_gvp", None
    if (rec.get("text_trim") or {}).get("method") == METHOD:
        return "already_done", None
    text = rec.get("full_text") or ""
    if "(cid:" in text:
        return "cid_glyphs", None
    regeste, date, docket = rec.get("regeste"), _date(rec), rec.get("docket_number")
    cut = own_gvp_entry(text, regeste, date, docket)
    if cut and cut[2] == "complete":
        return "sliced", {"kind": "slice", "start": cut[0], "end": cut[1]}
    if not (cut is None and own_entry_whole(text, regeste, date, docket)):
        year = _pub_year(rec)
        recovered = entry_from_volume(text, pages.get(year or "", {}), regeste, date, docket)
        if recovered and recovered != text.strip():
            return "recovered_from_volume", {"kind": "volume", "text": recovered}
    if cut:
        return f"sliced_partial_{cut[2]}", {"kind": "slice", "start": cut[0], "end": cut[1]}
    return ("own_entry_only" if own_entry_whole(text, regeste, date, docket) else "unchanged"), None


def apply_change(rec: dict, change: dict, now: str) -> dict:
    text = rec["full_text"]
    out = dict(rec)
    if change["kind"] == "slice":
        start, end = change["start"], change["end"]
        # strip by moving the cut, so head + full_text + tail == text exactly
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        own = text[start:end]
        trim = {"head": text[:start], "tail": text[end:]}
    else:
        own = change["text"]
        trim = {"source": "volume", "original": text}
    out["full_text"] = own
    out["cited_decisions"] = extract_citations(own) if len(own) > 200 else []
    out["text_trim"] = {"method": METHOD, "at": now, "from_len": len(text), "to_len": len(own), **trim,
                        **({"prev": rec["text_trim"]} if rec.get("text_trim") else {})}
    return out


def _write_tmp(shard: Path, pages, now: str, counts: Counter, examples: list,
               n_examples: int, report) -> tuple[Path, int]:
    tmp = shard.with_name(shard.name + ".tmp")
    planned = 0
    with shard.open(encoding="utf-8") as src, tmp.open("w", encoding="utf-8") as dst:
        for line in src:
            if not line.strip():
                dst.write(line)
                continue
            rec = json.loads(line)
            reason, change = decide(rec, pages)
            counts[reason] += 1
            if reason != "not_gvp" and report is not None:
                report.write(json.dumps({"decision_id": rec.get("decision_id"), "court": rec.get("court"),
                                         "docket": rec.get("docket_number"), "date": _date(rec),
                                         "reason": reason, "from_len": len(rec.get("full_text") or ""),
                                         **({"to_len": len(apply_change(rec, change, now)["full_text"])}
                                            if change else {})}, ensure_ascii=False) + "\n")
            if change:
                new = apply_change(rec, change, now)
                planned += 1
                if len(examples) < n_examples:
                    own = new["full_text"]
                    examples.append((rec.get("docket_number"), reason, len(rec["full_text"]), len(own),
                                     own[:90].replace("\n", " | "), own[-90:].replace("\n", " | ")))
                dst.write(json.dumps(new, ensure_ascii=False) + "\n")
            else:
                dst.write(line if line.endswith("\n") else line + "\n")
    return tmp, planned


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


def run(shards: list[Path], apply: bool, n_examples: int = 0, report_path: Path | None = None) -> Counter:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    pages = volume_pages(shards)
    total = Counter()
    tmps = []
    report = report_path.open("w", encoding="utf-8") if report_path else None
    try:
        for shard in shards:
            counts, examples = Counter(), []
            tmp, planned = _write_tmp(shard, pages, now, counts, examples, n_examples, report)
            changed = _check_tmp(shard, tmp)
            if changed != planned:
                raise SystemExit(f"{shard}: {changed} changed lines, {planned} planned")
            print(f"{shard}: {dict(counts)}", flush=True)
            for e in examples:
                print("   ", e)
            total.update(counts)
            tmps.append((shard, tmp, planned))
    finally:
        if report:
            report.close()
    n_planned = sum(n for _, _, n in tmps)
    if not apply:
        for _, tmp, _ in tmps:
            tmp.unlink()
        print(f"dry run: {n_planned} rows would change (nothing written)")
        return total
    stamp = time.strftime("%Y%m%d", time.gmtime())
    for shard, tmp, n in tmps:
        if not n:
            tmp.unlink()
            continue
        mode = stat.S_IMODE(shard.stat().st_mode)
        os.chmod(tmp, mode)
        backup = shard.with_name(f"{shard.name}.bak-zggvp-{stamp}")
        if not backup.exists():
            os.link(shard, backup)
        os.replace(tmp, shard)
        print(f"{shard}: {n} rows changed; backup {backup.name}", flush=True)
    return total


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("shards", nargs="+", type=Path)
    ap.add_argument("--apply", action="store_true", help="rewrite the shards (default: dry run)")
    ap.add_argument("--examples", type=int, default=0, help="print this many changed rows per shard")
    ap.add_argument("--report", type=Path, help="write one JSON line per GVP row: reason and lengths")
    args = ap.parse_args(argv)
    run(args.shards, args.apply, args.examples, args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
