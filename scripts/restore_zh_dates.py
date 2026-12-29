#!/usr/bin/env python3
"""
restore_zh_dates.py — give the Zurich rows back the date of the ruling.

Why (report of 2026-12-29: VB.2021.00854 served as 2020-12-03, the court's page
says "Endentscheid vom 14.07.2022"). Three causes, all in our own processing;
the portals' dates and the stored texts are right:

  1. scripts/repair_decision_dates.py --all (one-off, 2026-03-12) took the
     portal's decision date for a publication date, moved it into
     publication_date and put a date from the text into decision_date, stamping
     the row `date_extraction` (metadata_date = the value it replaced). In
     VB.2021.00854 that was the date of a precedent cited in the costs
     paragraph ("vgl. VGr, 3. Dezember 2020, VB.2020.00275").
  2. entscheidsuche copies of the Verwaltungsgericht without a date: the same
     pass filled some from the text, and build_fts5's date recovery filled the
     rest at build time, preferring any "Urteil vom <date>" in the first 8,000
     characters to the court's own "Endentscheid vom <date>".
  3. Sozialversicherungsgericht: the portal's date is one day early on older
     rows (a time-zone cut: "Urteil vom 31. März 2009" is listed 2009-03-30).
     The March pass corrected 13,000 of them from the text but could not read
     "MÃ¤rz" / "M?rz", so the March rulings kept the early day or got another
     date.

Per row, `own` = the date in the ruling's own head (own_date; never a date from
the facts, the reasoning or a citation). decision_date becomes `own` when

  stamp_agrees    own == the date the March pass replaced (metadata_date)
  vg_header       Verwaltungsgericht: own is the portal's metadata line
                  ("Entscheidart und -datum: Endentscheid vom 14.07.2022"),
                  the row has no portal date to compare, decision_date differs
  vg_header_fill  the same, decision_date is empty
  portal_printed  the text is an extract without a head (own is None), but the
                  date the March pass replaced is printed in its first or last
                  lines ("Obergericht, II. Zivilkammer / Beschluss vom ...")
  svg_day_early   Sozialversicherungsgericht: own is the day after the portal
                  date (metadata_date, or decision_date on an unstamped row)

and in every case the year is not before the docket's. publication_date is
cleared when it only holds the value the March pass moved there (the ZH
scrapers write none). Everything else stays as it is and is counted; rows where
the sources contradict each other go to --review for a human.

Each changed row gets a `date_restore` stamp {from, to, method, at,
publication_date: {from, to}} (a previous stamp is kept under "prev"), so the
change is reversible; `date_extraction` stays as provenance.

Two copies of a ruling (direct and entscheidsuche) that get the same date fold
in build Pass 1 (court|docket|date), as intended. A restoration that would make
Pass 1 delete a row whose text the kept row does not contain is held and goes to
--review (Obergericht extracts with a headnote, whose full ruling is held too).

Writing: temp files are written and checked first, then each shard is
hard-linked to <shard>.bak-<UTC date> and swapped in atomically. It refuses if
a shard changed during the run.

DRY RUN by default, idempotent. Apply only while nothing appends to or reads
the shards (both publish units and the scrape inactive).

Usage:
  python3 scripts/restore_zh_dates.py output/decisions/zh_verwaltungsgericht.jsonl \
      output/decisions/es_zh_verwaltungsgericht.jsonl [more shards] \
      [--review review.tsv] [--changes changes.tsv] [--apply]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from build_fts5 import _dedup_docket, zh_vg_header_date  # noqa: E402
from models import make_canonical_key  # noqa: E402
from scripts.restore_lu_dates import (  # noqa: E402
    CONTAIN_PREFIX,
    _check_invariants,
    _content,
    _iso,
    _iter_records,
    _pass1_len,
    _window_share,
    contained,
    dedup_key,
)

VG = "zh_verwaltungsgericht"
SVG = "zh_sozialversicherungsgericht"
BRG = "zh_baurekursgericht"
COURTS = {VG, SVG, BRG, "zh_steuerrekursgericht", "zh_gerichte", "zh_obergericht",
          "zh_handelsgericht", "zh_kassationsgericht", "zh_mietgericht", "zh_arbeitsgericht",
          "zh_bezirksgericht_pfaeffikon", "zh_bezirksgericht_uster", "zh_bezirksgericht_zuerich"}

# ── the ruling's own date ───────────────────────────────────────────────

_MONTHS = {"januar": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6,
           "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11,
           "dezember": 12}
_MON = "|".join(_MONTHS)
# The head is matched without any white space: the SVG portal's HTML splits
# words and numbers ("Urteil\n vom \n1\n4.\xa0\nNovember 2019\nin Sach\nen").
_RULING_RE = re.compile(
    r"(?<!mit)(?:urteil|beschluss|verfügung|entscheid|erkenntnis|schiedsspruch)"
    r"[^0-9]{0,60}?(\d{1,2})\.(" + _MON + r")(\d{4})(?!\d)")
_HEAD_END_RE = re.compile(r"insachen|betreffend|gegen|sachverhalt|hatsichergeben|erwägung")
# "BRGE II Nr. 0082/2006 vom 11. April 2006 in BEZ 2006 Nr. 37", also "Nrn. 0084
# und 0085/2008", "Nr. 0029/2021 – 0030/2021", or after a line of keywords.
_BRG_RE = re.compile(
    r"br[kg]e[ivx]+nrn?\.[\d/\-–,und]+?(?:vom)?(\d{1,2})\.(" + _MON + r")(\d{4})(?!\d)")


# entscheidsuche copies filed under zh_gerichte whose text is only a note: the
# first line is the portal's date and docket ("Zürich Obergericht Zivilkammern
# 17.10.2014 LF140069"). Copies with the full text have no such line; the
# direct row is the one served, with the right date, so they stay as they are
# (repaired, one of them would take the direct row's place in Pass 1).
_ES_LINE_RE = re.compile(r"\s*Zürich [^\n\d]{3,60}(\d{2})\.(\d{2})\.(\d{4}) (\S+)")


# Extracts in "Zürcher Mietrechtspraxis" (zh_mietgericht) open with a headnote,
# which may name other dates; the ruling's own date follows it: "Aus der
# Verfügung des Mietgerichts Zürich MH250001-H/Z3 vom 10. Juni 2025".
_EXTRACT_RE = re.compile(
    r"ausde[rm](?:prozessleitenden|zirkulations-)?(?:urteil|beschluss|verfügung|entscheid)"
    r"[^.()]{0,120}?gerichte?s[^.()]{0,80}?vom(\d{1,2})\.(" + _MON + r")(\d{4})(?!\d)")


# Extracts of the Obergericht end with their signature ("Obergericht, II.
# Zivilkammer / Beschluss vom 10. Juni 2008 / NL080056"); a "Verfügung vom" in
# their first lines is the decision under appeal.
_SIGNATURE_RE = re.compile(
    r"(?:obergericht|kammer|zk|kantonszürich)[^.\d]{0,40}?"
    r"(?:urteil|beschluss|präsidialverfügung|verfügung|entscheid)(?:der[ivx]+\.zivilkammer)?"
    r"vom(\d{1,2})\.(" + _MON + r")(\d{4})(?!\d)")


def _squash(text: str) -> str:
    """Lower case, no white space, umlauts repaired ("MÃ¤rz", "M?rz")."""
    for bad, good in (("Ã¤", "ä"), ("Ã¼", "ü"), ("Ã¶", "ö")):
        text = text.replace(bad, good)
    s = re.sub(r"\s+", "", unicodedata.normalize("NFC", text)).lower()
    return re.sub(r"m[?\ufffd]rz", "märz", s).replace("verf?gung", "verfügung")


def _mk(m: re.Match) -> str | None:
    try:
        return date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))).isoformat()
    except ValueError:
        return None


def own_date(court: str, text: str | None) -> str | None:
    """ISO date the ruling gives itself: the Verwaltungsgericht's metadata line,
    the BRGE reference line, the first line of a zh_gerichte note, the "Aus dem
    Urteil des Mietgerichts ... vom" line or the closing signature of an extract, else
    "Urteil/Beschluss/... vom <date>" in the head before the parties ("in Sachen"). None when the head has no such line."""
    if court == VG:
        return zh_vg_header_date(text)
    if court == "zh_gerichte":
        m = _ES_LINE_RE.match(text or "")
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat() if m else None
        except ValueError:
            return None
    if court == "zh_mietgericht":
        m = _EXTRACT_RE.search(_squash((text or "")[:9000]))
        if m:
            return _mk(m)
    if court == "zh_obergericht":
        sig = list(_SIGNATURE_RE.finditer(_squash((text or "")[-220:])))
        if sig:
            return _mk(sig[-1])
    if court == BRG:
        head = _squash((text or "")[:600])
        m = _BRG_RE.search(head)
        if m:
            return _mk(m)
        if not head.startswith("baurekurs"):
            return None         # an excerpt: no head to read, only prose
    head = _squash((text or "")[:4000])
    end = _HEAD_END_RE.search(head)
    if end:
        head = head[:end.start()]
    m = _RULING_RE.search(head[:1200])
    return _mk(m) if m else None


def prints_as_own(text: str | None, iso: str) -> bool:
    """Whether the ruling prints this date where it dates itself: in its first
    lines ("Kass.-Nr. AA060041 17. Oktober 2006") or in its closing lines
    ("Obergericht, II. Zivilkammer / Beschluss vom 20. Juli 1999 / NL980194")."""
    y, m, d = (int(x) for x in iso.split("-"))
    rx = re.compile(rf"(?<!\d)0?{d}\.\s*(?:{list(_MONTHS)[m - 1]}|0?{m}\.)\s*{y}(?!\d)")
    t = unicodedata.normalize("NFC", text or "").lower()
    end = re.sub(r"versandt\s+am:?\s*\d+\.\s*[a-zä\d]+\.?\s*\d+", "", t[-600:])
    return bool(rx.search(t[:200]) or rx.search(end))


_DOCKET_YEAR_RE = re.compile(
    r"^[A-Z][A-Za-z]{0,2}\.((?:19|20)\d{2})\.\d+"        # VB.2021.00854
    r"|^[A-Z]{2}(\d{2})\d{4}(?!\d)")                      # LB220020
_BRG_YEAR_RE = re.compile(r"Nrn?\. .*[/_]((?:19|20)\d{2})$")


def docket_year(docket: str | None) -> int | None:
    d = (docket or "").strip()
    m = _DOCKET_YEAR_RE.match(d) or _BRG_YEAR_RE.search(d)
    if not m:
        return None
    y = int(next(g for g in m.groups() if g))
    return y if y > 99 else y + (2000 if y < 50 else 1900)


# ── the decision per row ────────────────────────────────────────────────

def decide(rec: dict) -> tuple[str, str | None, bool]:
    """(outcome, new decision_date or None, clear publication_date?)."""
    court = rec.get("court")
    if court not in COURTS:
        return "other_court", None, False
    cur = _iso(rec.get("decision_date"))
    pub = _iso(rec.get("publication_date"))
    stamp = rec.get("date_extraction") or {}
    own = own_date(court, rec.get("full_text"))
    if (rec.get("date_restore") or {}).get("to") == cur and cur:
        return "already_restored", None, False
    meta = _iso(stamp.get("metadata_date"))
    year = docket_year(rec.get("docket_number"))
    if not own:
        # an extract: no head to read. The March pass's date has no support in
        # the ruling; the portal's has, when the ruling prints it as its own.
        # (zh_gerichte copies: see _ES_LINE_RE.)
        if meta and meta != cur and court != "zh_gerichte":
            if (not year or int(meta[:4]) >= year) and prints_as_own(rec.get("full_text"), meta):
                return "portal_printed", meta, pub == meta
            return "review_replaced_portal_date", None, False
        if year and cur and int(cur[:4]) < year:
            return "review_no_own_date_before_docket_year", None, False
        return "no_own_date", None, False
    if own == cur:
        if year and int(own[:4]) < year:
            return "review_agrees_before_docket_year", None, False
        if meta and meta != cur and court not in (VG, SVG) and prints_as_own(rec.get("full_text"), meta):
            return "review_head_ne_closing_lines", None, False
        return "agrees", None, False
    clear = bool(meta) and pub == meta
    if year and int(own[:4]) < year:
        return "review_own_before_docket_year", None, False
    if meta:
        if own == meta:
            return "stamp_agrees", own, clear
        if court == SVG and date.fromisoformat(own) - date.fromisoformat(meta) == timedelta(days=1):
            return "svg_day_early", own, clear
        return "review_head_ne_portal", None, False
    if court == VG:
        return ("vg_header" if cur else "vg_header_fill"), own, False
    if cur and court == SVG and date.fromisoformat(own) - date.fromisoformat(cur) == timedelta(days=1):
        return "svg_day_early", own, False
    return "review_head_ne_date", None, False


def apply_change(rec: dict, new_date: str, clear_pub: bool, method: str, now: str) -> dict:
    out = dict(rec)
    stamp = {"from": rec.get("decision_date"), "to": new_date,
             "method": f"zh_{method}", "at": now}
    if clear_pub:
        stamp["publication_date"] = {"from": rec.get("publication_date"), "to": None}
        out["publication_date"] = None
    if rec.get("date_restore"):
        stamp["prev"] = rec["date_restore"]
    out["date_restore"] = stamp
    out["decision_date"] = new_date
    return out


# ── the shards (plan, then write) ───────────────────────────────────────

Row = tuple  # (shard index, decision_id)


def _groups(keys: dict[Row, str]) -> dict[str, list]:
    g: dict[str, list] = {}
    for row, key in keys.items():
        if "||" not in key:        # build Pass 1 skips an empty docket
            g.setdefault(key, []).append(row)
    return g


# Two Verwaltungsgericht rows with one docket and one date in the court's own
# metadata line are one ruling; their texts differ in line breaks and in the
# entscheidsuche preamble (186 pairs on 2026-12-29, lowest window share 0.77).
VG_SAME_RULING_MIN_SHARE = 0.7


def _losses(groups: dict[str, list], length: dict, content: dict, vg_own: dict) -> set:
    """Rows build Pass 1 would delete although the row it keeps does not hold
    their text: a ruling lost, not a copy folded."""
    lost = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        keep = max(members, key=lambda r: length[r])
        for r in members:
            if r == keep or contained(content[r], content[keep]):
                continue
            if (vg_own.get(r) and vg_own.get(r) == vg_own.get(keep)
                    and _window_share(content[r][:CONTAIN_PREFIX], content[keep])
                    >= VG_SAME_RULING_MIN_SHARE):
                continue
            lost.add(r)
    return lost


def _tsv(value) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else ""))


def plan(shards: list[Path], review=None, changes=None) -> tuple[list[Counter], set]:
    """Decide all rows of the given shards together. Returns (stats, held)."""
    stats = [Counter() for _ in shards]
    old: dict[Row, str] = {}
    new: dict[Row, str] = {}
    first: dict[Row, tuple] = {}
    listed: dict[Row, tuple] = {}
    for i, shard in enumerate(shards):
        for rec in _iter_records(shard):
            stats[i]["lines"] += 1
            if not isinstance(rec, dict):
                stats[i]["unparsed"] += 1
                continue
            row = (i, rec.get("decision_id"))
            outcome, new_date, clear = decide(rec)
            this = (outcome, new_date, dedup_key(rec))
            if row in first:
                if first[row] != this:
                    raise SystemExit(f"refusing: the lines of {row[1]} in {shard} differ")
                stats[i]["repeated_id_lines"] += 1
            first[row] = this
            old[row] = this[2]
            if new_date:
                new[row] = make_canonical_key(rec["court"], _dedup_docket(rec), new_date)
            fields = (rec.get("decision_id"), rec.get("docket_number"), outcome,
                      rec.get("decision_date"), new_date or own_date(rec.get("court"), rec.get("full_text")),
                      (rec.get("date_extraction") or {}).get("metadata_date"),
                      rec.get("publication_date"), shard.name, rec.get("source_url"))
            if new_date or outcome.startswith("review_"):
                listed[row] = fields

    before, after = _groups(old), _groups({**old, **new})
    need = {r for g in (before, after) for m in g.values() if len(m) > 1 for r in m}
    length: dict[Row, int] = {}
    content: dict[Row, str] = {}
    vg_own: dict[Row, str | None] = {}
    for i, shard in enumerate(shards):
        for rec in _iter_records(shard):
            if isinstance(rec, dict) and (i, rec.get("decision_id")) in need:
                length[(i, rec["decision_id"])] = _pass1_len(rec)
                content[(i, rec["decision_id"])] = _content(rec)
                if rec.get("court") == VG:
                    vg_own[(i, rec["decision_id"])] = own_date(VG, rec.get("full_text"))
    lost_before = _losses(before, length, content, vg_own)
    held: set = set()
    while True:
        lost = _losses(_groups({**old, **{r: k for r, k in new.items() if r not in held}}),
                         length, content, vg_own) - lost_before
        if not lost:
            break
        hot = {new.get(r, old[r]) for r in lost}
        more = {r for r, k in new.items() if k in hot and r not in held}
        if not more:
            raise SystemExit(f"refusing: Pass 1 would lose {sorted(lost)[:5]}")
        held |= more
    final = _groups({**old, **{r: k for r, k in new.items() if r not in held}})
    for (i, did), (outcome, new_date, _k) in first.items():
        if (i, did) in held:
            outcome = "held_pass1_loss"
        stats[i][f"outcome:{outcome}"] += 1
        if (i, did) in listed:
            out = changes if new_date and (i, did) not in held else review
            if out:
                f = listed[(i, did)]
                out.write("\t".join(map(_tsv, (*f[:2], outcome, *f[3:]))) + "\n")
        stats[i]["rows_changed"] += bool(new_date) and (i, did) not in held
    for s in stats:
        s["pass1_folds_before"] = sum(len(m) - 1 for m in before.values())
        s["pass1_folds_after"] = sum(len(m) - 1 for m in final.values())
    return stats, held


def _write_tmp(shard: Path, i: int, held: set, now: str, expect: Counter) -> Path:
    tmp = shard.with_name(shard.name + ".tmp")
    if tmp.exists():
        raise SystemExit(f"refusing: {tmp} exists (a previous run died?); look, then remove it")
    lines = 0
    changed: set = set()
    with open(shard, "rb") as fin, open(tmp, "wb") as fout:
        for raw in fin:
            lines += 1
            try:
                rec = json.loads(raw)
            except ValueError:
                rec = None
            outcome, new_date, clear = decide(rec) if isinstance(rec, dict) else ("", None, False)
            if not new_date or (i, rec.get("decision_id")) in held:
                fout.write(raw)
                continue
            out = apply_change(rec, new_date, clear, outcome, now)
            _check_invariants(rec, out)
            changed.add(rec.get("decision_id"))
            fout.write(json.dumps(out, ensure_ascii=False).encode("utf-8") + b"\n")
        fout.flush()
        os.fsync(fout.fileno())
    if lines != expect["lines"] or len(changed) != expect["rows_changed"]:
        tmp.unlink()
        raise SystemExit(f"refusing: {shard}: writing saw {lines} lines / {len(changed)} changes, "
                         f"planning {expect['lines']} / {expect['rows_changed']}")
    return tmp


def run(shards: list[Path], apply: bool, review=None, changes=None) -> list[Counter]:
    if len(set(map(str, shards))) != len(shards):
        raise SystemExit("refusing: the same shard twice")
    before = [os.stat(s) for s in shards]
    stats, held = plan(shards, review, changes)
    todo = [(i, s) for i, s in enumerate(shards) if stats[i]["rows_changed"]]
    if not apply or not todo:
        return stats
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    day = time.strftime("%Y%m%d", time.gmtime())
    backups = {i: s.with_name(f"{s.name}.bak-zhdates-{day}") for i, s in todo}
    for b in backups.values():
        if b.exists():
            raise SystemExit(f"refusing to overwrite existing backup {b}")
    tmps: dict[int, Path] = {}
    try:
        for i, s in todo:
            tmps[i] = _write_tmp(s, i, held, now, stats[i])
        for i, s in enumerate(shards):
            st, b = os.stat(s), before[i]
            if (st.st_size, st.st_mtime_ns, st.st_ino) != (b.st_size, b.st_mtime_ns, b.st_ino):
                raise SystemExit(f"refusing: {s} changed while this ran (a scrape appending?)")
        for i, s in todo:
            os.link(s, backups[i])  # same inode, no extra space; not *.jsonl
            os.chmod(tmps[i], before[i].st_mode & 0o7777)
            os.replace(tmps[i], s)
            stats[i]["applied"] = 1
            print(f"rewrote {s}; backup {backups[i]}", file=sys.stderr)
    finally:
        for t in tmps.values():
            if t.exists():
                t.unlink()
    return stats


HEADER = "decision_id\tdocket\toutcome\tserved_date\town_date\tportal_date\tpublication_date\tshard\tsource_url\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("shards", nargs="+", type=Path, help="planned and written together")
    ap.add_argument("--apply", action="store_true", help="rewrite the shards (default: dry run)")
    ap.add_argument("--review", type=Path, help="TSV of the rows left for a human")
    ap.add_argument("--changes", type=Path, help="TSV of the rows that change")
    a = ap.parse_args(argv)
    for s in a.shards:
        if not s.exists():
            print(f"shard not found: {s}", file=sys.stderr)
            return 2
    print(("APPLY" if a.apply else "DRY RUN") + ": " + " ".join(map(str, a.shards)), file=sys.stderr)
    outs = [open(p, "w", encoding="utf-8") if p else None for p in (a.review, a.changes)]
    for o in outs:
        if o:
            o.write(HEADER)
    stats = run(a.shards, a.apply, *outs)
    for o in outs:
        if o:
            o.close()
    for s, st in zip(a.shards, stats):
        print(json.dumps({"shard": s.name, **{k: v for k, v in sorted(st.items()) if v}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
