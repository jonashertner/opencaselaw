#!/usr/bin/env python3
"""
repair_ow_import_dates.py — take the portal's upload day off Obwalden yearbook
entries, and give the 2014/15 and 2016/17 OGVE entries their printed number.

Why (publication audit 2026-12-21): the OW portal dates an entry with the day
its volume went online when it holds no other date, and ~50 rows still carry
such a day as decision_date: 26 November 2015 (AbR), 1 July 2016 (VVGE),
27/28 July 2017 (OGVE 2014/15), 17 April 2020 (OGVE 2016/17), 19 December
2022 (OGVE 2018/19), plus 11 April 2016 and the placeholder 1 January 2012.
scripts/restore_ow_rulings.py (2026-10-26) dated rows by their ruling line
only ("Entscheid ... vom"); these rows are dated by another line ("Stellung-
nahme des Rechtsdienstes vom", "Vorprüfungsbericht ... vom", "Merkblatt ...
vom"), by a ruling line further down or with an OCR'd year ("1 985"), or by
none: the Anhänge are essays, not rulings. OGVE 2018/19 Nr. 28 thus made
2022 look like a year of new Obwalden rulings. 151 OGVE rows carry the file
name as docket ("OGVE-2016-17-68.htm#").

What it does, to directly scraped ow_gerichte rows only:
  * date: a row dated with one of the upload days takes the date of the
    entry's own dating line: the first line, before the reasons, that names a
    body and "vom <date>" (ruling, opinion, report, notice). A split date
    ("vom 26. Juni/15. Juli 2019") takes the last day, as the corpus's other
    split-dated OW rows do. The year must fit the volume (first year - 10 to
    last year + 2). Without such a line the row becomes undated
    (decision_date null): an essay, or a ruling whose text names no date.
    The upload day moves to publication_date where that is empty.
  * docket: "OGVE-2016-17-68.htm#" -> "OGVE 2016/17 Nr. 68",
    "OGVE-2014-15-Anhang-1.htm#" -> "OGVE 2014/15 Anhang 1",
    "OGVE Generalregister.htm#" -> "OGVE Generalregister". The decision_id
    stays, so links keep working.

Every changed row gets a `date_restore` / `docket_restore` stamp {from, to,
method, at} (a previous stamp is kept under "prev"): exactly reversible.

Streaming, temp file + atomic replace, DRY RUN by default, idempotent. Apply
only while no process reads or appends the shard: after that night's scrape
has logged Done. and before the 03:30 full build, or after the build exited.

Usage:
  python3 scripts/repair_ow_import_dates.py output/decisions/ow_gerichte.jsonl [--apply]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import tempfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scrapers.cantonal.ow_gerichte import _BODY_START_RE, _MONTH_ALT, _MONTHS  # noqa: E402

COURT = "ow_gerichte"
# Days the portal put entries online (or a placeholder), never a ruling's day.
UPLOAD_DAYS = frozenset({
    "2012-01-01", "2015-11-26", "2016-04-11", "2016-07-01",
    "2017-07-27", "2017-07-28", "2020-04-17", "2022-12-19",
})
_SCAN_LINES = 25
# A line dating the entry: starts with a word (the body or the act), holds "vom <date>",
# and is short ("Stellungnahme des Rechtsdienstes vom 3. Juni 1993."), not a sentence
# of an essay or of the facts that happens to name a date.
_DATING_LINE_RE = re.compile(r"^\s*\(?[A-ZÄÖÜ][\w-]*\b[^\n]{0,120}?\bvom\s+\d")
_DATING_LINE_MAX = 240
# An Anhang is an essay printed with the volume, not a ruling: never dated by a line.
_ESSAY_RE = re.compile(r"\bAnhang\b", re.I)
# "vom [26. Juni/]15. Juli 2019", "vom 26./27. Mai 2015", "vom 20. Juni 1 984" (OCR
# for 1984), "vom 1.4.69": the last day of a split date counts.
_DATE_RE = re.compile(
    r"vom\s+(?:\d{1,2}\.(?:\s*(?:" + _MONTH_ALT + r"))?\s*/\s*)?"
    r"(?:(?P<d>\d{1,2})\.\s*(?P<m>" + _MONTH_ALT + r")\s+(?P<y1>\d)\s?(?P<y2>\d{3})"
    r"|(?P<nd>\d{1,2})\.(?P<nm>\d{1,2})\.(?P<ny>\d{4}|\d{2}))(?!\d)",
    re.I,
)
_VOLUME_RE = re.compile(r"\b((?:18|19|20)\d{2})\s*[/-]\s*(\d{2})\b")
_HTM_RE = re.compile(r"OGVE-(\d{4})-(\d{2})-(?:(\d+)|Anhang-(\d+))\.htm#")


def volume_years(docket: str | None) -> tuple[int, int] | None:
    m = _VOLUME_RE.search(docket or "")
    if not m:
        return None
    first = int(m.group(1))
    last = first // 100 * 100 + int(m.group(2))
    if last < first:
        last += 100
    return first, last


def clean_docket(docket: str | None) -> str | None:
    dk = docket or ""
    m = _HTM_RE.fullmatch(dk)
    if m:
        vol = f"OGVE {m.group(1)}/{m.group(2)}"
        return f"{vol} Nr. {int(m.group(3))}" if m.group(3) else f"{vol} Anhang {m.group(4)}"
    if dk == "OGVE Generalregister.htm#":
        return "OGVE Generalregister"
    return None


def own_date(text: str | None, docket: str | None) -> tuple[str, date | None, str | None]:
    """(outcome, date, line) of the line dating the entry, before its reasons."""
    if _ESSAY_RE.search(docket or ""):
        return "essay", None, None
    years = volume_years(docket)
    for line in (text or "").split("\n")[:_SCAN_LINES]:
        if _BODY_START_RE.match(line):
            break
        s = line.strip()
        if len(s) > _DATING_LINE_MAX or not _DATING_LINE_RE.match(s):
            continue
        m = _DATE_RE.search(s)
        if not m:
            continue
        try:
            if m.group("m"):
                d = date(int(m.group("y1") + m.group("y2")), _MONTHS[m.group("m").lower()], int(m.group("d")))
            else:
                y = int(m.group("ny"))
                if y < 100:  # "Entscheid vom 1.4.69": the century of the volume
                    if not years:
                        return "no_century", None, s
                    y += years[0] // 100 * 100
                    if y > years[1] + 2:
                        y -= 100
                d = date(y, int(m.group("nm")), int(m.group("nd")))
        except (ValueError, KeyError):
            continue
        if years and not years[0] - 10 <= d.year <= years[1] + 2:
            return "implausible_year", None, s
        return "ok", d, s
    return "no_line", None, None


def _stamp(obj: dict, key: str, stamp: dict) -> None:
    if obj.get(key):
        stamp = dict(stamp, prev=obj[key])
    obj[key] = stamp


def repair(obj: dict, now: str) -> tuple[dict | None, list[str]]:
    """The repaired row (None if unchanged) and what changed."""
    if obj.get("court", COURT) != COURT or obj.get("source") == "entscheidsuche":
        return None, []
    new = dict(obj)
    what = []
    dk = clean_docket(obj.get("docket_number"))
    if dk:
        _stamp(new, "docket_restore", {"from": obj["docket_number"], "to": dk,
                                       "method": "ogve_file_name", "at": now})
        new["docket_number"] = dk
        what.append("docket")
    old = obj.get("decision_date")
    if old in UPLOAD_DAYS:
        outcome, d, _line = own_date(obj.get("full_text"), new.get("docket_number"))
        to = d.isoformat() if d else None
        if to != old:
            stamp = {"from": old, "to": to,
                     "method": "own_dating_line" if d else f"undated_{outcome}", "at": now}
            if not new.get("publication_date"):
                # What publication_date held, so the change undoes exactly.
                stamp["publication_date_from"] = new.get("publication_date", "absent")
                new["publication_date"] = old
            _stamp(new, "date_restore", stamp)
            new["decision_date"] = to
            what.append("date" if d else "undated")
    return (new if what else None), what


def run(path: Path, apply: bool, examples: int = 60) -> Counter:
    stats: Counter = Counter()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out: list[str] = []
    shown = 0
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                out.append(line)
                continue
            obj = json.loads(line)
            stats["rows"] += 1
            new, what = repair(obj, now)
            if new is None:
                out.append(line)
                continue
            for w in what:
                stats[w] += 1
            out.append(json.dumps(new, ensure_ascii=False) + "\n")
            if ("date" in what or "undated" in what) and shown < examples:
                print(f"  {new['docket_number'][:30]:30} {obj.get('decision_date')} -> "
                      f"{new.get('decision_date')}", file=sys.stderr)
                shown += 1
    if apply and (stats["docket"] or stats["date"] or stats["undated"]):
        fd, tmp_path = tempfile.mkstemp(suffix=".jsonl", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fout:
            fout.writelines(out)
        os.chmod(tmp_path, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(tmp_path, str(path))
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("shard", type=Path, help="output/decisions/ow_gerichte.jsonl")
    ap.add_argument("--apply", action="store_true", help="rewrite the shard (default: dry run)")
    ap.add_argument("--examples", type=int, default=60)
    a = ap.parse_args()
    print(f"== {a.shard} ({'APPLY' if a.apply else 'dry run'})", file=sys.stderr)
    stats = run(a.shard, a.apply, a.examples)
    print(json.dumps({"shard": str(a.shard), **dict(sorted(stats.items()))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
