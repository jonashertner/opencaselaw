#!/usr/bin/env python3
"""Drop the Amtliches Bulletin pages from the ch_vb shard once the Bundesarchiv layer serves them.

Decision (Jonas, 2026-12-02): the 1982-1999 Bulletin pages that the old entscheidsuche
CH_VB feed put into ch_vb as "decisions" (restored there on 2026-10-30 as the only
searchable pre-1999 AB) are dropped once curia_vista.db carries the Bundesarchiv layer
(runbooks/ab_historical_2026-12.md §9). The layer holds the same units, with council,
date, printed pages and cites. The Bundesblatt, Amtliche Sammlung and VPB rows stay.

A row is dropped only if its portal id (viewOrigDoc/<id>) is a Bulletin reference number
(20000001-20999999) AND that unit is loaded in the live curia_vista.db (hist_units, read
with mode=ro&immutable=1). A Bulletin row whose unit the layer lacks (e.g. one of the 71
units the open-data copy filed with a neighbour's PDF) is kept and listed. Dry run by
default; --apply keeps a backup next to the shard and replaces it atomically. Run it
outside the scrape and publish steps (01:00 UTC scrape, 03:30 UTC build, 20:00 UTC
incremental) and give the next full build OCL_SWAP_GATE_EXEMPT=ch_vb: the court shrinks
by about a third on purpose (remove the exemption after that build swaps).

  python3 scripts/ch_vb_drop_ab.py --layer output/curia_vista.db            # dry run
  python3 scripts/ch_vb_drop_ab.py --layer output/curia_vista.db --apply    # write it
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_SHARD = REPO / "output" / "decisions" / "es_ch_vb.jsonl"
DEFAULT_LAYER = REPO / "output" / "curia_vista.db"
BACKUP_SUFFIX = ".bak-pre-ab-drop"

_PORTAL_ID = re.compile(r"viewOrigDoc/(\d+)")
_AB_ID = re.compile(r"^20\d{6}$")


def portal_id(rec: dict) -> str:
    for key in ("source_url", "pdf_url"):
        m = _PORTAL_ID.search(rec.get(key) or "")
        if m:
            return m.group(1)
    return ""


def loaded_units(layer: Path) -> set[int]:
    """Bulletin unit ids the layer serves; empty when it has no historical layer."""
    conn = sqlite3.connect(f"file:{layer}?mode=ro&immutable=1", uri=True)
    try:
        return {r[0] for r in conn.execute(
            "SELECT unit_id FROM hist_units WHERE series IN ('sten', 'amtl')")}
    except sqlite3.OperationalError:
        return set()
    finally:
        conn.close()


def plan(records: list[dict], loaded: set[int]) -> tuple[list[int], Counter, list[str]]:
    """(indices to keep, counts by outcome, Bulletin ids kept because the layer lacks them)."""
    keep: list[int] = []
    counts: Counter = Counter()
    missing: list[str] = []
    for i, r in enumerate(records):
        pid = portal_id(r)
        if not _AB_ID.match(pid):
            counts["kept: not a Bulletin row"] += 1
            keep.append(i)
        elif int(pid) in loaded:
            counts["dropped: Bulletin unit served by the layer"] += 1
        else:
            counts["kept: Bulletin unit the layer lacks"] += 1
            missing.append(pid)
            keep.append(i)
    return keep, counts, sorted(set(missing))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--shard", default=str(DEFAULT_SHARD))
    ap.add_argument("--layer", default=str(DEFAULT_LAYER),
                    help="the live curia_vista.db (read-only)")
    ap.add_argument("--apply", action="store_true", help="write the filtered shard (default: dry run)")
    args = ap.parse_args(argv)

    layer = Path(args.layer)
    loaded = loaded_units(layer) if layer.exists() else set()
    if not loaded:
        print(f"{layer}: no Bundesarchiv layer loaded; nothing may be dropped")
        return 2
    shard = Path(args.shard)
    # Iterate the file, not str.splitlines(): the OCR text carries U+2028 / U+0085.
    with open(shard, encoding="utf-8", newline="") as f:
        lines = [l for l in f if l.strip()]
    records = [json.loads(l) for l in lines]
    keep, counts, missing = plan(records, loaded)
    for k, n in sorted(counts.items()):
        print(f"{k:48s} {n:7d}")
    if missing:
        print(f"Bulletin ids kept (not in the layer): {len(missing)}: {' '.join(missing[:30])}"
              + (" …" if len(missing) > 30 else ""))
    print(f"rows {len(lines)} -> {len(keep)}")
    if not args.apply:
        print("dry run: nothing written")
        return 0
    if len(keep) == len(lines):
        print("nothing to drop")
        return 0
    backup = shard.with_name(shard.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(shard, backup)
    tmp = shard.with_name(shard.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.writelines(lines[i] for i in keep)
    os.replace(tmp, shard)
    print(f"applied: {shard} now {len(keep)} rows; backup {backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
