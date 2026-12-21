#!/usr/bin/env python3
"""
repair_ar_twins.py — drop the entscheidsuche copies of Appenzell Ausserrhoden
rulings that the corpus serves a second time under the bare docket.

Why (publication audit 2026-12-21): the portal titles a ruling "OG O3V-24-13"
(Obergericht), "VG ...", "KG ..." or "Verwaltung ARGVP 2024 1586". The direct
scraper and part of the entscheidsuche import keep that title as the docket;
the rest of the import (es_ar_gerichte.jsonl, February 2026) holds the same
ruling once more as "O3V-24-13". The build folds rows of one canonical key
(court|docket|date), so "OG O3V-24-13" from both shards became one row, but
the bare copy has another docket and stays: in the 2026-12-21 shards 1,918 of
1,919 bare rows have a prefixed twin of the same ruling, and search served
4,478 AR rows for ~2,560 rulings.

What it does: every bare es row whose docket, without the "OG |VG |KG |
Verwaltung " prefix, matches a prefixed row is removed from the es shard and
written to ES_SHARD.dropped-<date> beside it (not *.jsonl: the build ingests
every output/decisions/*.jsonl). The prefixed twin the build serves takes the
bare id as previous_decision_id, so links to the bare id keep resolving
(decision_id_aliases) and the per-court swap gate counts the row as answered.

Which twin: of the prefixed rows of that docket, the one the live corpus
serves (--served-db, a point lookup per id in the read-only live DB);
without one, the one the build's dedup pass 1 keeps: same date first, then
the most full_text + regeste. A twin that already carries a previous id keeps
it, and its bare row stays.

The one bare row with no twin ("Herisau, 12") stays. Nothing else changes: no
text, date or regeste is copied over (the bare rows' "regeste" is the opening
of their own text, and the GVP Regeste opens the twin's text).

Streaming read, temp file + atomic replace, DRY RUN by default, idempotent.
Apply only while no process reads or appends the shards: after that night's
scrape has logged Done. and before the 03:30 full build, or after the build
has exited.

Usage:
  python3 scripts/repair_ar_twins.py output/decisions/ar_gerichte.jsonl \\
      output/decisions/es_ar_gerichte.jsonl [--served-db output/decisions.db] [--apply]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

COURT = "ar_gerichte"
_PREFIX_RE = re.compile(r"^(?:OG|VG|KG|Verwaltung)\s+")
SOURCE = "ar_bare_twin_dropped"


def core_docket(docket: str | None) -> str:
    """'OG O3V-24-13' and 'O3V-24-13' alike; 'Verwaltung ARGVP 2024 1586' too."""
    return _PREFIX_RE.sub("", (docket or "").strip())


def is_prefixed(docket: str | None) -> bool:
    return bool(_PREFIX_RE.match((docket or "").strip()))


def _size(obj: dict) -> int:
    return len(obj.get("full_text") or "") + len(obj.get("regeste") or "")


def _rewrite(path: Path, lines: list[str]) -> None:
    fd, tmp_path = tempfile.mkstemp(suffix=".jsonl", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fout:
        fout.writelines(lines)
    # mkstemp creates 0600; keep the shard's own mode.
    os.chmod(tmp_path, stat.S_IMODE(os.stat(path).st_mode))
    os.replace(tmp_path, str(path))


def _served(db: Path | None):
    if not db:
        return None
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)

    def served(decision_id: str) -> bool:
        return conn.execute("SELECT 1 FROM decisions WHERE decision_id = ?",
                            (decision_id,)).fetchone() is not None
    return served


def pick_twin(bare: dict, twins: list[tuple[str, int, dict]], served=None):
    """(shard, index, row) of the prefixed row to carry the bare id, or None."""
    if served:
        live = [t for t in twins if served(t[2]["decision_id"])]
        if len(live) == 1:
            return live[0]
    same = [t for t in twins if t[2].get("decision_date") == bare.get("decision_date")]
    pool = same or twins
    # Pass 1 keeps the longest; on a tie, the direct row (no source).
    return max(pool, key=lambda t: (_size(t[2]), t[2].get("source") != "entscheidsuche"))


def run(direct: Path, es: Path, apply: bool, served_db: Path | None = None,
        examples: int = 10) -> Counter:
    stats: Counter = Counter()
    lines = {"direct": open(direct, encoding="utf-8").readlines(),
             "es": open(es, encoding="utf-8").readlines()}
    rows = {k: [json.loads(x) if x.strip() else None for x in v] for k, v in lines.items()}
    twins: dict[str, list[tuple[str, int, dict]]] = defaultdict(list)
    for shard, objs in rows.items():
        for i, obj in enumerate(objs):
            if obj and obj.get("court", COURT) == COURT and is_prefixed(obj.get("docket_number")):
                twins[core_docket(obj["docket_number"])].append((shard, i, obj))
    served = _served(served_db)
    taken: set[tuple[str, int]] = set()
    drop: set[int] = set()
    shown = 0
    for i, obj in enumerate(rows["es"]):
        if not obj or obj.get("court", COURT) != COURT or is_prefixed(obj.get("docket_number")):
            continue
        stats["bare_rows"] += 1
        cands = twins.get(core_docket(obj.get("docket_number")), [])
        if not cands:
            stats["bare_kept_no_twin"] += 1
            continue
        shard, j, twin = pick_twin(obj, cands, served)
        if (shard, j) in taken or (twin.get("previous_decision_id")
                                   and twin["previous_decision_id"] != obj["decision_id"]):
            stats["bare_kept_twin_has_previous_id"] += 1
            continue
        taken.add((shard, j))
        if twin.get("decision_date") != obj.get("decision_date"):
            stats["twin_other_date"] += 1
        twin = dict(twin, previous_decision_id=obj["decision_id"], previous_id_source=SOURCE)
        rows[shard][j] = twin
        lines[shard][j] = json.dumps(twin, ensure_ascii=False) + "\n"
        drop.add(i)
        stats[f"twin_in_{shard}"] += 1
        stats["bare_dropped"] += 1
        if shown < examples:
            print(f"  drop {obj['decision_id']!r} ({obj.get('decision_date')}) -> "
                  f"{twin['decision_id']!r} ({twin.get('decision_date')})", file=sys.stderr)
            shown += 1
    if apply and drop:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        side = es.with_name(f"{es.name}.dropped-{stamp}")
        with open(side, "a", encoding="utf-8") as fh:
            fh.writelines(lines["es"][i] for i in sorted(drop))
        _rewrite(direct, lines["direct"])
        _rewrite(es, [x for i, x in enumerate(lines["es"]) if i not in drop])
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("direct", type=Path, help="output/decisions/ar_gerichte.jsonl")
    ap.add_argument("es", type=Path, help="output/decisions/es_ar_gerichte.jsonl")
    ap.add_argument("--served-db", type=Path, help="live decisions.db, read-only point lookups")
    ap.add_argument("--apply", action="store_true", help="rewrite the shards (default: dry run)")
    ap.add_argument("--examples", type=int, default=10)
    a = ap.parse_args()
    print(f"== {a.direct} + {a.es} ({'APPLY' if a.apply else 'dry run'})", file=sys.stderr)
    stats = run(a.direct, a.es, a.apply, a.served_db, a.examples)
    print(json.dumps(dict(sorted(stats.items()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
