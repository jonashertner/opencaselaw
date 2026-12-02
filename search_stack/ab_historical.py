"""Amtliches Bulletin 1891-1999 from the Federal Archives' scans.

The Federal Assembly's debates before Curia Vista (which starts with the
1999 Wintersession) exist as scanned, OCR'd PDFs in the Bundesarchiv's
"Digitale Amtsdruckschriften" portal (``www.amtsdruckschriften.bar.admin.ch``),
one PDF per text unit: one Geschäft debated in one council at one sitting
("Voranschlag des Bundes für 1926. Ermächtigung.", Nationalrat, 8.2.1926,
pages 1-9), plus the volume's cover, title page, contents and speakers'
list. The same host and the same polite fetcher serve the historical
Bundesblatt (``botschaft_historical.py``); the SOCKS tunnel route
(``BAR_PROXY``) applies here too.

Source. The Bundesarchiv publishes the whole portal as open data
(opendata.swiss dataset ``ads``, terms_open: free use, attribution
recommended), one ZIP read here by HTTP range (``search_stack/ads_zip.py``):

``index-ads``
    ``index/ads.jsonl`` from the archive's ``metadata_ads.csv``: every
    Bulletin unit (46,917, 1891-1999), each with date, volume,
    Geschäftsnummer and page range.

``fetch-ads``
    The units' PDFs from the ZIP (contiguous, ~28 GB, minutes at the
    server's speed), CRC-checked, into ``pdf/<year>/<id>.pdf``.

The portal subcommands below came first and remain as a fallback (e.g. a
unit the open-data copy lists as missing); they are not needed for a full
load. Note: the portal's date search misses the Nationalrat and Ständerat
units after 1976 (no indexed date), so ``discover`` alone is incomplete;
``discover-ids`` lists by reference number instead.

``discover``
    Lists every text unit through the portal's advanced search
    (``execQuery.do`` / ``export.do``, not robots-disallowed). A query
    shows at most 100 hits ("les 100 les plus pertinents"), so the date
    range is halved until a query returns fewer than 100 and the count is
    exact; a single day that still has 100 or more is split by council,
    then by text category. One JSONL file per year (``index/<year>.jsonl``,
    written ``.tmp`` -> ``os.replace``), so a stopped run resumes at the
    first missing year.

``fetch``
    Downloads the PDFs (``viewOrigDoc/<id>.pdf?ID=<id>``) to
    ``pdf/<year>/<id>.pdf`` on the data volume, serially, through
    ``PoliteFetcher`` (>= 2.5 s apart, backoff, hard stop after three
    failures in a row, ``--max-per-run``). State in ``fetch_state.db``.

``parse``
    Reads each PDF: the archive's catalogue sheet (the last page: year,
    volume, session, council, sitting, Geschäftsnummer, date, pages, Ref.
    No), then every scanned page's text layer (the archive's own OCR;
    Tesseract only where a page has none, flagged ``ocr_source =
    'tesseract'``). Writes ``pages.jsonl.gz`` for the curia_vista builder.

Page numbers (R1). A text unit's PDF holds the printed pages
``page_from`` .. ``page_to`` in order (the first and last may be shared
with the neighbouring unit), then the catalogue sheet. A scanned page gets
a printed page number only when it is certain:

* the scan has exactly ``page_to - page_from + 1`` pages and no running
  head on any of them contradicts ``page_from + i``; or
* otherwise, page by page, where the running head printed on the page
  ("— 7 —", "- 7 -", "7") reads exactly ``page_from + i``.

Everything else is stored with ``printed_page = NULL`` and served without
a cite. The cite string itself is built only in
``curia_vista.ab_citation`` / ``hist_citation``.

Licence. The scans are the Bundesarchiv's reproduction of the official
Bulletin (digitised by the Parlamentsdienste, as the catalogue sheet
says); the admin.ch terms of use apply to the portal. Like Curia Vista,
none of this goes into the CC0 Parquet, HuggingFace or pack exports.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import html
import io
import json
import logging
import os
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator
from urllib.parse import urlencode

from search_stack.bar_fetcher import FetchStopped, PoliteFetcher

log = logging.getLogger("ab_historical")

BASE = "https://www.amtsdruckschriften.bar.admin.ch"
FIRST_YEAR = 1891
LAST_YEAR = 1999
# Curia Vista's first sitting. BAR items dated on or after it are the
# same debates as Curia Vista's and are not counted twice.
CURIA_VISTA_START = "1999-12-06"

# Text categories of the Amtliches Bulletin in the portal ("AB_*").
AB_CATEGORIES = (
    "AB_VER", "AB_FRAH", "AB_JINH", "AB_SR", "AB_INH", "AB_SIN", "AB_PIN",
    "AB_IP", "AB_MO", "AB_POST", "AB_VORBR", "AB_VORP", "AB_PET", "AB_ANF",
    "AB_EMPF",
)
# Front and back matter of a volume: listed, fetched, never a debate.
FRONT_MATTER_TITLES = {
    "umschlag", "titelblatt", "inhalt", "rednerliste", "inhaltsverzeichnis", "sachregister",
    "couverture", "frontispice", "index", "liste des orateurs", "table des matières",
}


class HtmlFetcher(PoliteFetcher):
    """``PoliteFetcher`` for the portal's HTML pages.

    Same pacing, backoff and hard stop; a 200 counts as a page only when it
    is HTML and not the portal's own error page ("Erreur de
    l'application"), which it serves when a search has no session context.
    """

    @staticmethod
    def _soft_block_reason(body: bytes, headers: dict | None) -> str | None:  # type: ignore[override]
        return html_failure_reason(body, headers)


HTML_ERROR_MARKERS = (
    "erreur de l'application".encode(), b"applikationsfehler",
    b"fehler der applikation", "errore dell'applicazione".encode(),
    b"application error",
)


def html_failure_reason(body: bytes, headers: dict | None) -> str | None:
    head = body[:300000].lower()
    if len(body) < 1024 or b"<html" not in head[:8192]:
        ctype = (headers or {}).get("content-type", "")
        return f"not an HTML page ({ctype or 'no content-type'}, {len(body)} bytes)"
    if any(m in head for m in HTML_ERROR_MARKERS):
        return "portal error page"
    for m in (b"captcha", b"too many requests", b"rate limit", b"access denied"):
        if m in head:
            return f"{m.decode()} page"
    return None


# ── discovery: parsing the result list ─────────────────────────────────

# "1 à 25 sur 39", "1 bis 25 von 39", "1 a 25 di 39"; capped:
# "1 à 25 sur les 100 les plus pertinents", "... von den 100 relevantesten".
_STATUS_RE = re.compile(r'class="helpLink"[^>]*>\s*([^<]*\d[^<]*)</a>\s*</span>')
_INT_RE = re.compile(r"\d+")
_CAPPED_RE = re.compile(r"pertinent|relevant", re.I)
_ROW_SPLIT = 'class="docsRow"'
_ID_RE = re.compile(r"detailView\.do\?id=(\d+)")
_CELL_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_NO_HITS_RE = re.compile(r"Aucun document|Keine Dokumente|Nessun documento|No documents", re.I)


@dataclass
class ListStatus:
    first: int
    last: int
    total: int          # exact unless capped
    capped: bool


def parse_status(text: str) -> ListStatus | None:
    """The result count line, or None when the page has no result list
    (a query with no hits shows no pagination)."""
    m = _STATUS_RE.search(text)
    if not m:
        return None
    raw = html.unescape(m.group(1))
    nums = [int(x) for x in _INT_RE.findall(raw)]
    if len(nums) < 3:
        return None
    return ListStatus(first=nums[0], last=nums[1], total=nums[2],
                      capped=bool(_CAPPED_RE.search(raw)))


def _cell(s: str) -> str:
    return html.unescape(_WS_RE.sub(" ", _TAG_RE.sub(" ", s))).strip()


def _int_or_none(s: str) -> int | None:
    s = s.strip()
    return int(s) if s.isdigit() else None


# Column headers ("Trier par X" / "Sortieren nach X" links) -> row keys.
# The portal's column set follows the session's preferences and its UI
# language, so rows are read by header, never by position.
_HEADER_RE = re.compile(r'class="docsColumnLink"[^>]*title="[^"]*?(?:Trier par|Sortieren nach|Ordina per|Sort by) ([^"]*)"')
_HEADER_KEYS = (
    ("titel", "title"), ("titre", "title"), ("titolo", "title"), ("title", "title"),
    ("druckschrifttyp", "series"), ("type", "series"), ("tipo", "series"),
    ("jahr", "year"), ("année", "year"), ("anno", "year"), ("year", "year"),
    ("band", "volume"), ("volume", "volume"),
    ("seite von", "page_from"), ("page de", "page_from"), ("pagina da", "page_from"),
    ("seite bis", "page_to"), ("page jusque", "page_to"), ("pagina a", "page_to"),
    ("textkategorie", "category"), ("catégorie", "category"), ("categoria", "category"),
    ("rat", "council"), ("conseil", "council"), ("consiglio", "council"),
    ("geschäftsnummer", "business_number"), ("numéro d'objet", "business_number"),
    ("publikationsdatum", "date"), ("date", "date"), ("data", "date"),
    ("heft", "issue"), ("cahier", "issue"),
    ("autor", "author"), ("auteur", "author"), ("autore", "author"),
    ("grösse", "size"), ("taille", "size"), ("dimensione", "size"),
)
_INT_KEYS = {"year", "page_from", "page_to"}


def _header_key(label: str) -> str | None:
    lab = html.unescape(label).strip().lower()
    for prefix, key in _HEADER_KEYS:
        if lab.startswith(prefix):
            return key
    return None


def parse_rows(text: str) -> list[dict]:
    """Rows of a result list page, keyed by column header: id, title,
    year, volume, page_from, page_to, and council / category / date where
    the session's column set shows them."""
    headers = [_header_key(h) for h in _HEADER_RE.findall(text)]
    if not headers:
        # Default column set of a fresh session.
        headers = ["title", "year", "volume", "page_from", "page_to", "author", "size"]
    rows = []
    for chunk in text.split(_ROW_SPLIT)[1:]:
        m = _ID_RE.search(chunk)
        if not m:
            continue
        cells = [_cell(c) for c in _CELL_RE.findall(chunk)]
        row: dict = {"id": int(m.group(1))}
        for key, val in zip(headers, cells):
            if key is None or key in row:
                continue
            row[key] = _int_or_none(val) if key in _INT_KEYS else (val or None)
        rows.append(row)
    return rows


# ── discovery: the crawl ───────────────────────────────────────────────

def _fmt(d: dt.date) -> str:
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


@dataclass
class Discoverer:
    fetcher: PoliteFetcher
    base: str = BASE
    max_session_resets: int = 20
    council_values: tuple[str, ...] = ('"Conseil national"', '"Conseil des Etats"',
                                       '"Assemblée fédérale"')
    council_field: str = "a_anlass_ort_fr"
    # Portal series ("Druckschrifttyp"): AB = Amtliches Bulletin. The other
    # parliamentary series of the portal list the same way: UEV (Übersicht
    # der Verhandlungen 1891-1995), SWB (Protokolle der Bundesversammlung
    # 1921-1970), RV (Repertorium der Verhandlungen 1848-1891).
    series: str = "AB"
    requests: int = 0
    session_resets: int = 0
    capped_leaves: list[dict] = field(default_factory=list)

    def _get(self, path: str, params: list[tuple[str, str]] | None = None):
        url = f"{self.base}/{path}" + (("?" + urlencode(params)) if params else "")
        self.requests += 1
        return self.fetcher.fetch(url, expect="html") if _accepts_expect(self.fetcher) \
            else self.fetcher.fetch(url)

    def init_session(self) -> None:
        """The portal answers a search only inside a session that has
        opened the advanced-search form (a fresh session gets HTTP 500)."""
        r = self._get("advSearch.do")
        if not r.ok:
            raise FetchStopped(f"advSearch.do failed: {r.error}")
        page = r.content.decode("utf-8", "replace")
        m = re.search(r'name="fields\[3\]\.name" value="([a-z_]+)"', page)
        if m:
            self.council_field = m.group(1)
            sel = re.search(r'id="anlassOrtList"[^>]*>(.*?)</select>', page, re.S)
            if sel:
                vals = tuple(html.unescape(v) for v in re.findall(r"<option value='([^']+)'", sel.group(1)))
                if vals:
                    self.council_values = vals

    def _params(self, d0: dt.date, d1: dt.date, council: str | None, cat: str | None,
                council_field: str) -> list[tuple[str, str]]:
        cat = cat or f"{self.series}_*"
        p = [("context", "advanced"), ("searchMode", "advanced"), ("queryType", "pattern"),
             ("daterange_from", _fmt(d0)), ("daterange_to", _fmt(d1)),
             ("selectedDruckschrifttypen", self.series),
             ("fields[2].name", "t_textkategorie_abk"), ("fields[2].value", cat)]
        if council:
            p += [("fields[3].name", council_field), ("fields[3].value", council)]
        return p

    def _query(self, params) -> tuple[ListStatus | None, list[dict], str]:
        for attempt in range(2):
            r = self._get("execQuery.do", params)
            if r.ok:
                text = r.content.decode("utf-8", "replace")
                return parse_status(text), parse_rows(text), text
            # A lost session answers 500: open the form again, retry once.
            if self.session_resets >= self.max_session_resets:
                raise FetchStopped(f"{self.session_resets} session resets; last: {r.error}")
            self.session_resets += 1
            self.init_session()
        raise FetchStopped(f"execQuery.do failed twice: {r.error}")

    def _rest(self, params, start: int, count: int) -> list[dict]:
        p = list(params) + [("sortBy", "relevance"), ("sortOrder", "asc"),
                            ("fetchStart", str(start)), ("fetchCount", str(count))]
        r = self._get("export.do", p)
        if not r.ok:
            raise FetchStopped(f"export.do failed: {r.error}")
        return parse_rows(r.content.decode("utf-8", "replace"))

    def leaf(self, d0, d1, council=None, cat=None) -> list[dict] | None:
        """All rows of one query, or None when the query is capped."""
        params = self._params(d0, d1, council, cat, self.council_field)
        status, rows, text = self._query(params)
        if status is None:
            if rows:
                raise FetchStopped(f"result list without a count line ({_fmt(d0)}-{_fmt(d1)})")
            return []
        if status.capped:
            return None
        while len(rows) < status.total:
            more = self._rest(params, len(rows), status.total - len(rows))
            if not more:
                raise FetchStopped(f"paging stalled at {len(rows)}/{status.total} "
                                   f"({_fmt(d0)}-{_fmt(d1)}, {council}, {cat})")
            rows += more
        if len({r["id"] for r in rows}) != status.total:
            raise FetchStopped(f"{len({r['id'] for r in rows})} distinct ids for a count of "
                               f"{status.total} ({_fmt(d0)}-{_fmt(d1)})")
        # The query window the row was listed in: the exact sitting date
        # when the window is one day (the catalogue sheet has it anyway).
        for r in rows:
            r["q_from"], r["q_to"] = d0.isoformat(), d1.isoformat()
        return rows

    def discover_range(self, d0: dt.date, d1: dt.date) -> list[dict]:
        rows = self.leaf(d0, d1)
        if rows is not None:
            return rows
        if d0 < d1:
            mid = d0 + (d1 - d0) // 2
            return self.discover_range(d0, mid) + self.discover_range(mid + dt.timedelta(days=1), d1)
        # One day with 100 or more units: split by council, then category.
        out: list[dict] = []
        for council in self.council_values:
            got = self.leaf(d0, d1, council=council)
            if got is not None:
                out += got
                continue
            for cat in (AB_CATEGORIES if self.series == "AB" else (f"{self.series}_*",)):
                got = self.leaf(d0, d1, council=council, cat=cat)
                if got is None:
                    self.capped_leaves.append({"date": _fmt(d0), "council": council, "cat": cat})
                    log.error("still 100+ hits on %s %s %s: listing incomplete", d0, council, cat)
                    got = self.leaf_capped_rows(d0, d1, council, cat)
                out += got
        return out

    def leaf_capped_rows(self, d0, d1, council, cat) -> list[dict]:
        params = self._params(d0, d1, council, cat, self.council_field)
        _, rows, _ = self._query(params)
        rows += self._rest(params, len(rows), 100 - len(rows))
        return rows

    def discover_year(self, year: int) -> list[dict]:
        # Split at Curia Vista's first sitting so the units it also holds
        # are listed in windows of their own (counted once, never twice).
        cut = dt.date.fromisoformat(CURIA_VISTA_START)
        if cut.year == year:
            rows = (self.discover_range(dt.date(year, 1, 1), cut - dt.timedelta(days=1))
                    + self.discover_range(cut, dt.date(year, 12, 31)))
        else:
            rows = self.discover_range(dt.date(year, 1, 1), dt.date(year, 12, 31))
        seen: dict[int, dict] = {}
        for r in rows:
            seen.setdefault(r["id"], r)
        return sorted(seen.values(), key=lambda r: r["id"])


# ── discovery by reference number ──────────────────────────────────────
#
# From 1977 on the portal's date filter only finds joint-sitting units: the
# Nationalrat and Ständerat units carry no publication date the search
# indexes (the 2026-12-02 date crawl listed 7-36 units a year for 1977-1999
# against 451-1,045 for 1971-1976, and 28,411 numbers of the Bulletin's
# reference range 20000001-20046916 were missing in 73 clean gaps). The
# reference number (t_texteinheit_id) takes a trailing wildcard and needs
# no date: a six-digit prefix covers 100 numbers, so its list is never
# capped, and every prefix of the range lists the series completely.

def discover_id_prefix(d: "Discoverer", prefix: str) -> list[dict]:
    params = [("context", "advanced"), ("searchMode", "advanced"), ("queryType", "pattern"),
              ("daterange_from", ""), ("daterange_to", ""),
              ("selectedDruckschrifttypen", d.series),
              ("fields[2].name", "t_textkategorie_abk"), ("fields[2].value", f"{d.series}_*"),
              ("fields[6].name", "t_texteinheit_id"), ("fields[6].value", f"{prefix}*")]
    status, rows, _ = d._query(params)
    if status is None:
        if rows:
            raise FetchStopped(f"result list without a count line (prefix {prefix})")
        return []
    if status.capped:
        raise FetchStopped(f"prefix {prefix}* is capped at 100: use a longer prefix")
    while len(rows) < status.total:
        more = d._rest(params, len(rows), status.total - len(rows))
        if not more:
            raise FetchStopped(f"paging stalled at {len(rows)}/{status.total} (prefix {prefix})")
        rows += more
    for r in rows:
        r["q_prefix"] = prefix
    return rows


def run_discover_ids(root: Path, first: int, last: int, fetcher: PoliteFetcher,
                     redo: bool = False, series: str = "AB") -> dict:
    """List every unit whose reference number starts with a six-digit
    prefix in [first, last]; one file per thousand numbers
    (``index/ids_<4 digits>.jsonl``), resumable."""
    d = Discoverer(fetcher=fetcher, series=series)
    d.init_session()
    out_dir = index_dir(root, series)
    done = {}
    for block in range(first // 10, last // 10 + 1):
        out = out_dir / f"ids_{block:05d}.jsonl"
        if out.exists() and not redo:
            continue
        rows: list[dict] = []
        for prefix in range(max(first, block * 10), min(last, block * 10 + 9) + 1):
            rows += discover_id_prefix(d, f"{prefix:06d}")
        for r in rows:
            r["listed_year"] = r.get("year")
        write_jsonl_atomic(out, sorted(rows, key=lambda r: r["id"]))
        done[block] = len(rows)
        log.info("ids %05dxxx: %d units (%d requests so far)", block, len(rows), d.requests)
    return {"blocks": done, "requests": d.requests, "session_resets": d.session_resets}


def _accepts_expect(fetcher) -> bool:
    import inspect
    try:
        return "expect" in inspect.signature(fetcher.fetch).parameters
    except (TypeError, ValueError):
        return False


def write_jsonl_atomic(path: Path, rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def read_index(root: Path, series: str = "AB") -> Iterator[dict]:
    """Every listed unit once. The date-window files (``<year>.jsonl``)
    sort before the reference-number files (``ids_*.jsonl``), so a unit
    found both ways keeps the row that knows its query window."""
    seen: set[int] = set()
    for p in sorted(index_dir(root, series).glob("*.jsonl")):
        with open(p, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    if r["id"] in seen:
                        continue
                    seen.add(r["id"])
                    yield r


def index_dir(root: Path, series: str = "AB") -> Path:
    return root / ("index" if series == "AB" else f"index_{series}")


def run_discover(root: Path, years: Iterable[int], fetcher: PoliteFetcher,
                 redo: bool = False, series: str = "AB") -> dict:
    d = Discoverer(fetcher=fetcher, series=series)
    d.init_session()
    done = {}
    for y in years:
        out = index_dir(root, series) / f"{y}.jsonl"
        if out.exists() and not redo:
            continue
        t0 = time.time()
        rows = d.discover_year(y)
        for r in rows:
            r["listed_year"] = y
        write_jsonl_atomic(out, rows)
        done[y] = len(rows)
        log.info("%d: %d text units (%d requests so far, %.0f s)", y, len(rows), d.requests,
                 time.time() - t0)
    return {"years": done, "requests": d.requests, "capped_leaves": d.capped_leaves,
            "session_resets": d.session_resets}


# ── the Bundesarchiv's open-data copy (preferred source) ───────────────
#
# opendata.swiss dataset "ads" (Schweizerisches Bundesarchiv, terms_open:
# free use, commercial included, attribution recommended) is the whole
# portal as one ZIP: per reference number a folder with <id>.pdf, <id>.csv
# and <id>.txt, plus metadata_ads.csv. The Bulletin (46,917 units,
# 20000001-20046916, every one dated) lies contiguously in the archive
# (bytes 29.85-58.23 GB of 97.3 GB), so reading its members in offset
# order through 64 MB range blocks fetches each byte once.

ADS_SERIES = {
    "Amtliches Bulletin der Bundesversammlung": "AB",
    "Protokolle der Bundesversammlung": "SWB",
    "Übersicht über die Verhandlungen": "UEV",
    "Repertorium der Verhandlungen": "RV",
}
ADS_PREFIX = "ADS_Scraping_Results/"


def ads_rows(metadata_csv: str, series: str = "AB") -> list[dict]:
    """Index rows from ``metadata_ads.csv`` for one series."""
    import csv
    out = []
    for r in csv.DictReader(io.StringIO(metadata_csv)):
        if ADS_SERIES.get((r.get("Druckschrifttyp") or "").strip()) != series:
            continue
        ref = (r.get("Referenznummer") or "").strip()
        if not ref.isdigit():
            continue
        m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", (r.get("Datum") or "").strip())
        date = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None
        year = _int_or_none(r.get("Jahr") or "")
        out.append({
            "id": int(ref), "title": (r.get("Titel") or "").strip() or None,
            "series": series, "year": year, "volume": (r.get("Band") or "").strip() or None,
            "issue": (r.get("Heft/Dokument") or "").strip() or None,
            "business_number": (r.get("Geschäftsnummer") or "").strip() or None,
            "date": date, "q_from": date, "q_to": date,
            "page_from": _int_or_none(r.get("Seite von") or ""),
            "page_to": _int_or_none(r.get("Seite bis") or ""),
            "size": (r.get("Ganzes Dokument") or "").strip("() ") or None,
            "listed_year": year, "source": "ads",
        })
    return sorted(out, key=lambda x: x["id"])


def run_index_ads(root: Path, *, url: str | None = None, series: str = "AB", zf=None) -> dict:
    """Write ``index/ads.jsonl`` (or ``index_<series>/ads.jsonl``) from the
    archive's own metadata.

    ``metadata_ads.csv`` has a defect (2025-03 release): some rows carry a
    repeated, wrong Referenznummer (20000988 fifty times), so units such
    as 20000989-20000998 have no row of their own. Every unit's folder
    holds its own ``<id>.csv`` with the same columns: ids whose row is
    duplicated, and ids of the series' range that have a PDF but no row,
    are read from there."""
    from search_stack import ads_zip
    if zf is None:
        zf, _ = ads_zip.open_remote_zip(url or ads_zip.ADS_URL)
    text = zf.read(ADS_PREFIX + "metadata_ads.csv").decode("utf-8-sig")
    rows = ads_rows(text, series)
    counts: dict[int, int] = {}
    for r in rows:
        counts[r["id"]] = counts.get(r["id"], 0) + 1
    dup = {i for i, n in counts.items() if n > 1}
    good = {r["id"]: r for r in rows if r["id"] not in dup}
    other_series = {r["id"] for s in set(ADS_SERIES.values()) - {series}
                    for r in ads_rows(text, s)}
    lo, hi = (min(counts), max(counts)) if counts else (0, -1)
    pdf_ids = set()
    for info in zf.infolist():
        m = re.match(re.escape(ADS_PREFIX) + r"(\d+)/(\d+)\.pdf$", info.filename)
        if m and m.group(1) == m.group(2) and lo <= int(m.group(1)) <= hi:
            pdf_ids.add(int(m.group(1)))
    repair = sorted((dup | (pdf_ids - set(good))) - other_series)
    repaired = []
    for i in repair:
        try:
            own = zf.read(f"{ADS_PREFIX}{i}/{i}.csv").decode("utf-8-sig")
        except KeyError:
            continue
        got = [r for r in ads_rows(own, series) if r["id"] == i]
        if got:
            got[0]["metadata_from"] = "unit_csv"
            good[i] = got[0]
            repaired.append(i)
    out = sorted(good.values(), key=lambda x: x["id"])
    write_jsonl_atomic(index_dir(root, series) / "ads.jsonl", out)
    return {"series": series, "units": len(out),
            "first_year": min((r["year"] for r in out if r["year"]), default=None),
            "last_year": max((r["year"] for r in out if r["year"]), default=None),
            "metadata_rows_duplicated": len(dup), "repaired_from_unit_csv": len(repaired)}


def run_fetch_ads(root: Path, *, url: str | None = None, max_per_run: int = 100000,
                  years: set[int] | None = None, ids: set[int] | None = None,
                  zf=None, block: int = 64 << 20, series: str = "AB") -> dict:
    """Extract the PDFs of the indexed units from the open-data ZIP into
    ``pdf/<year>/<id>.pdf`` (CRC-checked by zipfile, ``.tmp`` ->
    ``os.replace``), in archive order; state in ``fetch_state.db``."""
    from search_stack import ads_zip
    rf = None
    if zf is None:
        zf, rf = ads_zip.open_remote_zip(url or ads_zip.ADS_URL, block=block, max_cached_blocks=3)
    state = sqlite3.connect(root / "fetch_state.db")
    state.executescript(FETCH_SCHEMA)
    done = {r[0] for r in state.execute("SELECT id FROM fetch_state WHERE status = 'done'")}
    want = {}
    for row in read_index(root, series):
        if years and row.get("listed_year") not in years:
            continue
        if ids is not None and row["id"] not in ids:
            continue
        if row["id"] not in done:
            want[row["id"]] = row
    infos = []
    for info in zf.infolist():
        m = re.match(re.escape(ADS_PREFIX) + r"(\d+)/(\d+)\.pdf$", info.filename)
        if m and m.group(1) == m.group(2) and int(m.group(1)) in want:
            infos.append((int(m.group(1)), info))
    infos.sort(key=lambda x: x[1].header_offset)
    stats = {"done": 0, "error": 0, "not_in_archive": len(want) - len(infos),
             "skipped": sum(1 for r in read_index(root, series) if r["id"] in done)}
    for n, (doc_id, info) in enumerate(infos):
        if n >= max_per_run:
            break
        row = want[doc_id]
        try:
            data = zf.read(info)
        except (zipfile_error(), OSError) as e:
            _record(state, row, "error", None, f"{type(e).__name__}: {e}")
            stats["error"] += 1
            continue
        path = pdf_path(root, row.get("listed_year"), doc_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".pdf.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        _record(state, row, "done", data, None)
        stats["done"] += 1
        if stats["done"] % 2000 == 0:
            log.info("%d PDFs extracted (%s)", stats["done"],
                     f"{rf.bytes / 1e9:.1f} GB, {rf.requests} requests" if rf else "local")
    state.close()
    if rf:
        stats.update({"requests": rf.requests, "gb_transferred": round(rf.bytes / 1e9, 2)})
    return stats


def zipfile_error():
    import zipfile
    return zipfile.BadZipFile


# ── fetch ───────────────────────────────────────────────────────────────

FETCH_SCHEMA = """
CREATE TABLE IF NOT EXISTS fetch_state (
    id INTEGER PRIMARY KEY,
    year INTEGER,
    status TEXT NOT NULL,          -- done / not_found / error
    attempts INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER,
    sha256 TEXT,
    fetched_at TEXT,
    error TEXT
);
"""


def pdf_path(root: Path, year: int | None, doc_id: int) -> Path:
    return root / "pdf" / str(year or "unknown") / f"{doc_id}.pdf"


def run_fetch(root: Path, fetcher: PoliteFetcher, *, max_per_run: int = 1000,
              max_attempts: int = 3, years: set[int] | None = None,
              ids: set[int] | None = None) -> dict:
    state = sqlite3.connect(root / "fetch_state.db")
    state.executescript(FETCH_SCHEMA)
    known = {r[0]: (r[1], r[2]) for r in state.execute("SELECT id, status, attempts FROM fetch_state")}
    stats = {"done": 0, "not_found": 0, "error": 0, "skipped": 0, "stopped": None}
    n = 0
    for row in read_index(root):
        if years and row.get("listed_year") not in years:
            continue
        if ids is not None and row["id"] not in ids:
            continue
        st = known.get(row["id"])
        if st and (st[0] == "done" or st[1] >= max_attempts):
            stats["skipped"] += 1
            continue
        if n >= max_per_run:
            break
        n += 1
        path = pdf_path(root, row.get("listed_year"), row["id"])
        url = f"{BASE}/viewOrigDoc/{row['id']}.pdf?ID={row['id']}"
        try:
            res = fetcher.fetch(url)
        except FetchStopped as e:
            stats["stopped"] = str(e)
            _record(state, row, "error", None, str(e))
            break
        if res.ok:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".pdf.tmp")
            tmp.write_bytes(res.content)
            os.replace(tmp, path)
            _record(state, row, "done", res.content, None)
            stats["done"] += 1
        else:
            status = "not_found" if res.status in (404, 410) else "error"
            _record(state, row, status, None, res.error)
            stats[status] += 1
            if fetcher.stopped:
                stats["stopped"] = fetcher.stop_reason
                break
    state.close()
    return stats


def _record(state, row, status, content, error) -> None:
    state.execute(
        "INSERT INTO fetch_state (id, year, status, attempts, bytes, sha256, fetched_at, error) "
        "VALUES (?, ?, ?, 1, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET status=excluded.status, attempts=fetch_state.attempts+1, "
        "bytes=excluded.bytes, sha256=excluded.sha256, fetched_at=excluded.fetched_at, error=excluded.error",
        (row["id"], row.get("listed_year"), status,
         len(content) if content else None,
         hashlib.sha256(content).hexdigest() if content else None,
         dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), error))
    state.commit()


# ── parse: catalogue sheet ──────────────────────────────────────────────

_SHEET_RE = re.compile(r"^\s*Schweizerisches\s+Bundesarchiv,\s+Digitale\s+Amtsdruckschriften", re.M)
_COUNCIL_MAP = {
    "nationalrat": "N", "ständerat": "S", "standerat": "S",
    "vereinigte bundesversammlung": "V", "bundesversammlung": "V",
}
# Labels on the sheet, German first; the value follows the German label
# line (the French and Italian labels come after it).
_SHEET_FIELDS = {
    "Jahr": "year", "Band": "volume", "Session": "session", "Rat": "council_de",
    "Sitzung": "sitting", "Geschäftsnummer": "business_number", "Datum": "date",
    "Seite": "pages", "Ref. No": "ref_no",
}
_SHEET_SKIP = {"Année", "Anno", "Volume", "Session", "Sessione", "Conseil", "Consiglio",
               "Séance", "Seduta", "Numéro d'objet", "Numero dell'oggetto", "Date", "Data",
               "Page", "Pagina"}


def is_catalogue_sheet(text: str) -> bool:
    return bool(_SHEET_RE.search(text or ""))


def parse_catalogue_sheet(text: str) -> dict:
    """Metadata from the archive's catalogue sheet (the PDF's last page).

    Layout (one value per line): three archive lines, the German and the
    French title, "In / Amtliches Bulletin der Bundesversammlung / Dans /
    … / In / …", then label/value pairs: Jahr 1926 Année Anno, Band I
    Volume Volume, Session Februarsession Session Session de février
    Sessione Sessione di febbraio, Rat Nationalrat Conseil Conseil national
    Consiglio Consiglio nazionale, Sitzung 01 Séance Seduta,
    Geschäftsnummer 2014 …, Datum 08.02.1926 …, Seite 1-9 …, Ref. No
    20 030 004."""
    lines = [l.strip() for l in (text or "").splitlines()]
    out: dict = {}
    # Titles: between the third archive line and the first "In".
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith("Archivio federale svizzero")) + 1
        end = next(i for i in range(start, len(lines)) if lines[i] == "In")
        out["titles"] = [l for l in lines[start:end] if l]
    except StopIteration:
        out["titles"] = []
    # Values follow their German label. "Session" is both the German and
    # the French label: the first occurrence is the German one.
    i = 0
    seen = set()
    while i < len(lines):
        lab = lines[i]
        key = _SHEET_FIELDS.get(lab)
        if key and key not in seen and i + 1 < len(lines):
            val = lines[i + 1]
            if val in _SHEET_SKIP or val in _SHEET_FIELDS:
                val = ""
            out[key] = val
            seen.add(key)
            i += 2
            continue
        i += 1
    if "year" in out:
        out["year"] = _int_or_none(out["year"])
    if out.get("council_de"):
        out["council"] = _COUNCIL_MAP.get(out["council_de"].lower())
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", out.get("pages") or "")
    if m:
        out["page_from"], out["page_to"] = int(m.group(1)), int(m.group(2))
    else:
        m = re.match(r"^\s*(\d+)\s*$", out.get("pages") or "")
        if m:
            out["page_from"] = out["page_to"] = int(m.group(1))
    if out.get("ref_no"):
        digits = re.sub(r"\D", "", out["ref_no"])
        out["ref_no"] = int(digits) if digits else None
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", out.get("date") or "")
    out["date_iso"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None
    return out


# ── parse: running heads and page certainty ─────────────────────────────

_HEAD_LINES = 4
# A line that is only a page number, optionally framed by dashes or dots
# ("— 7 —", "- 7 -", "7", "— 7", "7 .").
_HEAD_NUM_RE = re.compile(r"^[\s\-–—.·:]*(\d{1,4})[\s\-–—.·:]*$")
# A running head on one line: "8. Februar 1926 — 7 — Voranschlag …",
# "Nationalrat 123 15 mars 1985", "— 2 — 8 février 1926".
_INLINE_NUM_RE = re.compile(r"[—–-]\s*(\d{1,4})\s*[—–-]")


def head_numbers(text: str) -> list[int]:
    """Candidate printed page numbers in a page's running head (its first
    few non-empty lines). Years and day numbers are not candidates."""
    out = []
    lines = [l for l in (text or "").splitlines() if l.strip()][:_HEAD_LINES]
    for l in lines:
        m = _HEAD_NUM_RE.match(l)
        if m:
            out.append(int(m.group(1)))
            continue
        out += [int(x) for x in _INLINE_NUM_RE.findall(l)]
    return out


@dataclass
class PageVerdict:
    printed_page: int | None
    page_certain: bool
    head_read: int | None        # the number read off the running head, if any
    reason: str


def assign_pages(page_texts: list[str], page_from: int | None, page_to: int | None) -> list[PageVerdict]:
    """Printed page per scanned page (catalogue sheet excluded)."""
    n = len(page_texts)
    if not page_from or page_from <= 0:
        return [PageVerdict(None, False, None, "no page range on the catalogue sheet")] * n
    expected = [page_from + i for i in range(n)]
    heads = [head_numbers(t) for t in page_texts]
    # A head number "agrees" if it equals the expected page; it
    # "contradicts" if it is near the expected page (+-30) but different —
    # far-off numbers are sitting numbers, article numbers, OCR noise.
    agree = [e in h for e, h in zip(expected, heads)]
    contra = [(not a) and any(0 < abs(x - e) <= 30 for x in h) for a, e, h in zip(agree, expected, heads)]
    count_ok = page_to is not None and (page_to - page_from + 1) == n
    out = []
    for i in range(n):
        read = expected[i] if agree[i] else (heads[i][0] if heads[i] else None)
        if count_ok and not any(contra):
            out.append(PageVerdict(expected[i], True, read,
                                   "head agrees" if agree[i] else "page count matches range"))
        elif agree[i]:
            out.append(PageVerdict(expected[i], True, read, "head agrees"))
        else:
            why = "head contradicts" if contra[i] else (
                "page count differs from range" if not count_ok else "another page's head contradicts")
            out.append(PageVerdict(None, False, read, why))
    return out


# ── parse: the PDF ──────────────────────────────────────────────────────

MIN_TEXT_CHARS = 40   # a scanned page with less text than this has no usable layer


def _tesseract(page, lang: str = "deu+fra") -> str:
    """OCR one page with Tesseract (only where the archive's layer is
    empty). Raises ImportError when pytesseract/PIL are missing."""
    import io as _io

    import pytesseract
    from PIL import Image
    pix = page.get_pixmap(dpi=300)
    img = Image.open(_io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(img, lang=lang)


def parse_pdf(path: Path, *, ocr: Callable | None = _tesseract) -> dict:
    """Catalogue metadata + per-page text and printed page numbers."""
    import fitz  # PyMuPDF

    doc = fitz.open(path)
    texts = [p.get_text() for p in doc]
    sheet_idx = next((i for i in range(len(texts) - 1, -1, -1) if is_catalogue_sheet(texts[i])), None)
    # The sheet is appended after the scan and sometimes runs onto a second
    # page ("Dieses Dokument wurde digitalisiert …"): everything from the
    # sheet on is the archive's, not the Bulletin's.
    meta = parse_catalogue_sheet("\n".join(texts[sheet_idx:])) if sheet_idx is not None else {}
    body_idx = list(range(sheet_idx if sheet_idx is not None else len(texts)))
    pages = []
    body_texts = []
    for i in body_idx:
        t = texts[i]
        src = "bar_text_layer"
        if len(t.strip()) < MIN_TEXT_CHARS and ocr is not None:
            try:
                t2 = ocr(doc[i])
            except Exception as e:  # pragma: no cover - environment dependent
                log.warning("%s p%d: no text layer and no OCR (%s)", path.name, i + 1, e)
                t2 = ""
            if len(t2.strip()) >= MIN_TEXT_CHARS:
                t, src = t2, "tesseract"
            else:
                src = "none"
        body_texts.append(t)
        pages.append({"pdf_page": i + 1, "ocr_source": src})
    verdicts = assign_pages(body_texts, meta.get("page_from"), meta.get("page_to"))
    for p, t, v in zip(pages, body_texts, verdicts):
        p["text"] = clean_page_text(t)
        p["printed_page"] = v.printed_page
        p["page_certain"] = v.page_certain
        p["head_read"] = v.head_read
        p["page_reason"] = v.reason
    doc.close()
    return {"meta": meta, "has_catalogue_sheet": sheet_idx is not None, "pages": pages}


_ST_RE = re.compile(r"#ST#\s*")


def clean_page_text(t: str) -> str:
    """Verbatim OCR text of one page. Only the archive's ``#ST#`` scan
    markers are removed and line ends normalised; OCR errors stay."""
    t = _ST_RE.sub("", t or "")
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(l.rstrip() for l in t.split("\n")).strip()


# ── masthead: which series name a volume carries ────────────────────────

# The series' name, and with it the cite form: "Stenographisches Bulletin"
# (Sten.Bull. NR 1925 S. 123) through 1962, "Amtliches Bulletin" (AB 1985 N
# 123) from 1963. Measured on the full load (2026-12-02): every unit whose
# first page shows the German "Stenographisches Bulletin" masthead is from
# 1962 or earlier, and from 1963 every volume reads "Amtliches Bulletin".
# Mastheads alone cannot decide a volume: the early covers also print the
# French title "Bulletin officiel de l'Assemblée fédérale suisse".
STEN_UNTIL_YEAR = 1962


def series_for_year(year: int | None) -> str | None:
    if not year:
        return None
    return "sten" if year <= STEN_UNTIL_YEAR else "amtl"


_MASTHEAD_STEN_RE = re.compile(r"Stenographisches\s+Bulletin|Bulletin\s+st[ée]nographique", re.I)
_MASTHEAD_AMTL_RE = re.compile(r"Amtliches\s+Bulletin|Bulletin\s+officiel", re.I)


def masthead_series(first_page_text: str) -> str | None:
    """'sten' or 'amtl' when the first page of a session issue names the
    series in its masthead, else None."""
    head = "\n".join((first_page_text or "").splitlines()[:12])
    if _MASTHEAD_STEN_RE.search(head):
        return "sten"
    if _MASTHEAD_AMTL_RE.search(head):
        return "amtl"
    return None


def _parse_one(args: tuple) -> dict:
    path, ocr = args
    return parse_pdf(Path(path), ocr=ocr)


def run_parse(root: Path, out_path: Path, *, ocr: Callable | None = _tesseract,
              ids: set[int] | None = None, workers: int = 1, series: str = "AB") -> dict:
    """Parse every fetched PDF into ``out_path`` (JSONL.gz, one text unit
    per line, in reference-number order), written ``.tmp`` ->
    ``os.replace``. ``workers`` > 1 parses in a process pool."""
    index = {r["id"]: r for r in read_index(root, series)}
    state = sqlite3.connect(root / "fetch_state.db")
    done = [r[0] for r in state.execute("SELECT id FROM fetch_state WHERE status='done' ORDER BY id")
            if r[0] in index]
    state.close()
    jobs = []
    for doc_id in done:
        if ids is not None and doc_id not in ids:
            continue
        row = index.get(doc_id, {"id": doc_id})
        path = pdf_path(root, row.get("listed_year"), doc_id)
        if path.exists():
            jobs.append((doc_id, row, path))
    stats = {"units": 0, "pages": 0, "pages_certain": 0, "pages_tesseract": 0,
             "pages_no_text": 0, "no_sheet": 0, "ref_mismatch": 0}
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    args = [(str(p), ocr) for _, _, p in jobs]
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(max_workers=workers)
        results = pool.map(_parse_one, args, chunksize=16)
    else:
        pool = None
        results = map(_parse_one, args)
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            for (doc_id, row, _), parsed in zip(jobs, results):
                rec = {"id": doc_id, "list": row, **parsed}
                # The open-data copy once filed a neighbour's PDF under 71
                # reference numbers; the sheet's own Ref. No tells.
                ref = (parsed.get("meta") or {}).get("ref_no")
                if ref and ref != doc_id:
                    rec["ref_mismatch"] = ref
                    stats["ref_mismatch"] += 1
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                stats["units"] += 1
                stats["no_sheet"] += 0 if parsed["has_catalogue_sheet"] else 1
                for p in parsed["pages"]:
                    stats["pages"] += 1
                    stats["pages_certain"] += bool(p["page_certain"])
                    stats["pages_tesseract"] += p["ocr_source"] == "tesseract"
                    stats["pages_no_text"] += p["ocr_source"] == "none"
                if stats["units"] % 5000 == 0:
                    log.info("parsed %d units", stats["units"])
    finally:
        if pool:
            pool.shutdown()
    os.replace(tmp, out_path)
    return stats


def iter_parsed(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def is_front_matter(title: str | None) -> bool:
    return (title or "").strip().rstrip(".").lower() in FRONT_MATTER_TITLES


# ── CLI ─────────────────────────────────────────────────────────────────

def _years(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, type=Path,
                    help="data directory (index/, pdf/, fetch_state.db), on the data volume")
    ap.add_argument("--min-interval", type=float, default=2.5)
    ap.add_argument("--lock-file", type=Path, default=None,
                    help="host-wide BAR lock shared with the Bundesblatt backfill "
                         "(default: logs/bar_fetch.lock); a held lock exits 3")
    ap.add_argument("--user-agent", default=None,
                    help="override the fetcher's User-Agent (default: bar_fetcher.USER_AGENT)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    d.add_argument("--years", default=f"{FIRST_YEAR}-{LAST_YEAR}")
    d.add_argument("--redo", action="store_true")
    d.add_argument("--series", default="AB", choices=("AB", "UEV", "SWB", "RV"),
                   help="portal series to list (AB = Amtliches Bulletin; the others are "
                        "listed for the counts, not fetched)")
    di = sub.add_parser("discover-ids", help="list units by reference-number prefix (all years)")
    di.add_argument("--first", type=int, default=200000, help="first six-digit prefix")
    di.add_argument("--last", type=int, default=200519, help="last six-digit prefix")
    di.add_argument("--redo", action="store_true")
    di.add_argument("--series", default="AB", choices=("AB", "UEV", "SWB", "RV"))
    ia = sub.add_parser("index-ads", help="index from the Bundesarchiv open-data ZIP's metadata")
    ia.add_argument("--series", default="AB", choices=sorted(set(ADS_SERIES.values())))
    ia.add_argument("--url", default=None)
    fa = sub.add_parser("fetch-ads", help="PDFs from the Bundesarchiv open-data ZIP (range reads)")
    fa.add_argument("--url", default=None)
    fa.add_argument("--max-per-run", type=int, default=100000)
    fa.add_argument("--years", default=None)
    fa.add_argument("--ids-file", type=Path, default=None)
    fa.add_argument("--series", default="AB", choices=sorted(set(ADS_SERIES.values())))
    f = sub.add_parser("fetch")
    f.add_argument("--max-per-run", type=int, default=1000)
    f.add_argument("--years", default=None)
    f.add_argument("--ids-file", type=Path, default=None)
    p = sub.add_parser("parse")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--no-ocr", action="store_true")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--ids-file", type=Path, default=None)
    p.add_argument("--series", default="AB", choices=sorted(set(ADS_SERIES.values())))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args.root.mkdir(parents=True, exist_ok=True)
    kw = {"min_interval": args.min_interval}
    if args.user_agent:
        kw["user_agent"] = args.user_agent
    ids = None
    if getattr(args, "ids_file", None):
        ids = {int(x) for x in args.ids_file.read_text().split() if x.strip().isdigit()}
    if args.cmd in ("discover", "discover-ids", "fetch"):
        # One stream of requests to the Bundesarchiv per host: the same
        # lock as the historical Bundesblatt backfill.
        from search_stack.botschaft_historical import DEFAULT_LOCK_PATH, BackfillLocked, _RunLock
        try:
            with _RunLock(args.lock_file or DEFAULT_LOCK_PATH):
                return _run_network(args, kw, ids)
        except BackfillLocked as e:
            log.error("not started: %s", e)
            return 3
    if args.cmd == "index-ads":
        print(json.dumps(run_index_ads(args.root, url=args.url, series=args.series), indent=1))
        return 0
    if args.cmd == "fetch-ads":
        years = set(_years(args.years)) if args.years else None
        res = run_fetch_ads(args.root, url=args.url, max_per_run=args.max_per_run,
                            years=years, ids=ids, series=args.series)
        print(json.dumps(res, indent=1))
        return 1 if res["error"] else 0
    if args.cmd == "parse":
        res = run_parse(args.root, args.out, ocr=None if args.no_ocr else _tesseract, ids=ids,
                        workers=args.workers, series=args.series)
        print(json.dumps(res, indent=1))
        return 0
    return 1


def _run_network(args, kw: dict, ids: set[int] | None) -> int:
    if args.cmd == "discover":
        try:
            res = run_discover(args.root, _years(args.years), HtmlFetcher(**kw), redo=args.redo,
                               series=args.series)
        except FetchStopped as e:
            log.error("stopped: %s", e)
            return 2
        print(json.dumps(res, indent=1))
        return 0
    if args.cmd == "discover-ids":
        try:
            res = run_discover_ids(args.root, args.first, args.last, HtmlFetcher(**kw),
                                   redo=args.redo, series=args.series)
        except FetchStopped as e:
            log.error("stopped: %s", e)
            return 2
        print(json.dumps(res, indent=1))
        return 0
    if args.cmd == "fetch":
        years = set(_years(args.years)) if args.years else None
        res = run_fetch(args.root, PoliteFetcher(**kw), max_per_run=args.max_per_run,
                        years=years, ids=ids)
        print(json.dumps(res, indent=1))
        return 2 if res.get("stopped") else 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
