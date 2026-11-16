#!/usr/bin/env python3
"""Build ``output/curia_vista.db`` from a parlament.ch OData snapshot.

    python -m search_stack.build_curia_vista_db \\
        --snapshot /path/to/snapshot-2026-11-16 \\
        --output output/curia_vista.db \\
        --page-cites N,S            # councils whose page derivation passed the golden set

Writes ``<output>.tmp`` and ``os.replace``s it over the live file, so
workers keep reading the old inode until they reopen (they open it
``?mode=ro&immutable=1``). Staging data goes to ``<output>.stage`` and is
deleted afterwards.

The DB is NOT CC0 (rights stay with the Parlamentsdienste); it is never
part of the Parquet export, the HuggingFace mirror or any pack.
"""
from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from search_stack.curia_vista import DerivedPassage, derive_pages, parse_text, text_hash  # noqa: E402

log = logging.getLogger("build_curia_vista_db")

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE sessions (
    session_id INTEGER PRIMARY KEY, abbreviation TEXT,
    name_de TEXT, name_fr TEXT, name_it TEXT,
    start_date TEXT, end_date TEXT, legislative_period INTEGER);
CREATE TABLE meetings (
    meeting_id INTEGER PRIMARY KEY, session_id INTEGER, council TEXT, date TEXT,
    begin TEXT, meeting_number INTEGER, label_de TEXT, ab_year INTEGER,
    publication_status TEXT);
CREATE TABLE subjects (
    subject_id INTEGER PRIMARY KEY, meeting_id INTEGER, sort_order INTEGER);
CREATE TABLE subject_businesses (
    subject_id INTEGER, business_number INTEGER, short_number TEXT,
    title_de TEXT, title_fr TEXT, title_it TEXT, sort_order INTEGER,
    PRIMARY KEY (subject_id, business_number));
CREATE TABLE businesses (
    business_number INTEGER PRIMARY KEY, short_number TEXT,
    type_abbr_de TEXT, type_abbr_fr TEXT, type_abbr_it TEXT,
    title_de TEXT, title_fr TEXT, title_it TEXT,
    submission_date TEXT, status_de TEXT, status_fr TEXT, status_it TEXT);
CREATE TABLE business_publications (
    business_number INTEGER, short_number TEXT, language TEXT,
    pub_type INTEGER, pub_type_name TEXT, title TEXT,
    year INTEGER, page INTEGER, volume TEXT);
CREATE TABLE debates (
    debate_id INTEGER PRIMARY KEY, subject_id INTEGER, meeting_id INTEGER,
    session_id INTEGER, session_name TEXT, council TEXT, date TEXT, ab_year INTEGER,
    flow_index INTEGER, sort_order INTEGER, type INTEGER,
    speaker TEXT, speaker_function TEXT, person_number INTEGER,
    canton TEXT, parl_group TEXT, language TEXT,
    page_start INTEGER, page_end INTEGER, page_certain INTEGER, page_max INTEGER,
    text_sha256 TEXT, vote_business TEXT, n_passages INTEGER);
CREATE TABLE passages (
    passage_id INTEGER PRIMARY KEY, debate_id INTEGER, seq INTEGER,
    page_start INTEGER, page_end INTEGER, page_certain INTEGER, page_max INTEGER,
    page_breaks TEXT, text TEXT);
"""

INDEXES = """
CREATE INDEX ix_sb_short ON subject_businesses(short_number);
CREATE INDEX ix_sb_subject ON subject_businesses(subject_id);
CREATE INDEX ix_b_short ON businesses(short_number);
CREATE INDEX ix_bp_key ON business_publications(pub_type, year, page, language);
CREATE INDEX ix_bp_short ON business_publications(short_number);
CREATE INDEX ix_d_subject ON debates(subject_id);
CREATE INDEX ix_d_flow ON debates(flow_index);
CREATE INDEX ix_d_page ON debates(council, ab_year, page_start);
CREATE INDEX ix_p_debate ON passages(debate_id, seq);
CREATE INDEX ix_p_page ON passages(page_start);
"""

_COUNCIL = {"NR": "N", "SR": "S", "V": "V", "N": "N", "S": "S"}
_DATE_RE = re.compile(r"/Date\((-?\d+)")


def _odata_date(v) -> str | None:
    """'/Date(944438400000)/' -> '1999-12-06'. +2 h keeps local midnights
    stored as 22:00/23:00 UTC on the right day."""
    m = _DATE_RE.match(v or "")
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) / 1000 + 7200, tz=timezone.utc).date().isoformat()


def _rows(snapshot: Path, entity: str, lang: str):
    p = snapshot / f"{entity}.{lang}.ndjson.gz"
    if not p.exists():
        log.warning("missing %s", p.name)
        return
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        for line in fh:
            yield json.loads(line)


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


_LEAD_INT = re.compile(r"^\s*(\d{1,5})")


def _lead_int(v):
    m = _LEAD_INT.match(str(v or ""))
    return int(m.group(1)) if m else None


def build(snapshot: Path, output: Path, page_cites: list[str], golden: Path | None = None) -> dict:
    t0 = time.time()
    if "dataset" in output.resolve().parts:
        # output/dataset/ is what publish.py uploads to HuggingFace (CC0).
        raise ValueError(f"refusing to build the Parlamentsdienste corpus inside {output.parent}")
    manifest = json.loads((snapshot / "manifest.json").read_text())
    tmp = output.with_name(output.name + ".tmp")
    stage = output.with_name(output.name + ".stage")
    for p in (tmp, stage):
        if p.exists():
            p.unlink()
    conn = sqlite3.connect(tmp)
    conn.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA page_size=8192;")
    conn.executescript(SCHEMA)

    # ---- sessions ----------------------------------------------------------
    sessions: dict[int, dict] = {}
    for lang in ("DE", "FR", "IT"):
        for r in _rows(snapshot, "Session", lang):
            s = sessions.setdefault(int(r["ID"]), {
                "abbr": r.get("Abbreviation"), "start": _odata_date(r.get("StartDate")),
                "end": _odata_date(r.get("EndDate")), "lp": r.get("LegislativePeriodNumber")})
            s[lang] = r.get("SessionName")
    conn.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?)", [
        (sid, s["abbr"], s.get("DE"), s.get("FR"), s.get("IT"), s["start"], s["end"], s["lp"])
        for sid, s in sessions.items()])

    # ---- meetings / subjects -------------------------------------------------
    meetings: dict[int, dict] = {}
    for r in _rows(snapshot, "Meeting", "DE"):
        council = _COUNCIL.get(r.get("CouncilAbbreviation") or "")
        date = _odata_date(r.get("Date"))
        meetings[int(r["ID"])] = {
            "session": r.get("IdSession"), "council": council, "date": date,
            "begin": r.get("Begin") or "", "number": r.get("MeetingNumber") or 0,
            "sort": r.get("SortOrder") or 0, "label": r.get("MeetingOrderText"),
            "status": r.get("PublicationStatus"),
            "year": int(date[:4]) if date else None}
    conn.executemany("INSERT INTO meetings VALUES (?,?,?,?,?,?,?,?,?)", [
        (mid, m["session"], m["council"], m["date"], m["begin"], m["number"], m["label"],
         m["year"], m["status"]) for mid, m in meetings.items()])
    subjects: dict[int, tuple[int, int]] = {}
    for r in _rows(snapshot, "Subject", "DE"):
        subjects[int(r["ID"])] = (_int(r.get("IdMeeting")), r.get("SortOrder") or 0)
    conn.executemany("INSERT INTO subjects VALUES (?,?,?)",
                     [(sid, m, so) for sid, (m, so) in subjects.items()])

    # ---- Geschäfte -----------------------------------------------------------
    conn.executemany("INSERT OR IGNORE INTO subject_businesses VALUES (?,?,?,?,?,?,?)", [
        (_int(r["IdSubject"]), _int(r["BusinessNumber"]), r.get("BusinessShortNumber"),
         r.get("TitleDE") or r.get("Title"), r.get("TitleFR"), r.get("TitleIT"),
         r.get("SortOrder")) for r in _rows(snapshot, "SubjectBusiness", "DE")])
    biz: dict[int, dict] = {}
    for lang in ("DE", "FR", "IT"):
        for r in _rows(snapshot, "Business", lang):
            b = biz.setdefault(int(r["ID"]), {"short": r.get("BusinessShortNumber"),
                                             "sub": _odata_date(r.get("SubmissionDate"))})
            b[lang] = (r.get("BusinessTypeAbbreviation"), r.get("Title"), r.get("BusinessStatusText"))
    conn.executemany("INSERT INTO businesses VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (bn, b["short"],
         *(b.get(lg, (None,))[0] for lg in ("DE", "FR", "IT")),
         *((b.get(lg) or (None, None))[1] for lg in ("DE", "FR", "IT")),
         b["sub"],
         *((b.get(lg) or (None, None, None))[2] for lg in ("DE", "FR", "IT")))
        for bn, b in biz.items()])
    pubs = []
    for lang in ("DE", "FR", "IT"):
        for r in _rows(snapshot, "Publication", lang):
            year, page = _lead_int(r.get("Year")), _lead_int(r.get("Page"))
            if year is None or page is None:
                continue  # ~5% carry literal 'null'
            pubs.append((_int(r.get("BusinessNumber")), r.get("BusinessShortNumber"), lang,
                         r.get("PublicationType"), r.get("PublicationTypeName"),
                         r.get("Title"), year, page, r.get("Volume")))
    conn.executemany("INSERT INTO business_publications VALUES (?,?,?,?,?,?,?,?,?)", pubs)
    conn.commit()

    # ---- transcripts: stage raw text, order by print flow ----------------------
    sconn = sqlite3.connect(stage)
    sconn.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;"
                        "CREATE TABLE raw (debate_id INTEGER PRIMARY KEY, text TEXT);")
    meta_rows = []
    batch = []
    for r in _rows(snapshot, "Transcript", "DE"):
        did = int(r["ID"])
        batch.append((did, r.get("Text")))
        if len(batch) >= 5000:
            sconn.executemany("INSERT INTO raw VALUES (?,?)", batch); batch = []
        sid = _int(r.get("IdSubject"))
        mid = subjects.get(sid, (None, 0))[0]
        m = meetings.get(mid) if mid else None
        md = r.get("MeetingDate") or ""
        date = f"{md[:4]}-{md[4:6]}-{md[6:8]}" if len(md) == 8 else (m or {}).get("date")
        council = (m or {}).get("council") or _COUNCIL.get(r.get("MeetingCouncilAbbreviation") or "")
        sess = _int(r.get("IdSession"))
        meta_rows.append({
            "id": did, "subject": sid, "meeting": mid, "session": sess,
            "council": council, "date": date,
            "year": int(date[:4]) if date else None,
            "sort": r.get("SortOrder") or 0, "type": r.get("Type"),
            "speaker": (r.get("SpeakerFullName") or "").strip() or None,
            "function": r.get("SpeakerFunction"), "person": r.get("PersonNumber"),
            "canton": r.get("CantonAbbreviation"), "group": r.get("ParlGroupAbbreviation"),
            "lang": r.get("LanguageOfText"), "sha": text_hash(r.get("Text")),
            "vote": r.get("VoteBusinessShortNumber"),
            "final": (m or {}).get("status") == "final",
            "subject_sort": subjects.get(sid, (None, 0))[1],
            "mkey": ((m or {}).get("date") or "", (m or {}).get("begin") or "",
                     (m or {}).get("number") or 0, (m or {}).get("sort") or 0, mid or 0),
        })
    if batch:
        sconn.executemany("INSERT INTO raw VALUES (?,?)", batch)
    sconn.commit()
    log.info("staged %d transcripts (%.0fs)", len(meta_rows), time.time() - t0)

    meta_rows.sort(key=lambda x: (x["council"] or "~", x["year"] or 0,
                                  x["meeting"] is None or not x["final"], x["mkey"],
                                  x["subject_sort"], x["subject"] or 0, x["sort"], x["id"]))
    volumes: dict[tuple, list[dict]] = {}
    orphans = 0
    for i, x in enumerate(meta_rows):
        x["flow"] = i
        if x["meeting"] is None or not x["final"]:
            orphans += 1
            x["vol"] = None
            continue
        volumes.setdefault((x["council"], x["year"]), []).append(x)

    passage_id = 0
    n_pass = 0
    sessions_name = {sid: s.get("DE") for sid, s in sessions.items()}
    for vol in sorted(volumes, key=lambda k: (k[0] or "", k[1] or 0)) + [None]:
        items = volumes[vol] if vol else [x for x in meta_rows if "vol" in x]
        flow = []
        for x in items:
            raw = sconn.execute("SELECT text FROM raw WHERE debate_id=?", (x["id"],)).fetchone()[0]
            flow.append((x["id"], parse_text(raw)))
        if vol:
            derived = derive_pages(flow)
        else:  # no meeting / draft meeting: text served, pages unknown
            derived = [DerivedPassage(did, seq, p.text, p.breaks, None, None)
                       for did, paras in flow for seq, p in enumerate(paras)]
        by_debate: dict[int, list] = {}
        rows = []
        for d in derived:
            by_debate.setdefault(d.debate_id, []).append(d)
            if not d.text:
                continue
            passage_id += 1
            rows.append((passage_id, d.debate_id, d.seq, d.page_start, d.page_end,
                         int(d.certain and d.page_start is not None), d.page_max,
                         json.dumps(d.breaks) if d.breaks else None, d.text))
        conn.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?,?)", rows)
        n_pass += len(rows)
        drows = []
        for x in items:
            ps = by_debate.get(x["id"], [])
            starts = [p.page_start for p in ps if p.page_start]
            ends = [p.page_end for p in ps if p.page_end]
            certain = bool(starts) and all(p.certain for p in ps if p.text)
            pmax = max([p.page_max for p in ps if p.page_max] or [0]) or None
            drows.append((x["id"], x["subject"], x["meeting"], x["session"],
                          sessions_name.get(x["session"]), x["council"], x["date"], x["year"],
                          x["flow"], x["sort"], x["type"], x["speaker"], x["function"],
                          x["person"], x["canton"], x["group"], x["lang"],
                          min(starts) if starts else None, max(ends) if ends else None,
                          int(certain), pmax,
                          x["sha"], x["vote"], sum(1 for p in ps if p.text)))
        conn.executemany("INSERT INTO debates VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", drows)
        conn.commit()
        if vol:
            log.info("volume %s %s: %d blocks", vol[0], vol[1], len(items))
    sconn.close()
    stage.unlink()

    log.info("indexing (%d passages)", n_pass)
    conn.executescript(INDEXES)
    conn.executescript(
        "CREATE VIRTUAL TABLE passages_fts USING fts5(text, content='passages', "
        "content_rowid='passage_id', tokenize='unicode61 remove_diacritics 2');"
        "INSERT INTO passages_fts(passages_fts) VALUES('rebuild');"
        "INSERT INTO passages_fts(passages_fts) VALUES('optimize');")

    finished = [v.get("finished") for v in manifest.get("files", {}).values() if v.get("finished")]
    years = conn.execute("SELECT MIN(date), MAX(date), COUNT(*) FROM debates").fetchone()
    stats = {
        "debates": years[2], "passages": n_pass, "first_date": years[0], "last_date": years[1],
        "unplaced_blocks": orphans,
        "passages_page_uncertain": conn.execute(
            "SELECT COUNT(*) FROM passages WHERE page_start IS NOT NULL AND page_certain = 0").fetchone()[0],
        "geschaefte_with_debates": conn.execute(
            "SELECT COUNT(DISTINCT short_number) FROM subject_businesses").fetchone()[0],
    }
    meta = {
        "source": manifest.get("source"),
        "licence": manifest.get("licence"),
        "downloaded": max(finished) if finished else None,
        "snapshot": str(snapshot.name),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "page_cites_councils": ",".join(page_cites),
        "golden_set": golden.read_text() if golden and golden.exists() else None,
        "stats": json.dumps(stats),
    }
    conn.executemany("INSERT INTO meta VALUES (?,?)", list(meta.items()))
    conn.commit()
    conn.execute("PRAGMA query_only=1")
    ok = conn.execute("PRAGMA quick_check").fetchone()[0]
    conn.close()
    if ok != "ok":
        raise RuntimeError(f"quick_check failed: {ok}")
    os.replace(tmp, output)
    log.info("wrote %s in %.0fs: %s", output, time.time() - t0, stats)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--page-cites", default="",
                    help="comma list of councils (N,S,V) whose page cites are served; empty = none")
    ap.add_argument("--golden", type=Path, help="golden-set result JSON to embed in meta")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    councils = [c.strip().upper() for c in args.page_cites.split(",") if c.strip()]
    bad = [c for c in councils if c not in ("N", "S", "V")]
    if bad:
        ap.error(f"unknown council(s): {bad}")
    build(args.snapshot, args.output, councils, args.golden)
    return 0


if __name__ == "__main__":
    sys.exit(main())
