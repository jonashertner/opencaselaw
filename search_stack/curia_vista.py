"""Amtliches Bulletin (Curia Vista) — shared parsing, page derivation,
citation and read helpers for ``output/curia_vista.db``.

Source: the parlament.ch OData service (``Transcript`` and the tables that
join a debate to its meeting, session and Geschäft). The transcripts are the
verbatim Wortprotokolle of the Federal Assembly from the 1999 Wintersession
on. **They are not CC0.** All rights remain with the Parlamentsdienste der
Bundesversammlung (or the lawful authors); reuse requires language-specific
attribution, unaltered content and a visible download date. Every response
that reproduces their text carries :func:`attribution`, and nothing from this
DB may enter the Parquet export, the HuggingFace mirror or any pack.

Official page numbers
---------------------
Verbalix text carries inline ``[PAGE n]`` markers, each the *start* of AB
page n. Text before a marker is on page n-1. The page of any passage is the
nearest preceding marker in flow order (meeting → Subject.SortOrder →
Transcript.SortOrder), carried across subjects and meetings of the same
council within the same AB year; passages before the first marker of a
year are on (first marker − 1). The derivation was checked against court
citations of AB pages before page cites were switched on (see
``meta.page_cites`` and ``docs/claude/curia-vista-2026-11-16/``).

Citation forms (BGer Zitierregeln Rz. 316–317, and the forms the courts use):
DE ``AB 2000 N 123`` / ``AB 2000 S 45``; FR ``BO 2000 CN 123`` /
``BO 2000 CE 45``; IT ``BU 2000 CN 123`` / ``BU 2000 CS 45``; the
Vereinigte Bundesversammlung prints ``V`` in every language (``AB 2003 V 5``,
as parlament.ch renders it).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# Attribution (modelled on mcp_server._ECHR_ATTRIBUTION)
# --------------------------------------------------------------------------

_ATTRIBUTION_HOLDER = {
    "de": "Parlamentsdienste der Bundesversammlung, Bern",
    "fr": "Services du Parlement de l'Assemblée fédérale, Berne",
    "it": "Servizi del Parlamento dell'Assemblea federale, Berna",
}

_ATTRIBUTION_TEMPLATE = {
    "de": ("Quelle: {holder} (Amtliches Bulletin der Bundesversammlung, "
           "Open-Data-Schnittstelle ws.parlament.ch; heruntergeladen am {date}). "
           "Unveränderter Wortlaut; alle Rechte bei den Parlamentsdiensten oder den "
           "rechtmässigen Urhebern. Keine amtliche Veröffentlichung; nicht Teil der "
           "CC0-Widmung dieses Projekts."),
    "fr": ("Source : {holder} (Bulletin officiel de l'Assemblée fédérale, "
           "interface open data ws.parlament.ch ; téléchargé le {date}). Texte non "
           "modifié ; tous droits réservés aux Services du Parlement ou aux auteurs "
           "légitimes. Pas une publication officielle ; exclu de la dédicace CC0 de "
           "ce projet."),
    "it": ("Fonte: {holder} (Bollettino ufficiale dell'Assemblea federale, "
           "interfaccia open data ws.parlament.ch; scaricato il {date}). Testo non "
           "modificato; tutti i diritti restano ai Servizi del Parlamento o agli "
           "autori legittimi. Non è una pubblicazione ufficiale; escluso dalla "
           "dedica CC0 di questo progetto."),
}


def attribution(lang: str | None, downloaded: str | None) -> str:
    """Language-specific attribution required by the Parlamentsdienste.

    ``downloaded`` is the snapshot/delta download date (ISO); the terms
    require it to stay visible wherever the text is shown."""
    lang = (lang or "de").lower()[:2]
    if lang not in _ATTRIBUTION_TEMPLATE:
        lang = "de"
    return _ATTRIBUTION_TEMPLATE[lang].format(
        holder=_ATTRIBUTION_HOLDER[lang], date=(downloaded or "unbekannt")[:10])


# --------------------------------------------------------------------------
# Citation helper — the ONLY place an AB/BO/BU string is built (R1)
# --------------------------------------------------------------------------

_SERIES = {"de": "AB", "fr": "BO", "it": "BU"}
_COUNCIL_LETTER = {
    "de": {"N": "N", "S": "S", "V": "V"},
    "fr": {"N": "CN", "S": "CE", "V": "V"},
    "it": {"N": "CN", "S": "CS", "V": "V"},
}
COUNCILS = ("N", "S", "V")


def ab_citation(year: int | None, council: str | None, page_start: int | None,
                page_end: int | None = None, lang: str = "de") -> str | None:
    """Official Amtliches Bulletin cite, or None when any part is unknown.

    ``page_end`` one past ``page_start`` gives "f."; further gives a range."""
    lang = (lang or "de").lower()[:2]
    if lang not in _SERIES:
        lang = "de"
    if not year or council not in COUNCILS or not page_start:
        return None
    base = f"{_SERIES[lang]} {int(year)} {_COUNCIL_LETTER[lang][council]} {int(page_start)}"
    if page_end and int(page_end) > int(page_start):
        if int(page_end) == int(page_start) + 1:
            return base + (" f." if lang == "de" else " s." if lang == "fr" else " seg.")
        return f"{base}–{int(page_end)}"
    return base


def ab_citations(year, council, page_start, page_end=None) -> dict:
    """``citation_string_{de,fr,it}`` fields for one passage or debate."""
    return {f"citation_string_{lg}": ab_citation(year, council, page_start, page_end, lg)
            for lg in ("de", "fr", "it")}


# --------------------------------------------------------------------------
# Verbalix text parsing
# --------------------------------------------------------------------------

_PAGE_RE = re.compile(r"\[PAGE\s+(\d{1,5})\]")
# Verbalix layout/control tags. Inventory of the 2026-11-16 snapshot
# (350,775 transcripts): [GZ] 381,071, [VS] 337,791, [NB] 98,757,
# [NAM] 31,418 — nothing else. Bracketed prose ("[Heiterkeit]", "[EU]",
# "[RVOG]") is text and is kept.
_CONTROL_RE = re.compile(r"\[(?:GZ|VS|NB|NAM)\]")
_P_RE = re.compile(r"<p\b[^>]*>(.*?)</p>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v ]+")


@dataclass
class Paragraph:
    text: str
    # (char offset in ``text``, page) for every [PAGE n] marker in the paragraph
    breaks: list[tuple[int, int]] = field(default_factory=list)


def _clean_fragment(s: str) -> str:
    s = _TAG_RE.sub("", s)
    s = _CONTROL_RE.sub("", s)
    s = html.unescape(s)
    return _WS_RE.sub(" ", s)


def parse_text(raw: str | None) -> list[Paragraph]:
    """Split Verbalix HTML into paragraphs with page-break offsets.

    The returned text is the stored, verbatim wording: markup and control
    tags removed, page markers removed (their position kept in ``breaks``),
    whitespace collapsed. Nothing else is changed."""
    if not raw:
        return []
    chunks = _P_RE.findall(raw)
    if not chunks:
        chunks = [raw]
    out: list[Paragraph] = []
    for chunk in chunks:
        pages: list[int] = []

        def _mark(m, pages=pages):
            pages.append(int(m.group(1)))
            return "\x00"

        # Markers become a sentinel that survives tag stripping, unescaping
        # and whitespace collapsing; their offsets are read off afterwards.
        parts = _clean_fragment(_PAGE_RE.sub(_mark, chunk)).split("\x00")
        text = parts[0]
        breaks: list[tuple[int, int]] = []
        for page, part in zip(pages, parts[1:]):
            if text.endswith(" ") and part.startswith(" "):
                part = part[1:]
            breaks.append((len(text), page))
            text += part
        lead = len(text) - len(text.lstrip(" "))
        text = text.strip(" ")
        breaks = [(min(len(text), max(0, o - lead)), pg) for o, pg in breaks]
        if text or breaks:
            # a marker in an otherwise empty paragraph still moves the page
            out.append(Paragraph(text, breaks))
    return out


def text_hash(raw: str | None) -> str:
    return hashlib.sha256((raw or "").encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Page derivation
# --------------------------------------------------------------------------

@dataclass
class DerivedPassage:
    debate_id: int
    seq: int
    text: str
    breaks: list[tuple[int, int]]
    page_start: int | None
    page_end: int | None
    # False when the passage has text between two markers that are not
    # consecutive pages (a marker is missing, or the flow jumps): the
    # printed page of that text cannot be read off the markers.
    certain: bool = True
    page_max: int | None = None  # with certain=False: the last page it can be on


def derive_pages(flow: list[tuple[int, list[Paragraph]]]) -> list[DerivedPassage]:
    """Assign AB pages to every paragraph of one council-year volume.

    ``flow`` is the volume's debates in print order: (debate_id, paragraphs).
    Passages before the volume's first marker get (first marker − 1); a
    volume without any marker leaves every page None.

    Checked against the printed volume (scripts/curia_vista_printed_check.py):
    when a ``[PAGE n]`` marker is missing, the whole of page n derives as
    n−1. So text lying between two markers that are not consecutive is
    flagged ``certain=False`` (with ``page_max``) and never cited."""
    out: list[DerivedPassage] = []
    current: int | None = None
    pending: list[DerivedPassage] = []
    open_: list[DerivedPassage] = []  # passages with text since the last marker

    def close_span(next_page: int) -> None:
        if current is not None and next_page != current + 1:
            for p in open_:
                p.certain = False
                p.page_max = max(p.page_max or 0, max(current, next_page - 1))

    for debate_id, paras in flow:
        for seq, para in enumerate(paras):
            if para.breaks and para.breaks[0][0] == 0:
                start = para.breaks[0][1]
            else:
                start = current
            end = para.breaks[-1][1] if para.breaks else start
            dp = DerivedPassage(debate_id, seq, para.text, para.breaks, start, end)
            if current is None and para.breaks:
                first = para.breaks[0][1]
                for p in pending:
                    p.page_start = p.page_end = first - 1
                pending = []
                if dp.page_start is None:
                    dp.page_start = first - 1
            elif current is None:
                pending.append(dp)
            # walk the markers inside this paragraph
            pos = 0
            for off, page in para.breaks:
                if off > pos and dp.text:
                    open_.append(dp)  # text before this marker lies in the closing span
                close_span(page)
                open_ = []
                current = page
                pos = off
            if dp.text and len(dp.text) > pos:
                open_.append(dp)
            out.append(dp)
    return out


def page_at(passage_page_start: int | None, breaks, offset: int) -> int | None:
    """Page of the character at ``offset`` inside a stored passage."""
    page = passage_page_start
    for o, p in breaks or []:
        if o <= offset:
            page = p
    return page


# --------------------------------------------------------------------------
# Read side (serving)
# --------------------------------------------------------------------------

def open_ro(path: str | Path) -> sqlite3.Connection | None:
    p = Path(path)
    if not p.exists():
        return None
    conn = sqlite3.connect(f"file:{p}?mode=ro&immutable=1", uri=True,
                           check_same_thread=False, timeout=0.5)
    conn.row_factory = sqlite3.Row
    return conn


def read_meta(conn: sqlite3.Connection) -> dict:
    try:
        return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta")}
    except sqlite3.Error:
        return {}


def page_cites_enabled(meta: dict, council: str | None) -> bool:
    """Page cites are served only for councils the golden set verified."""
    allowed = {c.strip() for c in (meta.get("page_cites_councils") or "").split(",") if c.strip()}
    return bool(council) and council in allowed


def viewer_url(subject_id: int | None, lang: str = "de") -> str | None:
    if not subject_id:
        return None
    lang = lang if lang in ("de", "fr", "it") else "de"
    return (f"https://www.parlament.ch/{lang}/ratsbetrieb/amtliches-bulletin/"
            f"amtliches-bulletin-die-verhandlungen?SubjectId={int(subject_id)}")


_SHORT_NUMBER_RE = re.compile(r"^\s*(\d{2})\.(\d{3,4})\s*$")


def business_number_from_short(short: str | None) -> int | None:
    """'99.018' -> 19990018, '00.3456' -> 20003456 (Curia Vista BusinessNumber)."""
    m = _SHORT_NUMBER_RE.match(short or "")
    if not m:
        return None
    yy, n = int(m.group(1)), m.group(2)
    year = 1900 + yy if yy >= 50 else 2000 + yy
    return int(f"{year}{int(n):04d}")


def _cite_block(meta: dict, council, year, start, end, certain=True, page_max=None) -> dict:
    if page_cites_enabled(meta, council) and certain:
        return ab_citations(year, council, start, end)
    out = {f"citation_string_{lg}": None for lg in ("de", "fr", "it")}
    if page_cites_enabled(meta, council) and not certain and start:
        out["page_status"] = "uncertain"
        out["page_range"] = [start, max(page_max or start, end or start)]
    return out


def _business_rows(conn, subject_ids: list[int]) -> dict[int, list[dict]]:
    if not subject_ids:
        return {}
    out: dict[int, list[dict]] = {}
    q = ",".join("?" * len(subject_ids))
    for r in conn.execute(
            f"SELECT subject_id, short_number, title_de, title_fr, title_it "
            f"FROM subject_businesses WHERE subject_id IN ({q}) ORDER BY sort_order",
            subject_ids):
        out.setdefault(r["subject_id"], []).append({
            "business": r["short_number"], "title_de": r["title_de"],
            "title_fr": r["title_fr"], "title_it": r["title_it"]})
    return out


def search(conn: sqlite3.Connection, fts_query: str, *, council: str | None = None,
           date_from: str | None = None, date_to: str | None = None,
           business: str | None = None, speaker: str | None = None,
           language: str | None = None, limit: int = 10) -> list[dict]:
    """FTS5 search over passages; one hit per debate (its best passage).

    ``fts_query`` must already be sanitised (mcp_server._sanitize_fts5)."""
    meta = read_meta(conn)
    where = ["passages_fts MATCH ?"]
    params: list = [fts_query]
    if council:
        where.append("d.council = ?"); params.append(council)
    if date_from:
        where.append("d.date >= ?"); params.append(date_from)
    if date_to:
        where.append("d.date <= ?"); params.append(date_to)
    if language:
        where.append("d.language = ?"); params.append(language.upper())
    if speaker:
        where.append("d.speaker LIKE ?"); params.append(f"%{speaker}%")
    if business:
        where.append("d.subject_id IN (SELECT subject_id FROM subject_businesses "
                     "WHERE short_number = ?)")
        params.append(business.strip())
    sql = f"""
        SELECT p.passage_id, p.debate_id, p.page_start, p.page_end, p.page_certain, p.page_max,
               snippet(passages_fts, 0, '«', '»', ' … ', 24) AS snip,
               bm25(passages_fts) AS score,
               d.subject_id, d.council, d.date, d.ab_year, d.speaker,
               d.speaker_function, d.parl_group, d.canton, d.language, d.type
          FROM passages_fts
          JOIN passages p ON p.passage_id = passages_fts.rowid
          JOIN debates d ON d.debate_id = p.debate_id
         WHERE {' AND '.join(where)}
         ORDER BY score
         LIMIT ?"""
    params.append(max(1, min(int(limit), 50)) * 4)
    seen: dict[int, dict] = {}
    for r in conn.execute(sql, params):
        if r["debate_id"] in seen:
            continue
        seen[r["debate_id"]] = {
            "debate_id": r["debate_id"], "passage_id": r["passage_id"],
            "date": r["date"], "council": r["council"], "speaker": r["speaker"],
            "speaker_function": r["speaker_function"] or None,
            "parl_group": r["parl_group"] or None, "canton": r["canton"] or None,
            "language": r["language"], "snippet": r["snip"],
            "page_start": r["page_start"], "page_end": r["page_end"],
            **_cite_block(meta, r["council"], r["ab_year"], r["page_start"], r["page_end"],
                          bool(r["page_certain"]), r["page_max"]),
            "url": viewer_url(r["subject_id"], (r["language"] or "de").lower()),
            "_subject_id": r["subject_id"],
        }
        if len(seen) >= limit:
            break
    hits = list(seen.values())
    biz = _business_rows(conn, sorted({h["_subject_id"] for h in hits}))
    for h in hits:
        h["businesses"] = biz.get(h.pop("_subject_id"), [])
    return hits


def get_debate(conn: sqlite3.Connection, debate_id: int, passage_id: int | None = None,
               max_chars: int = 60000) -> dict | None:
    """One speech/vote/procedural block with its passages and per-passage cites."""
    meta = read_meta(conn)
    d = conn.execute("SELECT * FROM debates WHERE debate_id = ?", (int(debate_id),)).fetchone()
    if d is None:
        return None
    passages = []
    used = 0
    truncated = False
    for p in conn.execute("SELECT * FROM passages WHERE debate_id = ? ORDER BY seq",
                          (d["debate_id"],)):
        if not p["text"]:
            continue
        if used + len(p["text"]) > max_chars and passages:
            truncated = True
            break
        used += len(p["text"])
        passages.append({
            "passage_id": p["passage_id"], "seq": p["seq"], "text": p["text"],
            "page_start": p["page_start"], "page_end": p["page_end"],
            "page_breaks": json.loads(p["page_breaks"]) if p["page_breaks"] else [],
            **_cite_block(meta, d["council"], d["ab_year"], p["page_start"], p["page_end"],
                          bool(p["page_certain"]), p["page_max"]),
            **({"requested": True} if passage_id and p["passage_id"] == int(passage_id) else {}),
        })
    lang = (d["language"] or "de").lower()
    biz = _business_rows(conn, [d["subject_id"]]).get(d["subject_id"], [])
    return {
        "debate_id": d["debate_id"], "date": d["date"], "council": d["council"],
        "session": d["session_name"], "speaker": d["speaker"],
        "speaker_function": d["speaker_function"] or None,
        "parl_group": d["parl_group"] or None, "canton": d["canton"] or None,
        "language": d["language"], "type": d["type"],
        "page_start": d["page_start"], "page_end": d["page_end"],
        **_cite_block(meta, d["council"], d["ab_year"], d["page_start"], d["page_end"],
                      bool(d["page_certain"]), d["page_max"]),
        "businesses": biz, "url": viewer_url(d["subject_id"], lang),
        "passages": passages, "truncated": truncated,
        "page_cites": "verified" if page_cites_enabled(meta, d["council"]) else "withheld",
        "attribution": attribution(lang, meta.get("downloaded")),
    }


def business_debates(conn: sqlite3.Connection, short_number: str, limit: int = 200) -> dict | None:
    """Every debate block under one Geschäft, in print order, with cites."""
    meta = read_meta(conn)
    b = conn.execute("SELECT * FROM businesses WHERE short_number = ?",
                     (short_number.strip(),)).fetchone()
    rows = conn.execute(
        """SELECT d.debate_id, d.date, d.council, d.ab_year, d.speaker, d.speaker_function,
                  d.parl_group, d.canton, d.language, d.type, d.page_start, d.page_end,
                  d.page_certain, d.page_max, d.subject_id
             FROM debates d
            WHERE d.subject_id IN (SELECT subject_id FROM subject_businesses WHERE short_number = ?)
            ORDER BY d.flow_index LIMIT ?""", (short_number.strip(), int(limit) + 1)).fetchall()
    if b is None and not rows:
        return None
    items = [{
        "debate_id": r["debate_id"], "date": r["date"], "council": r["council"],
        "speaker": r["speaker"], "speaker_function": r["speaker_function"] or None,
        "parl_group": r["parl_group"] or None, "canton": r["canton"] or None,
        "language": r["language"], "type": r["type"],
        "page_start": r["page_start"], "page_end": r["page_end"],
        **_cite_block(meta, r["council"], r["ab_year"], r["page_start"], r["page_end"],
                      bool(r["page_certain"]), r["page_max"]),
    } for r in rows[:limit]]
    out = {
        "business": short_number.strip(),
        "title_de": b["title_de"] if b else None, "title_fr": b["title_fr"] if b else None,
        "title_it": b["title_it"] if b else None,
        "business_type": b["type_abbr_de"] if b else None,
        "debates": items, "debates_truncated": len(rows) > limit,
        "bbl_publications": publications_for_business(conn, short_number),
        "attribution": attribution("de", meta.get("downloaded")),
    }
    if items:
        out["url"] = viewer_url(rows[0]["subject_id"], "de")
    return out


def publications_for_business(conn, short_number: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT language, pub_type_name AS type, title, year, page
             FROM business_publications WHERE short_number = ? AND pub_type = 1
            ORDER BY year, page, language""", (short_number.strip(),))]


def debates_for_bbl(conn: sqlite3.Connection, keys: list[tuple]) -> dict:
    """Map (bbl_year, bbl_page, language[, volume]) of a Botschaft to the
    Geschäfte that carry it in Curia Vista and a per-council summary of
    their debates. Before 1999 a BBl year has several volumes and pages
    recur, so a volume on both sides must agree.

    Returns {key: [{"business", "title", "debates": {council: {...}}}]}."""
    meta = read_meta(conn)
    out: dict = {}
    for key in keys:
        year, page, lang = key[:3]
        vol = key[3] if len(key) > 3 else None
        rows = conn.execute(
            """SELECT DISTINCT short_number FROM business_publications
                WHERE pub_type = 1 AND year = ? AND page = ? AND language = ?
                  AND (? IS NULL OR volume IS NULL OR UPPER(volume) = ?)""",
            (int(year), int(page), (lang or "de").upper(), vol, vol)).fetchall()
        items = []
        for r in rows:
            sn = r["short_number"]
            b = conn.execute("SELECT title_de, title_fr, title_it FROM businesses "
                             "WHERE short_number = ?", (sn,)).fetchone()
            summary = {}
            for c in conn.execute(
                    """SELECT d.council, MIN(d.date) AS first, MAX(d.date) AS last,
                              COUNT(*) AS n, MIN(d.flow_index) AS fi
                         FROM debates d
                        WHERE d.subject_id IN (SELECT subject_id FROM subject_businesses
                                                WHERE short_number = ?)
                        GROUP BY d.council""", (sn,)):
                first = conn.execute(
                    "SELECT p.page_start, p.page_certain, d.ab_year FROM passages p "
                    "JOIN debates d ON d.debate_id = p.debate_id WHERE d.flow_index = ? "
                    "ORDER BY p.seq LIMIT 1", (c["fi"],)).fetchone()
                summary[c["council"]] = {
                    "first_date": c["first"], "last_date": c["last"], "blocks": c["n"],
                    **({"first_" + k: v for k, v in _cite_block(
                        meta, c["council"], first["ab_year"], first["page_start"], None,
                        bool(first["page_certain"])).items()
                        if k.startswith("citation_string")}
                       if first else {}),
                }
            title_key = "title_" + ((lang or "de").lower() if (lang or "de").lower() in ("de", "fr", "it") else "de")
            items.append({"business": sn, "title": b[title_key] if b else None,
                          "debates": summary})
        if items:
            out[key] = items
    return out
