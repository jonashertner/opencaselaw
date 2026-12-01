#!/usr/bin/env python3
"""
restore_vs_dates.py — give the Valais rows the date of the ruling.

Why (Mnemosyne report 2026-11-30; counted on byte copies of the live shards):
  * The scraper (scrapers/cantonal/vs_gerichte.py) takes decision_date and
    publication_date from the portal (api-justsearche.vs.ch). For Kantonsgericht
    C1 13 98 the portal says 15 December 2014, the ruling's own head
    "JUGEMENT DU 15 DÉCEMBRE 2014" and its closing "Sion, le 15 décembre 2014".
  * scripts/repair_decision_dates.py --all (one-off, 2026-03-12) put the first
    date it found in the text into decision_date, moved the portal date into
    publication_date and stamped the row `date_extraction` (metadata_date = the
    value it replaced). In C1 13 98 that first date is a note on the appeal:
    "Par arrêt du 17 mars 2015 (5D_22/2015), le Tribunal fédéral a rejeté le
    recours ...", so the ruling is served as of 17 March 2015. Same class as
    Geneva (restore_ge_dates.py) and Lucerne.
  * C1 25 12 is the other kind: unstamped, the portal itself says 21 June 2026
    (a Sunday) while the head and the closing say "ARRÊT DU 21 MAI 2026",
    "Ainsi jugé le 21 mai 2026".

Per row (court vs_gerichte, in vs_gerichte.jsonl and es_vs_gerichte.jsonl):
  * "restored" (the 03-12 class): stamped, the head date equals the stamp's
    metadata_date and publication_date, the closing date (when there is one)
    agrees, and decision_date differs. decision_date = the head date;
    publication_date = the portal's date_publication when --portal supplies
    it for the row, else cleared (the value there is the old decision date,
    not a publication date).
  * "source_corrected" (the portal's own error): unstamped, head and closing
    agree, decision_date differs, and --portal shows that decision_date is
    what the portal says. decision_date = the head date; publication_date kept.
  * anything else -> unchanged, counted by reason.
The head is the ruling's own capitalised line at a line start ("JUGEMENT DU
15 DÉCEMBRE 2014", "ARRÊT DU 21 MAI 2026", "URTEIL VOM 3. MÄRZ 2020"); a
"décision du ..." in prose is the decision under appeal and never counts.

Every changed row gets a `date_restore` stamp {from, to, method, at,
publication_date: {from, to}}; `date_extraction` stays as provenance. Planning,
the build-Pass-1 collision guard, the checked temp files, the hard-link backup
<shard>.bak-<UTC date> and the atomic swap are restore_ge_dates.py's.

--portal is a JSON file {decision_id: {"date_decision", "date_publication"}}
fetched read-only from api-justsearche.vs.ch/api/documents/<id>/ (see the
runbook); without it no "source_corrected" row changes and "restored" rows get
publication_date cleared.

Usage:
    python3 scripts/restore_vs_dates.py output/decisions/vs_gerichte.jsonl \
        output/decisions/es_vs_gerichte.jsonl --portal state/vs_portal_dates.json --examples 5
    python3 scripts/restore_vs_dates.py ... --apply
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from contextlib import contextmanager
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import scripts.restore_ge_dates as machinery  # noqa: E402
from scripts.restore_lu_dates import _iso  # noqa: E402

COURT = "vs_gerichte"
METHOD = "vs_header_date"
METHOD_SOURCE = "vs_header_date_portal_error"

_MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
           "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
           "januar": 1, "februar": 2, "marz": 3, "maerz": 3, "april": 4, "juni": 6, "juli": 7,
           "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_D = r"(\d{1,2})(?:er|ER|\.)?\s+([A-Za-zÀ-ÿ]{3,})\s+(\d{4})"
# The ruling's own head: a capitalised line ("JUGEMENT DU 15 DÉCEMBRE 2014").
_HEAD_RE = re.compile(
    r"(?m)^[ \t]*(?:JUGEMENT|ARR[ÊE]T|D[ÉE]CISION|ORDONNANCE|URTEIL|ENTSCHEID|VERF[ÜU]GUNG|BESCHLUSS)"
    r"\s+(?:DU|VOM)\s+" + _D)
_CLOSE_RE = re.compile(
    r"(?:Ainsi\s+(?:jug[ée]|d[ée]cid[ée])\s+(?:[àa]\s+Sion,?\s+)?le|Sion,\s+le|Sitten,\s+(?:den\s+)?|"
    r"So\s+entschieden[^\n]{0,40}?(?:am|den))\s+" + _D, re.I)
# The entscheidsuche copies (es_vs_gerichte.jsonl) are flattened to one line:
# there the head stands mid-line, recognisable by its capitals, month included
# ("... contre ce jugement.   C1 13 98   JUGEMENT DU 15 DÉCEMBRE 2014   Tribunal
# cantonal du Valais").
_HEAD_CAPS_RE = re.compile(
    r"(?:JUGEMENT|ARR[ÊE]T|D[ÉE]CISION|ORDONNANCE|URTEIL|ENTSCHEID|VERF[ÜU]GUNG|BESCHLUSS)"
    r"\s+(?:DU|VOM)\s+(\d{1,2})(?:ER|\.)?\s+([A-ZÀ-Ü]{3,})\s+(\d{4})\b")
HEAD_CHARS = 4000
TAIL_CHARS = 6000

PORTAL: dict[str, dict] = {}


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def _date(m: re.Match | None) -> str | None:
    if not m:
        return None
    mon = _MONTHS.get(_fold(m.group(2)))
    if not mon:
        return None
    try:
        return date(int(m.group(3)), mon, int(m.group(1))).isoformat()
    except ValueError:
        return None


def vs_header_date(text: str | None) -> str | None:
    head = (text or "")[:HEAD_CHARS]
    return _date(_HEAD_RE.search(head)) or _date(_HEAD_CAPS_RE.search(head))


def vs_closing_date(text: str | None) -> str | None:
    found = [_date(m) for m in _CLOSE_RE.finditer((text or "")[-TAIL_CHARS:])]
    found = [d for d in found if d]
    return found[-1] if found else None


def decide(rec: dict) -> tuple[str, str | None, bool, str]:
    """(outcome, new decision_date or None, change publication_date?, method)."""
    if rec.get("court") != COURT:
        return "other", None, False, ""
    cur = _iso(rec.get("decision_date"))
    pub = _iso(rec.get("publication_date"))
    restore = rec.get("date_restore") or {}
    if str(restore.get("method") or "") in (METHOD, METHOD_SOURCE) and restore.get("to") == cur:
        return "already_restored", None, False, ""
    text = rec.get("full_text")
    header = vs_header_date(text)
    if not header:
        return "no_header", None, False, ""
    if header == cur:
        return "agrees", None, False, ""
    closing = vs_closing_date(text)
    stamp = rec.get("date_extraction") or {}
    if stamp:
        if stamp.get("reverted"):
            return "stamp_reverted", None, False, ""
        if _iso(stamp.get("metadata_date")) != header:
            return "header_ne_stamp", None, False, ""
        if pub != header:
            return "pub_ne_stamp", None, False, ""
        if closing and closing != header:
            return "closing_differs", None, False, ""
        return "restored", header, True, METHOD
    if closing != header:
        return "unstamped_no_second_source", None, False, ""
    portal = PORTAL.get(str(rec.get("decision_id")))
    if not portal or "date_decision" not in portal:
        return "unstamped_needs_portal", None, False, ""
    if _iso(portal.get("date_decision")) != cur:
        return "unstamped_portal_differs", None, False, ""
    return "source_corrected", header, False, METHOD_SOURCE


def apply_change(rec: dict, new_date: str | None, change_pub: bool, method: str, now: str,
                 alias: str | None = None) -> dict:
    out = dict(rec)
    if alias:
        out["previous_decision_id"] = alias
        out["previous_id_source"] = "vs_date_fold"
    if not new_date and not change_pub:
        return out
    stamp = {"from": rec.get("decision_date"), "to": new_date or rec.get("decision_date"),
             "method": method, "at": now}
    if change_pub:
        portal_pub = _iso((PORTAL.get(str(rec.get("decision_id"))) or {}).get("date_publication"))
        new_pub = portal_pub if portal_pub and (not new_date or portal_pub >= new_date) else None
        stamp["publication_date"] = {"from": rec.get("publication_date"), "to": new_pub}
        out["publication_date"] = new_pub
    if rec.get("date_restore"):
        stamp["prev"] = rec["date_restore"]
    out["date_restore"] = stamp
    if new_date:
        out["decision_date"] = new_date
    return out


@contextmanager
def bound():
    """Point the court-agnostic plan / write / run of restore_ge_dates.py at
    this court's decide() and apply_change() for the length of one run, and
    put the Geneva ones back afterwards."""
    names = ("decide", "apply_change", "COURT", "ALIAS_SOURCE")
    saved = {n: getattr(machinery, n) for n in names}
    machinery.decide, machinery.apply_change = decide, apply_change
    machinery.COURT, machinery.ALIAS_SOURCE = COURT, "vs_date_fold"
    try:
        yield machinery
    finally:
        for n, v in saved.items():
            setattr(machinery, n, v)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("shards", nargs="+", type=Path,
                    help="vs_gerichte.jsonl, and es_vs_gerichte.jsonl (planned together)")
    ap.add_argument("--portal", type=Path, help="JSON {decision_id: {date_decision, date_publication}}")
    ap.add_argument("--apply", action="store_true", help="rewrite the shards (default: dry run)")
    ap.add_argument("--examples", type=int, default=0, help="print this many restored rows")
    a = ap.parse_args(argv)
    for s in a.shards:
        if not s.exists():
            print(f"shard not found: {s}", file=sys.stderr)
            return 2
    PORTAL.clear()
    if a.portal:
        PORTAL.update(json.loads(a.portal.read_text(encoding="utf-8")))
    print(("APPLY" if a.apply else "DRY RUN") + ": " + " ".join(map(str, a.shards)), file=sys.stderr)
    with bound() as m:
        stats = m.run(a.shards, a.apply, a.examples)
    for s, st in zip(a.shards, stats):
        print(json.dumps({"shard": s.name, **dict(sorted(st.items()))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
