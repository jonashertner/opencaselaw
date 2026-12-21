"""
Zürich Courts Scraper (ZH Gerichte) — gerichte-zh.ch
=====================================================
Scrapes court decisions from the TYPO3-based decision database at
www.gerichte-zh.ch.

Architecture:
- GET to livesearch.php with date range params → HTML with decision entries
- Date chunking: 500-day windows from 2011-07-01 to present
  (decisions published since July 1, 2011 per Obergericht policy)
- Response HTML: paired <div class="entscheid entscheid_nummer_{id}">
  and <div class="entscheidDetails container_{id}">
- PDF URLs: relative paths under /fileadmin/user_upload/entscheide/
- Text extracted from PDFs via pdfplumber

API endpoint (reverse-engineered from TYPO3 extension):
  GET https://www.gerichte-zh.ch/typo3conf/ext/frp_entscheidsammlung_extended/
      res/php/livesearch.php
  Params: q, geschaeftsnummer, gericht, kammer,
          entscheiddatum_von, entscheiddatum_bis, erweitert=1

New site (2026-12): the courts moved decision publication to a new search app at
www.gerichte-zh.ch/entscheidsuche/ ("Version 1.0.6"; no new publications until
31.01.2027 at the latest because of the relaunch). The old livesearch above still
answers and covers the archive; discover_new reads it first, then the new site's
server-rendered lists, which is where new decisions appear:
  - /entscheidsuche/neuheiten  — every recently published ruling (OG, HG, BG)
  - /entscheidsuche/zmp        — the Zürcher Mietrechtspraxis, current volume
    (ZMP 2026 Nr. 19 is on the new site only)
  Each entry carries case number, court, chamber, dates and the document key,
  which is the PDF file name the old portal used (PS260330-O1), so an entry is
  recognised as held by file name before the docket/date rule applies.
  PDFs: /entscheidsuche/api/<list>-documents/<key>.pdf; the HTML page
  /entscheidsuche/<list>/entscheid/<key> is the source_url. The app's own
  robots.txt disallows /api/ and the entscheid pages, and the server enforces
  it: our User-Agent (SwissCaselawBot) gets 403 there, the lists answer 200.
  Decided 2026-12-21: keep identifying as our bot. So the lists are read and
  every ruling we do not hold is logged as refused, not requested
  (NEW_SITE_FETCH = False); turn it on only if the courts grant access.
  The app's full-text search is interactive (Blazor server) and is not read;
  the Bezirksgerichte are only there (the lists carry OG, HG and the ZMP).

Courts covered:
  - Obergericht des Kantons Zürich (I./II. Zivilkammer, I./II. Strafkammer)
  - Handelsgericht des Kantons Zürich
  - Kassationsgericht des Kantons Zürich
  - 11+ Bezirksgerichte (Zürich, Winterthur, Uster, Pfäffikon, Meilen,
    Horgen, Hinwil, Dietikon, Dielsdorf, Bülach, Andelfingen, Affoltern)
  - Mietgericht Zürich, Arbeitsgericht Zürich
  - Other specialized chambers

Estimated volume: 20,000–30,000+ decisions.

Reference: NeueScraper ZH_Obergericht.py (Scrapy-based, TAGSCHRITTE=500)
"""

from __future__ import annotations

import io
import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from base_scraper import BaseScraper
from models import (
    Decision,
    detect_language,
    extract_citations,
    make_decision_id,
    parse_date,
)

logger = logging.getLogger(__name__)


# ============================================================
# Constants
# ============================================================

HOST = "https://www.gerichte-zh.ch"
LIVESEARCH_URL = (
    HOST
    + "/typo3conf/ext/frp_entscheidsammlung_extended"
    "/res/php/livesearch.php"
)

# Date chunking parameters (from NeueScraper)
TAG_SCHRITTE = 500  # days per window
START_DATE = date(2011, 7, 1)  # publication policy start date
# Also scrape older decisions that may exist
EARLY_START = date(1980, 1, 1)

# Default GET params that stay constant
FIXED_PARAMS = {
    "q": "",
    "geschaeftsnummer": "",
    "gericht": "gerichtTitel",
    "kammer": "kammerTitel",
    "erweitert": "1",
    "usergroup": "0",
    "sysOrdnerPid": "0",
    "sucheErlass": "Erlass",
    "sucheArt": "Art.",
    "sucheAbs": "Abs.",
    "sucheZiff": "Ziff./lit.",
    "sucheErlass2": "Erlass",
    "sucheArt2": "Art.",
    "sucheAbs2": "Abs.",
    "sucheZiff2": "Ziff./lit.",
    "sucheErlass3": "Erlass",
    "sucheArt3": "Art.",
    "sucheAbs3": "Abs.",
    "sucheZiff3": "Ziff./lit.",
    "suchfilter": "1",
}

# The new decision search (2026-12): server-rendered lists, read after the old
# livesearch walk. (list path, label)
NEW_BASE = HOST + "/entscheidsuche/"
# The new site answers 403 to our bot for documents and decision pages; we do
# not disguise the scraper (2026-12-21), so new entries are reported, not fetched.
NEW_SITE_FETCH = False
NEW_SITE_LISTS = (
    ("neuheiten", "Neuheiten"),
    ("zmp", "Zürcher Mietrechtspraxis"),
)

# Source URL template (for the print view)
PRINT_URL_TEMPLATE = (
    HOST + "/entscheide/entscheide-drucken.html"
    "?tx_frpentscheidsammlungextended_pi3[entscheidDrucken]={doc_id}"
)


# ============================================================
# Court mapping
# ============================================================

# Maps keywords in Gericht/Behörde + Abteilung/Kammer to standardized codes
_COURT_MAP = {
    # --- Obergericht divisions ---
    "obergericht": "zh_obergericht",
    "handelsgericht": "zh_handelsgericht",
    "kassationsgericht": "zh_kassationsgericht",
    # --- Bezirksgerichte ---
    "bezirksgericht zürich": "zh_bezirksgericht_zuerich",
    "bezirksgericht winterthur": "zh_bezirksgericht_winterthur",
    "bezirksgericht uster": "zh_bezirksgericht_uster",
    "bezirksgericht pfäffikon": "zh_bezirksgericht_pfaeffikon",
    "bezirksgericht meilen": "zh_bezirksgericht_meilen",
    "bezirksgericht horgen": "zh_bezirksgericht_horgen",
    "bezirksgericht hinwil": "zh_bezirksgericht_hinwil",
    "bezirksgericht dietikon": "zh_bezirksgericht_dietikon",
    "bezirksgericht dielsdorf": "zh_bezirksgericht_dielsdorf",
    "bezirksgericht bülach": "zh_bezirksgericht_buelach",
    "bezirksgericht andelfingen": "zh_bezirksgericht_andelfingen",
    "bezirksgericht affoltern": "zh_bezirksgericht_affoltern",
    # Generic fallback for any bezirksgericht not listed
    "bezirksgericht": "zh_bezirksgericht",
    # --- Specialized courts ---
    "mietgericht": "zh_mietgericht",
    "arbeitsgericht": "zh_arbeitsgericht",
}

# The Arbeitsgericht and the Mietgericht are divisions of a Bezirksgericht, and
# every district has its own. Only the two in Zürich carry a court code of
# their own (zh_arbeitsgericht / zh_mietgericht: the courts behind the AGer-Z
# and ZMP collections). Everywhere else the deciding court is the district
# court and the division is its chamber.
_SPECIALISED_COURTS = ("arbeitsgericht", "mietgericht")
_ZURICH_DISTRICT = "zh_bezirksgericht_zuerich"

_DISTRICT_KEYS = sorted(
    (k for k in _COURT_MAP if k.startswith("bezirksgericht ")), key=len, reverse=True
)
# "Mietgericht des Bezirkes Horgen", "Arbeitsgericht Zürich": the division
# named as the court, the district only in the tail.
_DIVISION_AS_COURT_RE = re.compile(
    r"^(arbeitsgericht|mietgericht)\s+(?:des\s+bezirke?s\s+)?(.+)$", re.IGNORECASE
)


def _clean_kammer(kammer: str | None) -> str | None:
    """The portal prints "-" for "no chamber"."""
    k = (kammer or "").strip()
    return k if k and k != "-" else None


def _district_code(gericht: str) -> tuple[str | None, str | None]:
    """(district court code, division named in the Gericht field) or (None, None)."""
    g = " ".join((gericht or "").lower().split())
    for key in _DISTRICT_KEYS:
        if key in g:
            return _COURT_MAP[key], None
    m = _DIVISION_AS_COURT_RE.match(g)
    if m:
        code = _COURT_MAP.get(f"bezirksgericht {m.group(2).strip()}")
        if code:
            return code, m.group(1).capitalize()
    return None, None


def _map_court(gericht: str, kammer: str) -> tuple[str, str | None]:
    """
    Map Gericht/Behörde + Abteilung/Kammer to (court_code, chamber_str).

    The court code names the court that decided. A district court's
    Arbeitsgericht or Mietgericht stays with that district court and becomes
    its chamber; the Zürich ones keep their own code.
    """
    combined = f"{gericht} {kammer}".lower().strip()
    kammer_clean = _clean_kammer(kammer)

    district, division = _district_code(gericht)
    if district:
        specialised = next((k for k in _SPECIALISED_COURTS if k in combined), None)
        if specialised and district == _ZURICH_DISTRICT:
            # A Kammer that only repeats the court name carries no information.
            if kammer_clean and kammer_clean.lower() == specialised:
                return _COURT_MAP[specialised], None
            return _COURT_MAP[specialised], kammer_clean
        # 2026-10-02: until now every district's Arbeitsgericht / Mietgericht
        # was filed as zh_arbeitsgericht / zh_mietgericht with the chamber
        # dropped — 58 rulings of ten district courts shown as "Arbeitsgericht
        # ZH", and two courts' docket series sharing one id space
        # (AN230001 of Pfäffikon hidden behind AN230001 of Zürich).
        if division and kammer_clean:
            return district, f"{division}, {kammer_clean}"
        return district, kammer_clean or division

    # Check longest keywords first to avoid substring collisions
    for keyword, code in sorted(_COURT_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        if keyword in combined:
            # Chamber is the kammer field if it adds info beyond the court name
            return code, kammer_clean

    # Fallback
    logger.debug(f"ZH unmapped court: gericht={gericht!r}, kammer={kammer!r}")
    return "zh_gerichte", kammer_clean


# ============================================================
# PDF text extraction
# ============================================================


def _extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract text from PDF bytes using pdfplumber, fallback to pdfminer."""
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            pages = []
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages.append(text)
            return "\n\n".join(pages)
    except ImportError:
        pass
    except Exception as e:
        logger.warning(f"pdfplumber failed: {e}")

    try:
        from pdfminer.high_level import extract_text as pdfminer_extract

        return pdfminer_extract(io.BytesIO(pdf_bytes))
    except ImportError:
        pass
    except Exception as e:
        logger.warning(f"pdfminer failed: {e}")

    logger.error("PDF text extraction failed.")
    return ""


# ============================================================
# HTML parsing helpers
# ============================================================


def _get_detail_field(details_soup, label: str) -> str | None:
    """
    Extract a field value from the entscheidDetails block.

    Structure: <p><span>Label</span><span>Value</span></p>
    """
    for p in details_soup.find_all("p"):
        spans = p.find_all("span")
        if len(spans) >= 2:
            if spans[0].get_text(strip=True) == label:
                # Multi-line values (Verweise, Gesetze) are <br>-separated.
                return _tidy(spans[1].get_text("\n", strip=True))
    return None


def _tidy(text: str) -> str:
    """Portal text carries soft hyphens and non-breaking spaces."""
    text = (text or "").replace("\xad", "").replace("\xa0", " ")
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _extract_headnote(details_soup) -> str:
    """
    The Leitsatz: the paragraphs of the details block that are not labelled
    fields. 2,815 of the portal's 37,336 entries carry one (2026-10-02),
    nearly all of the Kassationsgericht's and the Obergericht's leading
    rulings. It was looked for in an <em> the portal never emits, so not one
    was ever stored.
    """
    paras = []
    for p in details_soup.find_all("p", recursive=False):
        if p.find("span", class_="titel"):
            continue
        text = _tidy(p.get_text(" ", strip=True))
        if text:
            paras.append(text)
    return "\n\n".join(paras)


# Shortest text taken as a Leitsatz (the real ones start around 40 characters).
MIN_HEADNOTE_CHARS = 30

# The caption of a Zürich ruling: "Urteil vom 10. Februar 2022",
# "Beschluss und Teilurteil vom 6. Februar 2025", "Beschluss vom 20.06.2013".
# Anchored to a line of its own, so a date quoted in the reasoning ("mit
# Verfügung vom 20. Juni 2013 trat die Einzelrichterin …") is not a caption.
_MONTHS = {"januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5,
           "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10,
           "november": 11, "dezember": 12}
_CAPTION_RE = re.compile(
    r"^[ \t]*(?:(?:Teil|Zwischen|Vor|End)?(?:[Uu]rteil|[Bb]eschluss|[Vv]erfügung(?:en)?|[Ee]ntscheid)"
    r"(?:[ \t]+und[ \t]+)?){1,2}[ \t]+vom[ \t]+"
    r"(\d{1,2})\.[ \t]*(?:(\d{1,2})\.|([A-Za-zä]+))[ \t]*((?:19|20)\d{2})[ \t]*$",
    re.MULTILINE,
)
CAPTION_HEAD_CHARS = 4000


def caption_dates(full_text: str | None) -> set[str]:
    """ISO dates of the caption lines in the head of a ruling."""
    out: set[str] = set()
    for m in _CAPTION_RE.finditer((full_text or "")[:CAPTION_HEAD_CHARS]):
        month = int(m.group(2)) if m.group(2) else _MONTHS.get(m.group(3).lower())
        if not month:
            continue
        try:
            out.add(date(int(m.group(4)), month, int(m.group(1))).isoformat())
        except ValueError:
            continue
    return out


# A docket in a PDF file name: "VO110048-O1.pdf", "AA110010.pdf",
# "60259F69CB005C13C1256EC20039F2A1_UK040072.pdf".
_PDF_DOCKET_RE = re.compile(r"(?:^|_)([A-Z]{2}\d{6})(?=[-_.]|$)")


def _docket_from_pdf(pdf_url: str | None) -> str | None:
    name = (pdf_url or "").rsplit("/", 1)[-1]
    m = _PDF_DOCKET_RE.search(name)
    return m.group(1) if m else None


# "<docket id>_d<YYYYMMDD>": a further ruling of a held docket on another day.
_DATED_ID_RE = re.compile(r"_d\d{8}$")

# The portal's way of saying "none".
_NO_VALUE = {"", "-", "keine", "n/a"}


def _value_or_none(text: str | None) -> str | None:
    t = (text or "").strip()
    return None if t.lower() in _NO_VALUE else t


def _parse_date_ddmmyyyy(text: str) -> date | None:
    """Parse DD.MM.YYYY date string."""
    if not text:
        return None
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass
    return None


def _file_name(url: str | None) -> str:
    """The PDF file name of a URL (PS260330-O1.pdf), the key both sites share."""
    return (url or "").split("?")[0].rstrip("/").rsplit("/", 1)[-1]


def _new_list_filters(article) -> dict[str, str]:
    """The card-filter values of one list entry, by their icon."""
    icons = {"fa-calendar-check": "published", "fa-gavel": "decided",
             "fa-landmark": "court", "fa-sitemap": "kammer",
             "fa-scale-balanced": "entscheidart"}
    out: dict[str, str] = {}
    for button in article.select("button.card-filter"):
        span = button.find("span")
        if span is None:
            continue
        for icon in button.find_all("i"):
            key = next((icons[c] for c in icon.get("class", []) if c in icons), None)
            if key:
                out[key] = span.get_text(" ", strip=True)
                break
    return out


def _parse_new_list(html: str, path: str) -> Iterator[dict]:
    """Stubs of one list of the new decision search (neuheiten, zmp)."""
    soup = BeautifulSoup(html, "html.parser")
    for article in soup.select("article.result-entry"):
        link = article.select_one("a.result-case-link")
        pdf = article.select_one("a.result-pdf")
        if link is None or pdf is None or not link.get("href") or not pdf.get("href"):
            continue
        key = link["href"].rstrip("/").rsplit("/", 1)[-1]
        f = _new_list_filters(article)
        docket_el = article.find("span", attrs={"title": "Geschäftsnummer"})
        num = (docket_el or link).get_text(" ", strip=True)
        gericht = f.get("court") or ""
        if not gericht:
            court_el = article.select_one("span.mx-1")
            gericht = court_el.get_text(" ", strip=True) if court_el else ""
        kammer = f.get("kammer") or ""
        if "|" in gericht and not kammer:
            gericht, kammer = (part.strip() for part in gericht.split("|", 1))
        court_code, chamber = _map_court(gericht, kammer)
        subject = article.select_one("span.result-subject")
        keywords = article.select_one(".collection-keywords")
        titel = _tidy((subject or keywords).get_text(" ", strip=True)) if (subject or keywords) else ""
        headnote = article.select_one("div.headnote")
        leitsatz = _tidy(headnote.get_text(" ", strip=True)) if headnote else ""
        laws = article.select_one("div.result-meta span.text-muted")
        yield {
            "decision_id": make_decision_id(court_code, num),
            "doc_id": f"{path}:{key}",
            "docket_number": num,
            "decision_date": _parse_date_ddmmyyyy(f.get("decided") or ""),
            "court_code": court_code,
            "chamber": chamber,
            "gericht": gericht,
            "kammer": kammer,
            "title": titel,
            "leitsatz": leitsatz if len(leitsatz) >= MIN_HEADNOTE_CHARS else "",
            "entscheidart": f.get("entscheidart") or "",
            "verweise": "",
            "gesetze": laws.get_text(" ", strip=True) if laws else "",
            "pdf_url": urljoin(NEW_BASE, pdf["href"]),
            "source_url": urljoin(NEW_BASE, link["href"]),
        }


# ============================================================
# Scraper
# ============================================================


class ZHGerichteScraper(BaseScraper):
    """
    Scraper for Zürich cantonal court decisions via gerichte-zh.ch TYPO3 API.

    Strategy:
    1. Iterate date windows (500 days each) from 1980 to present
    2. For each window: GET livesearch.php → parse HTML response
    3. Extract paired entscheid + entscheidDetails divs
    4. For each decision: download PDF, extract text, build Decision
    5. State tracking prevents re-scraping

    Rate limit: 1.5s between requests (20,000+ PDFs = ~8 hours)
    """

    REQUEST_DELAY = 1.5
    TIMEOUT = 60
    MAX_ERRORS = 100  # Higher tolerance for large corpus

    @property
    def court_code(self) -> str:
        return "zh_gerichte"

    # ───────────────────────────────────────────────────────────────────────
    # Document-aware identity (2026-10-02)
    # ───────────────────────────────────────────────────────────────────────
    # The portal lists every document on its own: the interim order and the
    # judgment of one case, a ruling after remand, and often the same ruling
    # twice (an edited extract and the full text). decision_id is docket-
    # keyed, so once a docket was held every further document under it was
    # skipped. Checked against the whole listing on 2026-10-02: 235 documents
    # were another ruling of a held docket on another day and were missing.
    # Same class as BGer (e555b27f) and Tribuna (0156e2ff).
    #
    # Sidecar state/zh_gerichte.docids.txt, written by
    # scripts/backfill_zh_hidden_documents.py and appended to here:
    #     doc_id <TAB> decision_id | "-" <TAB> date <TAB> pdf_url
    # ("-" = looked at, not stored: a duplicate listing or a second rendering.)
    # A new document of a held docket with a date we do not hold is fetched as
    # "<docket id>_d<YYYYMMDD>", the id build_fts5 mints for the same case; the
    # docket number stays real. A new document of a date we do hold is another
    # rendering of that ruling and is left alone (logged). Without the sidecar
    # the scraper behaves exactly as before and never writes one.
    MAX_NEW_COLLISIONS = 60     # a doc_id renumbering must not refetch the corpus

    _docids: dict | None = None

    def _docid_sidecar(self) -> Path:
        return Path(self.state.state_file).with_name("zh_gerichte.docids.txt")

    def _load_docids(self) -> None:
        self._docids = None
        self._held: dict[str, list[tuple[str, str]]] = {}
        self._held_files: set[str] = set()
        self._claimed: set[str] = set()
        self._collisions = 0
        if getattr(self, "state", None) is None:
            return
        side = self._docid_sidecar()
        if not side.exists() or side.stat().st_size == 0:
            return                                              # legacy
        docs: dict[str, str] = {}
        stored = 0
        for line in side.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) < 2 or not parts[0]:
                continue
            doc, did = parts[0], parts[1]
            day = parts[2] if len(parts) > 2 else ""
            pdf = parts[3] if len(parts) > 3 else ""
            if pdf:
                self._held_files.add(_file_name(pdf))
            if did != "-":
                if not self.state.is_known(did):
                    continue                                    # crash window: retried
                stored += 1
                self._held.setdefault(_DATED_ID_RE.sub("", did), []).append((day, pdf))
            docs[doc] = did
        known = self.state.count()
        if known > 100 and stored < known // 2:
            logger.error(f"ZH doc-id sidecar holds {stored} stored documents vs {known} "
                         "known ids — refusing half-seeded mode, legacy")
            self._held = {}
            self._held_files = set()
            return
        self._docids = docs

    def _mark_docid(self, doc_id: str, decision_id: str, day: str, pdf_url: str) -> None:
        if self._docids is None or not doc_id or doc_id in self._docids:
            return                                              # legacy never writes
        self._docids[doc_id] = decision_id
        if pdf_url:
            self._held_files.add(_file_name(pdf_url))
        if decision_id != "-":
            self._held.setdefault(_DATED_ID_RE.sub("", decision_id), []).append((day, pdf_url))
        with open(self._docid_sidecar(), "a", encoding="utf-8") as f:
            f.write(f"{doc_id}\t{decision_id}\t{day}\t{pdf_url}\n")

    def _identity(self, stub: dict) -> str | None:
        """decision_id to fetch this listing entry under, or None to skip it."""
        base = stub["decision_id"]
        if self._docids is None:
            return None if self.state.is_known(base) else base
        doc = str(stub.get("doc_id") or "")
        if doc in self._docids:
            return None
        if not self.state.is_known(base) and base not in self._claimed:
            self._claimed.add(base)
            return base
        if stub["decision_date"] is None:
            return None             # undated entry under a held docket: nothing to tell it by
        day = stub["decision_date"].isoformat()
        held = self._held.get(base, [])
        if any(_file_name(pdf) == _file_name(stub["pdf_url"]) for _, pdf in held):
            self._mark_docid(doc, "-", day, stub["pdf_url"])    # the same file listed again
            return None
        if not held:
            return None             # id known from an earlier scheme, no document on file
        if any(d == day for d, _ in held):
            logger.info(f"ZH {stub['docket_number']}: further document {doc} of {day} under a "
                        "held ruling of that day — another rendering, not fetched")
            self._mark_docid(doc, "-", day, stub["pdf_url"])
            return None
        dated = f"{base}_d{day.replace('-', '')}"
        if self.state.is_known(dated) or dated in self._claimed:
            return None
        if self._collisions >= self.MAX_NEW_COLLISIONS:
            if self._collisions == self.MAX_NEW_COLLISIONS:
                logger.error(f"ZH: more than {self.MAX_NEW_COLLISIONS} unknown documents under "
                             "held dockets in one run — did the portal renumber its documents? "
                             "Holding the rest back.")
                self._collisions += 1
            return None
        self._collisions += 1
        self._claimed.add(dated)
        return dated

    def discover_new(self, since_date=None) -> Iterator[dict]:
        """
        Discover all ZH decisions via date-windowed API calls.

        Iterates from EARLY_START to today in TAG_SCHRITTE-day windows.
        Each API call returns all decisions in that date range.
        """
        if since_date and isinstance(since_date, str):
            since_date = parse_date(since_date)

        self._load_docids()

        # Determine start date
        start = since_date if since_date else EARLY_START
        today = date.today()
        delta = timedelta(days=TAG_SCHRITTE - 1)
        one_day = timedelta(days=1)

        total_found = 0
        total_new = 0

        # First: fetch everything before the start date (pre-1980 edge cases)
        # NeueScraper does this: request("", AUFSETZTAG) for anything before 1980
        if not since_date:
            logger.info("ZH: fetching pre-1980 decisions...")
            try:
                for stub in self._fetch_window("", "01.01.1980"):
                    total_found += 1
                    did = self._identity(stub)
                    if did is not None:
                        stub["decision_id"] = did
                        total_new += 1
                        yield stub
            except Exception as e:
                logger.warning(f"ZH pre-1980 fetch failed: {e}")

        # Main date-windowed iteration
        windows = failed_windows = 0
        von = start
        while von <= today:
            bis = von + delta
            if bis > today:
                bis = today

            von_str = von.strftime("%d.%m.%Y")
            bis_str = bis.strftime("%d.%m.%Y")

            logger.info(f"ZH: fetching window {von_str} – {bis_str}")

            windows += 1
            try:
                window_count = 0
                window_new = 0
                for stub in self._fetch_window(von_str, bis_str):
                    window_count += 1
                    total_found += 1
                    did = self._identity(stub)
                    if did is not None:
                        stub["decision_id"] = did
                        window_new += 1
                        total_new += 1
                        yield stub

                logger.info(
                    f"ZH window {von_str}–{bis_str}: "
                    f"{window_count} found, {window_new} new"
                )
            except Exception as e:
                failed_windows += 1
                logger.error(f"ZH window {von_str}–{bis_str} failed: {e}")

            von = bis + one_day

        logger.info(f"ZH old search: {total_found} total, {total_new} new")
        if windows and failed_windows == windows:
            # The relaunch will retire the old livesearch; the new site carries on.
            logger.error("ZH: the old livesearch failed in every window — "
                         "retired? Only the new site was read.")

        yield from self._discover_new_site()
        logger.info("ZH discovery complete")

    def _discover_new_site(self) -> Iterator[dict]:
        """New entries of the new decision search's lists (see the module notes).

        A list that fails or shows no entries is an error that fails the run,
        raised once the other list is read."""
        failures: list[str] = []
        for path, label in NEW_SITE_LISTS:
            url = NEW_BASE + path
            try:
                html = self.get(url, timeout=self.TIMEOUT).text
            except Exception as e:
                logger.error(f"ZH new site: {label} list failed: {e}")
                failures.append(path)
                continue
            stubs = list(_parse_new_list(html, path))
            if not stubs:
                logger.error(f"ZH new site: {label} list shows no entries — layout changed?")
                failures.append(path)
                continue
            new: list[dict] = []
            for stub in stubs:
                if _file_name(stub["pdf_url"]) in self._held_files:
                    continue                        # held under the old portal's file name
                did = self._identity(stub)
                if did is not None:
                    stub["decision_id"] = did
                    new.append(stub)
            logger.info(f"ZH new site: {label}: {len(stubs)} listed, {len(new)} new")
            if new and not NEW_SITE_FETCH:
                logger.warning(
                    f"ZH new site: {len(new)} {label} ruling(s) we do not hold; the site "
                    "refuses our bot its documents (403), not requested: "
                    + ", ".join(f"{s['docket_number']} ({_file_name(s['pdf_url'])})" for s in new))
                continue
            yield from new
        if failures:
            raise RuntimeError(f"ZH new site: list(s) {failures} failed")

    def _fetch_window(self, von: str, bis: str) -> Iterator[dict]:
        """
        Fetch a single date window from the livesearch API.

        Returns iterator of decision stubs.
        """
        params = dict(FIXED_PARAMS)
        params["entscheiddatum_von"] = von
        params["entscheiddatum_bis"] = bis

        resp = self.get(LIVESEARCH_URL, params=params)
        html = resp.text

        if not html or len(html) < 100:
            logger.debug(f"ZH window {von}–{bis}: empty response")
            return

        yield from self._parse_window(html, f"{von}–{bis}")

    def _parse_window(self, html: str, label: str = "") -> Iterator[dict]:
        """Stubs of one livesearch response. Network-free: the metadata
        migration (scripts/migrate_zh_portal_metadata.py) replays it."""
        soup = BeautifulSoup(html, "html.parser")

        # Parse count from <div id="entscheideText"><strong>N</strong>
        count_div = soup.find("div", id="entscheideText")
        if count_div:
            strong = count_div.find("strong")
            if strong:
                try:
                    count = int(strong.get_text(strip=True))
                    logger.debug(f"ZH window {label}: {count} decisions")
                except ValueError:
                    pass

        # Find paired entscheid + entscheidDetails divs
        entscheide = soup.find_all(
            "div", class_=re.compile(r"^entscheid\s+entscheid_nummer_")
        )
        details_divs = soup.find_all(
            "div", class_=re.compile(r"^entscheidDetails\s+container_")
        )

        if len(entscheide) != len(details_divs):
            logger.warning(
                f"ZH window {label}: mismatched counts: "
                f"{len(entscheide)} entscheide vs {len(details_divs)} details"
            )

        # Pair them by extracting IDs
        entscheid_map = {}
        for div in entscheide:
            cls = div.get("class", [])
            cls_str = " ".join(cls) if isinstance(cls, list) else cls
            m = re.search(r"entscheid_nummer_(\S+)", cls_str)
            if m:
                entscheid_map[m.group(1)] = div

        details_map = {}
        for div in details_divs:
            cls = div.get("class", [])
            cls_str = " ".join(cls) if isinstance(cls, list) else cls
            m = re.search(r"container_(\S+)", cls_str)
            if m:
                details_map[m.group(1)] = div

        # Process matched pairs
        for doc_id, entscheid_div in entscheid_map.items():
            if doc_id not in details_map:
                logger.warning(f"ZH no details for doc_id={doc_id}")
                continue

            details_div = details_map[doc_id]
            stub = self._parse_entry(doc_id, entscheid_div, details_div)
            if stub:
                yield stub

    def _parse_entry(self, doc_id: str, entscheid_div, details_div) -> dict | None:
        """Parse a single entscheid + details pair into a stub dict."""

        # Geschäftsnummer (docket number)
        # 9 entries have none; for four the PDF file name carries it (below).
        num = _get_detail_field(details_div, "Geschäftsnummer")

        # Entscheiddatum. 7 entries say "n/A": the stub goes on without a date
        # and fetch_decision reads it from the ruling's caption.
        edatum = _parse_date_ddmmyyyy(_get_detail_field(details_div, "Entscheiddatum") or "")

        # Gericht/Behörde
        gericht = _get_detail_field(details_div, "Gericht/Behörde") or ""

        # Abteilung/Kammer
        kammer = _get_detail_field(details_div, "Abteilung/Kammer") or ""

        # Map to court code
        court_code, chamber = _map_court(gericht, kammer)

        # Titel (from entscheid div: <p><strong>Title</strong></p>)
        titel = ""
        strong = entscheid_div.find("strong")
        if strong:
            titel = _tidy(strong.get_text(" ", strip=True)).replace("\n", " ")

        # Leitsatz. A few entries only repeat the title or say "(Volltext)" /
        # "Muster" there; that is not a headnote.
        leitsatz = _extract_headnote(details_div)
        if len(leitsatz) < MIN_HEADNOTE_CHARS or leitsatz == titel:
            leitsatz = ""

        # Entscheidart
        entscheidart = _value_or_none(_get_detail_field(details_div, "Entscheidart")) or ""

        # Verweise (Weiterzug, verwandte Geschäfte)
        verweise = _value_or_none(_get_detail_field(details_div, "Verweise")) or ""

        # Gesetz/e (the label ends in a dot; without it nothing ever matched)
        gesetze = _value_or_none(
            _get_detail_field(details_div, "Gesetz/e, Verordnung/en etc.")
        ) or ""

        # PDF URL
        pdf_link = details_div.find("a", class_="pdf-icon")
        pdf_url = None
        if pdf_link and pdf_link.get("href"):
            pdf_url = HOST + pdf_link["href"]

        if not pdf_url:
            # Also check for PDF icon image link
            img = details_div.find("img", src=re.compile(r"pdf-icon"))
            if img:
                parent_a = img.find_parent("a")
                if parent_a and parent_a.get("href"):
                    pdf_url = HOST + parent_a["href"]

        if not pdf_url:
            # Try entscheid div too
            for a in entscheid_div.find_all("a", href=True):
                href = a.get("href", "")
                if ".pdf" in href.lower():
                    pdf_url = HOST + href if href.startswith("/") else href
                    break

        if not pdf_url:
            logger.warning(f"ZH no PDF URL for {num} (doc_id={doc_id})")
            return None

        if not num:
            num = _docket_from_pdf(pdf_url)
            if not num:
                # circulars, statute texts, letters: not a ruling with a docket
                logger.info(f"ZH no Geschäftsnummer for doc_id={doc_id} ({pdf_url})")
                return None

        # Build decision ID
        decision_id = make_decision_id(court_code, num)

        # Source URL (print view)
        source_url = PRINT_URL_TEMPLATE.format(doc_id=doc_id)

        return {
            "decision_id": decision_id,
            "doc_id": doc_id,
            "docket_number": num,
            "decision_date": edatum,
            "court_code": court_code,
            "chamber": chamber,
            "gericht": gericht,
            "kammer": kammer,
            "title": titel,
            "leitsatz": leitsatz,
            "entscheidart": entscheidart,
            "verweise": verweise,
            "gesetze": gesetze,
            "pdf_url": pdf_url,
            "source_url": source_url,
        }

    def fetch_decision(self, stub: dict) -> Decision | None:
        """
        Download PDF for a decision and extract text.

        Steps:
        1. Download PDF
        2. Extract text with pdfplumber
        3. Build Decision object with all metadata
        """
        pdf_url = stub["pdf_url"]
        num = stub["docket_number"]

        # Download PDF
        try:
            resp = self.get(pdf_url, timeout=self.TIMEOUT)
        except Exception as e:
            logger.warning(f"ZH PDF download failed for {num}: {e}")
            return None

        content_type = resp.headers.get("Content-Type", "")
        if len(resp.content) < 100:
            logger.warning(
                f"ZH tiny PDF for {num}: {len(resp.content)} bytes, "
                f"Content-Type={content_type}"
            )
            return None

        # Extract text
        full_text = _extract_text_from_pdf(resp.content)
        if not full_text or len(full_text) < 30:
            logger.warning(
                f"ZH PDF text extraction short for {num}: "
                f"{len(full_text or '')} chars"
            )
            if not full_text:
                full_text = f"[PDF text extraction failed for {num}]"

        # No date on the portal ("n/A"): the caption has it.
        if stub["decision_date"] is None:
            own = caption_dates(full_text)
            if len(own) == 1:
                stub["decision_date"] = date.fromisoformat(next(iter(own)))

        # Language detection
        language = detect_language(full_text) if len(full_text) > 100 else "de"

        # Build title
        title = stub.get("title") or f"{stub['gericht']} — {num}"

        # Regeste: combine leitsatz if available
        regeste = stub.get("leitsatz") or None

        # Decision type
        decision_type = stub.get("entscheidart") or None

        # Weiterzug / references ("Weiterzug ans Bundesgericht, 6B_122/2024")
        appeal_info = stub.get("verweise") or None

        # Recorded now, counted only once the id is in state (after the durable
        # write), so a crash in between retries the document.
        if getattr(self, "_docids", None) is not None:
            day = stub["decision_date"].isoformat() if stub["decision_date"] else ""
            self._mark_docid(str(stub["doc_id"]), stub["decision_id"], day, pdf_url)

        return Decision(
            decision_id=stub["decision_id"],
            court=stub["court_code"],
            canton="ZH",
            chamber=stub.get("chamber"),
            docket_number=num,
            decision_date=stub["decision_date"],
            language=language,
            title=title,
            regeste=regeste,
            full_text=full_text,
            source_url=stub["source_url"],
            pdf_url=pdf_url,
            decision_type=decision_type,
            appeal_info=appeal_info,
            cited_decisions=extract_citations(full_text) if len(full_text) > 200 else [],
            external_id=f"zh_gerichte_{stub['doc_id']}",
        )
