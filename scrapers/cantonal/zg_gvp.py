"""
Zug GVP Scraper (Gerichts- und Verwaltungspraxis des Kantons Zug)
==================================================================
Scrapes the published leading decisions of the Zug courts and authorities
from the DecWork platform behind bgs.zg.ch — the same LexWork/DecWork
(Sitrox AG) backend that serves canton AG (scrapers/cantonal/ag_gerichte.py).

Architecture (identical to AG, parametrised for ZG):
- Single POST to /api/main/v1/de/decrees_chronology returns ALL decisions
  (1,357 on 2026-09-08, 1995–2026; 1,264 pre-2019)
- Each decision has a PDF at /api/main/v1/de/decrees_pdf/{decree_id}
- Detail endpoint /api/main/v1/de/decrees/{decree_id} adds publication_date,
  in_force and retracted (one extra call per new decision — 1,357 total, so
  unlike AG we do fetch it)
- Text must be extracted from PDFs

Data source: https://bgs.zg.ch (frontend, "Entscheide")
API backend: https://decwork.zg.ch

What the PDFs are:
- PDFs published 1995–2025 are page ranges of the PRINTED GVP volume (e.g. GVP 1996
  S. 125–127), split out whole page by whole page (PyPDF2). The first and
  last page hold the tail / head of the neighbouring entries, and the printed
  page number sits at the page end. Since 2026-12 the scraper keeps only the
  decision's own entry (own_gvp_entry, "Yearbook entry boundaries" below);
  until then the whole range was stored (repair: scripts/repair_zg_gvp_entries.py).
- The 2006/2007 volume PDFs have no ToUnicode map: every extractor returns
  "(cid:N)" glyph ids (54 rows, 2026-12-20); own_gvp_entry leaves them alone.
- PDFs published since 2026 are born-digital (one entry, or the whole ruling
  with its own header and signature block, no page numbers);
  pdfplumber glues words together on some of them (font kerning), so
  extraction prefers pymupdf when the pdfplumber result looks glued.

Chronology entry fields (same shape as AG):
- id: chronology entry ID (15 entries differ from decree_id — never use it)
- decree_id: the decree ID → PDF and detail endpoints
- number: docket as published. Pre-1999 entries carry an "N/A " prefix
  (DecWork's placeholder for a missing Geschäftsnummer, followed by the GVP
  sequence: "N/A RR 1995 016"); Datenschutzstelle entries are bare sequence
  numbers ("64"). A few numbers have stray leading whitespace.
- decree_date, institution_name, guiding_decree, guidance_summary, year, month
- chronology is nested {year: {German month name: [entries]}} — "Dezember",
  not "12"; discovery orders entries by decree_date, never by the key
- institution_name is COMMA-separated here ("Obergericht, Justizkommission"),
  not slash-separated as in AG, and sometimes repeats the umbrella
  ("Obergericht, Obergericht, Justizkommission").

Court codes: the 2019+ ZG scrapers (zg_obergericht.py, zg_gerichte.py) use
dockets shaped "Z2 2020 47" / "V 2024 109" — the same shape the GVP uses
since 1999. We reuse those two codes so a decision published both on the
Tribuna portal and in the GVP gets the SAME canonical_key
(court|docket-digits|date, e.g. "zg_verwaltungsgericht|V2024109|20241216").
The decision_ids need NOT collide — the production Tribuna id can be
underscored and carry build_fts5's "_d<date>" docket-collision suffix
(zg_verwaltungsgericht_V_2024_109_d20241216) — because the merge happens in
build_fts5._dedup_decisions on the canonical_key: the row with the most
full_text + regeste survives (the GVP PDF text beats a 50-char Tribuna stub)
and the loser's regeste is backfilled into the survivor. Same court code on
both sides, so no _COURT_OVERLAP_GROUPS entry is needed.

Regeste: guidance_summary is the court-authored headnote as published in the
GVP; stored verbatim (R1–R3: never synthesised).

Collection: the API does not expose the GVP volume/page (the frontend label
is an i18n key, DECREE_COLLECTION_ABBREVIATION); `collection` stays None.
"""

from __future__ import annotations

import logging
import re
from typing import Iterator

from base_scraper import BaseScraper
from models import Decision, detect_language, extract_citations, make_decision_id, parse_date
from scrapers.cantonal.ag_gerichte import extract_text_from_pdf as _extract_text_pdfplumber_first

logger = logging.getLogger(__name__)

# ============================================================
# Constants
# ============================================================

HOST = "https://decwork.zg.ch"
ORIGIN = "https://bgs.zg.ch"
CHRONOLOGY_URL = f"{HOST}/api/main/v1/de/decrees_chronology"
DETAIL_URL = f"{HOST}/api/main/v1/de/decrees"  # /{decree_id}
PDF_URL = f"{HOST}/api/main/v1/de/decrees_pdf"  # /{decree_id}

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": ORIGIN,
}

# Source URL template (links to the frontend, not the API)
SOURCE_URL_TEMPLATE = f"{ORIGIN}/app/de/decrees/{{decree_id}}"

CANTON = "ZG"
EXTERNAL_ID_PREFIX = "decwork_zg_"
FALLBACK_COURT = "zg_gvp"

# ============================================================
# Institution name → court code mapping
# ============================================================

# ZG institution names seen in the chronology (2026-09-08, count):
#   Verwaltungsgericht 402 · Regierungsrat 303 · Obergericht, Justizkommission 178
#   Kantonsgericht 134 · Datenschutzstelle 101 · Obergericht, Zivilabteilung 76
#   Obergericht, Beschwerdeabteilung 47 · Obergericht, Obergericht, Justizkommission 44
#   Aufsichtskommission über die Rechtsanwältinnen und Rechtsanwälte 26
#   Strafgericht 20 · Obergericht, Strafabteilung 17 · Landammann 3
#   Strafgericht, Berufungskammer 3 · Obergericht 3
#
# The FIRST part is the institution; the rest is the chamber. Keys are
# matched as substrings of the lower-cased first part, longest key first
# (so "spezialverwaltungsgericht", should it ever appear, would not be
# swallowed by "verwaltungsgericht").
_COURT_MAP: dict[str, str] = {
    # existing codes (Tribuna scrapers since 2019) — rows merge by docket
    "verwaltungsgericht": "zg_verwaltungsgericht",
    "obergericht": "zg_obergericht",
    # new codes
    "kantonsgericht": "zg_kantonsgericht",
    "strafgericht": "zg_strafgericht",
    "regierungsrat": "zg_regierungsrat",
    "landammann": "zg_regierungsrat",  # chamber "Landammann" (see parse_institution)
    "datenschutzstelle": "zg_datenschutzstelle",
    "aufsichtskommission": "zg_anwaltsaufsicht",
}

_COURT_KEYS_LONGEST_FIRST = sorted(_COURT_MAP, key=len, reverse=True)

# "N/A " placeholder in front of pre-1999 dockets ("N/A RR 1995 016").
_NA_PREFIX_RE = re.compile(r"^\s*N/A\s+", re.IGNORECASE)


def clean_docket(number: str | None) -> str:
    """Normalise the published number to the docket we store.

    Strips the DecWork "N/A " placeholder and surrounding whitespace, and
    collapses internal runs of whitespace. Nothing else is touched — the
    docket must stay the string the court published so that it matches the
    Tribuna-scraped rows ("Z2 2020 47") and cite() can render it.
    """
    if not number:
        return ""
    docket = _NA_PREFIX_RE.sub("", number)
    return re.sub(r"\s+", " ", docket).strip()


def institution_parts(institution_name: str | None) -> list[str]:
    """Split the comma-separated institution_name into its distinct parts.

    "Obergericht, Obergericht, Justizkommission" → ["Obergericht", "Justizkommission"]
    (the API sometimes repeats the umbrella; 44 live rows in 2026-09).
    """
    if not institution_name:
        return []
    parts: list[str] = []
    for part in (p.strip() for p in re.split(r"[,/]", institution_name)):
        if part and part not in parts:  # drop repeats ("Obergericht, Obergericht, …")
            parts.append(part)
    return parts


def parse_institution(institution_name: str | None) -> tuple[str, str | None]:
    """Parse the comma-separated institution_name into (court_code, chamber).

    "Obergericht, Justizkommission"               → ("zg_obergericht", "Justizkommission")
    "Obergericht, Obergericht, Justizkommission"  → ("zg_obergericht", "Justizkommission")
    "Strafgericht, Berufungskammer"               → ("zg_strafgericht", "Berufungskammer")
    "Landammann"                                  → ("zg_regierungsrat", "Landammann")
    "Verwaltungsgericht"                          → ("zg_verwaltungsgericht", None)
    """
    parts = institution_parts(institution_name)
    if not parts:
        return FALLBACK_COURT, None

    head = parts[0].lower()
    court_code = FALLBACK_COURT
    for key in _COURT_KEYS_LONGEST_FIRST:
        if key in head:
            court_code = _COURT_MAP[key]
            break

    chamber_parts = parts[1:]
    if "landammann" in head:
        # The Landammann decides as the head of the Regierungsrat; keep the
        # organ visible as the chamber rather than minting a fourth-tier code.
        chamber_parts = [parts[0]] + chamber_parts
    chamber = " / ".join(chamber_parts).strip() or None
    return court_code, chamber


# ============================================================
# PDF text extraction
# ============================================================

_GLUED_WORD_LEN = 40
_GLUED_RATIO = 0.01  # >1% of tokens longer than 40 chars ⇒ spaces were lost


def looks_glued(text: str) -> bool:
    """True when the extractor dropped inter-word spaces.

    German compounds are long but rarely exceed 40 characters; a text where
    more than 1% of the tokens do has lost its spaces (seen with pdfplumber
    on the 2024 GVP PDFs: 119 of 1,588 tokens over 40 chars, pymupdf 0).
    """
    words = text.split()
    if len(words) < 20:
        return False
    long_words = sum(1 for w in words if len(w) > _GLUED_WORD_LEN)
    return long_words / len(words) > _GLUED_RATIO


def _extract_with_pymupdf(pdf_bytes: bytes) -> str:
    try:
        import fitz
    except ImportError:
        return ""
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages = [page.get_text() for page in doc]
        doc.close()
        return "\n\n".join(p for p in pages if p.strip())
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"pymupdf failed: {e}")
        return ""


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """AG's extractor (pdfplumber → pymupdf → pdfminer), with a glue check.

    If the first result has lost its spaces, prefer pymupdf's rendering of
    the same PDF when that one is intact.
    """
    text = _extract_text_pdfplumber_first(pdf_bytes)
    if text and looks_glued(text):
        alt = _extract_with_pymupdf(pdf_bytes)
        if len(alt) >= 50 and not looks_glued(alt):
            logger.debug("pdfplumber output glued; using pymupdf text")
            return alt
    return text


# ============================================================
# Yearbook entry boundaries
# ============================================================
#
# DecWork serves a GVP decision as a page range of the printed yearbook, split
# out of the volume PDF whole page by whole page (PyPDF2; every publication
# year 1995-2025). A page holds the tail of the entry before and the head of the
# entry after, and DecWork's range is now and then off by an entry, so the
# own text can start or end in a neighbour's PDF. Measured 2026-12-20 on the HF
# mirror (475c8cce): of 1,354 GVP rows, 250 hold their entry alone, 903 carry
# another entry's text before and/or after their own (head only 267, tail only
# 299, both 337), 133 give no regeste or anchor to cut by, 54 are glyph
# garbage (2006/2007 volumes) and 14 are born-digital 2026 publications.
#
# The own entry is found without guessing at the layout of a page:
#   start  the court-authored regeste (guidance_summary, printed in the
#          yearbook under the entry's heading) located in the text, then
#          widened upward over the entry's heading lines ("1.6 Art. 147 ZPO",
#          "Regeste:"); everything before it is the previous entry
#   end    the entry's signature: the deciding body and the decision date
#          closing a short line ("Obergericht, II. Beschwerdeabteilung,
#          12. April 2012", "Urteil des Verwaltungsgerichts vom 28. Mai 2004
#          V 2004/36"), or, where DecWork's date is wrong, the printed docket,
#          plus its trailer lines ("Das Urteil ist rechtskräftig.", an appeal
#          note in parentheses); everything after it is the next entry
# A side is cut only when its anchor is found once; nothing is ever rewritten,
# only sliced, so the kept text is verbatim PDF text.

_MONTHS_DE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
    "August", "September", "Oktober", "November", "Dezember",
)
_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}
_ANY_DATE_RE = re.compile(r"\b\d{1,2}\.\s*(?:" + "|".join(_MONTHS_DE) + r"|Maerz)\s+\d{4}\b")
# a line opening with a date or a year continues a sentence ("... hat das
# Bundesgericht am / 6. November 2017 abgewiesen", "... Obergerichts BZ /
# 2022 69 vom 14. September 2022"); it is no numbered heading
_DATE_START_RE = re.compile(r"^\s*(?:\d{1,2}\.\s*(?:" + "|".join(_MONTHS_DE) + r"|Maerz)\b|(?:19|20)\d\d\b)")
# a line ending in an abbreviation that takes a number runs on ("Verletzung
# von Art. / 9 BV.")
_RUNS_ON = ("Art.", "Abs.", "Ziff.", "lit.", "Nr.", "Bst.", "S.", "E.", "i.S.", "i. S.", " c.", " vom", " am", ",", " und")
_PAGE_NO_RE = re.compile(r"^\s*\d{1,3}\s*$")
_HEADING_RE = re.compile(r"^\s*(?:[IVX]+\.|[A-H]\s|[A-H]\.|\d+(?:\.\d+)*\.?)\s*\S")
_REGESTE_LABEL_RE = re.compile(r"^\s*Regeste\s*:?\s*$")
_NEXT_START_RE = re.compile(r"^\s*(?:Regeste\b|Art\.\s|§)")
# What may follow the date on a signature line: a docket, "i.S. X./Y.", a
# remark after a semicolon, a closing parenthesis.
_SIG_REST_RE = re.compile(
    r"[.;,]?\s*(?:\([^)]*\)?\.?|i\.\s?S\..*|[A-Z]{1,3}\d?\s*\d{4}\s*[/ -]?\s*\d*[^\n]{0,24}|"
    r"(?:in|nicht in) Rechtskraft.*|;.*|,?\s*zur Zeit.*|\)\.?|)$"
)
# The deciding body, as whole words ("Gesuchstellerin" is not a "stelle").
_SIG_WHO_RE = re.compile(
    r"(?<!\w)(?:\w*[Gg]erichts?\w*|\w*[Kk]ommission|Regierungsrat\w*|RRB|Landammann|\w*[Pp]räsidi\w*|"
    r"Datenschutz\w*|\w*[Dd]irektion|\w*[Aa]bteilung|\w*[Kk]ammer|\w*[Rr]ichter\w*|Urteil|Entscheid|"
    r"Beschluss|Verfügung|ABVSA|\w*[Ii]nspektorat|\w*[Aa]mt)(?!\w)"
)
_TRAILER_RE = re.compile(
    r"^\s*(?:\(|(?:Das|Der|Die)\s+(?:Urteil|Entscheid|Beschluss)\b|"
    r"(?:Eine?|Das|Der|Die)\s+(?:[^\n]{0,40}?\s)?(?:gegen|dagegen)\b|"  # "Eine am 8. März 2012 dagegen erhobene ..."
    r"Bestätigt\b|Verfahrensnummer\b|Das\s+Bundesgericht\b|"
    r"Auf\s+(?:eine|die)\s+(?:[^\n]{0,40}?\s)?(?:gegen|dagegen)\b|Gegen\s+(?:diesen|dieses|das|den|die)\b|(?:\.\s?){3}\s*$|…\s*$|"
    r"[A-Z]{1,3}\d?\s+\d{4}[\s/]\d+|\d{4}\s+\d+\)|.*rechtskräftig)"
)
_TRAILER_MAX = 700  # chars of trailer lines after a signature
_SUBSTANTIVE_MIN = 40  # chars of foreign text worth cutting
_OWN_MIN = 300  # never keep less than this


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    """Lower-case alphanumerics of ``text`` (ligatures expanded, line-end
    hyphens joined) and, per kept character, its offset in ``text``."""
    out: list[str] = []
    idx: list[int] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "-":
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j < n and text[j] == "\n":
                i = j + 1
                continue
        for c in _LIGATURES.get(ch, ch).lower():
            if c.isalnum():
                out.append(c)
                idx.append(i)
        i += 1
    return "".join(out), idx


def _line_spans(text: str) -> list[tuple[int, int, str]]:
    spans, pos = [], 0
    for line in text.split("\n"):
        spans.append((pos, pos + len(line), line))
        pos += len(line) + 1
    return spans


def _line_at(spans: list[tuple[int, int, str]], offset: int) -> int:
    for k, (a, b, _) in enumerate(spans):
        if a <= offset <= b:
            return k
    return len(spans) - 1


def gvp_pages(text: str) -> list[tuple[int | None, str]]:
    """Split a page-range text into (printed page number, page text).

    The extractors join pages with a blank line; the printed number is the
    page's last line (pdfplumber) or its first or second line (pymupdf puts
    the running head and number first; old volumes print the number under the
    running head)."""
    pages = []
    for chunk in re.split(r"\n\s*\n", text or ""):
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        if not lines:
            continue
        number = None
        for cand in (lines[-1], lines[0], lines[1] if len(lines) > 1 else ""):
            if _PAGE_NO_RE.match(cand):
                number = int(cand)
                break
        pages.append((number, chunk.strip("\n")))
    return pages


def _page_heads(text: str) -> set[str]:
    """Running heads: the first line of each page that is not its number."""
    heads = set()
    for _, page in gvp_pages(text):
        lines = [ln.strip() for ln in page.split("\n") if ln.strip()]
        for ln in lines[:2]:
            if not _PAGE_NO_RE.match(ln):
                heads.add(ln)
                break
    return heads


def _is_furniture(line: str, heads: set[str]) -> bool:
    s = line.strip()
    return not s or bool(_PAGE_NO_RE.match(s)) or s in heads


def _substantive(chunk: str, heads: set[str]) -> int:
    return sum(len(ln.strip()) for ln in chunk.split("\n") if not _is_furniture(ln, heads))


def _regeste_anchor(text: str, regeste: str | None) -> int | None:
    """Offset of the printed regeste when its opening occurs exactly once."""
    nt, idx = _norm_with_map(text)
    nr, _ = _norm_with_map(regeste or "")
    for k in (60, 40):
        key = nr[:k]
        if len(key) < 25:
            return None
        first = nt.find(key)
        if first < 0:
            continue
        if nt.find(key, first + 1) >= 0:
            return None  # twice: two entries open alike, no safe anchor
        return idx[first]
    return None


def _entry_start(text: str, anchor: int, heads: set[str]) -> int:
    """Widen the regeste anchor upward over the entry's heading lines."""
    spans = _line_spans(text)

    def heading(s: str) -> bool:
        return bool(_HEADING_RE.match(s)) and not s.endswith(".") and len(s) < 160 and not _ANY_DATE_RE.search(s)

    li = _line_at(spans, anchor)
    start = li
    j = li - 1
    while j >= 0:
        s = spans[j][2].strip()
        if _is_furniture(s, heads):
            j -= 1
            continue
        if _REGESTE_LABEL_RE.match(s) or heading(s):
            start = j
            j -= 1
            continue
        # a heading wrapped onto a second line: "4.6 Art. 3 ... Art. 49bis" / "AHVV",
        # or closing the heading's parenthesis: "6.2 Amtshilfe (... von Dritt-" /
        # "parteien an die Steuerbehörde)"
        prev = spans[j - 1][2].strip() if j > 0 else ""
        closes_paren = s.endswith(")") and prev.count("(") > prev.count(")")
        if (j > 0 and len(s) < 80 and (closes_paren or not s.endswith((".", ")", ":")))
                and not _ANY_DATE_RE.search(s) and heading(prev)):
            start = j - 1
            j -= 2
            continue
        break
    return spans[start][0]


def _date_re(iso: str) -> re.Pattern | None:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m:
        return None
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not 1 <= month <= 12:
        return None
    name = _MONTHS_DE[month - 1]
    name = "(?:März|Maerz)" if name == "März" else name
    return re.compile(rf"\b0?{day}\.\s*{name}\s+{year}\b")


def _docket_re(docket: str | None) -> re.Pattern | None:
    """The printed docket, tolerant of "S 2004 / 83" vs "S 2004/83"."""
    parts = [p for p in re.split(r"[\s/]+", docket or "") if p]
    if len(parts) < 2:
        return None
    return re.compile(r"(?<!\w)" + r"[\s/]*".join(re.escape(p) for p in parts) + r"(?!\w)")


def _signature_at(text: str, spans, m: re.Match) -> tuple[int, int] | None:
    """The signature (start, end) when the date match ``m`` closes a short
    line naming a deciding body, else None."""
    li = _line_at(spans, m.end())
    _, lb, _ = spans[li]
    rest = text[m.end():lb].strip()
    # an appeal note may follow in parentheses: "..., 6. Juni 2013 (eine dagegen
    # erhobene Beschwerde wies das Bundesgericht ... ab)"
    if len(rest) > (200 if rest.startswith("(") else 80) or not _SIG_REST_RE.fullmatch(rest):
        return None
    first = _line_at(spans, m.start())
    sa = spans[first][0]
    lead = text[sa:m.start()].strip()
    if len(lead) > 130:
        return None

    def opens_with_body(s: str) -> bool:
        return bool(s) and (s[0].isupper() or s[0] == "(") and bool(_SIG_WHO_RE.search(s))

    if not opens_with_body(lead):
        # the body on the line above: "Obergericht, II. Beschwerdeabteilung als
        # Aufsichtsbehörde über Schuldbetreibung" / "und Konkurs, 9. Dezember 2016"
        prev = spans[first - 1][2].strip() if first else ""
        if not (opens_with_body(prev) and len(prev) < 130 and len(lead) < 30
                and not _ANY_DATE_RE.search(prev)):
            return None
        sa = spans[first - 1][0]
    # A parenthesis left open runs on: "(Z2" / "2021 30)", or
    # "(Kantonsgerichtspräsidium, 31. August 1995, i.S. X-Stiftung/Regierungsrat" /
    # "des Kantons Zug)".
    end = lb
    depth = text[sa:lb].count("(") - text[sa:lb].count(")")
    k = li
    while depth > 0 and k + 1 < len(spans) and k - li < 2:
        k += 1
        depth += spans[k][2].count("(") - spans[k][2].count(")")
        end = spans[k][1]
    return sa, end


def _own_signature(text: str, decision_date: str, docket: str | None, after: int) -> tuple[int, int] | None:
    spans = _line_spans(text)
    dre = _date_re(decision_date)
    if dre:
        for m in dre.finditer(text, after):
            sig = _signature_at(text, spans, m)
            if sig:
                return sig
    kre = _docket_re(docket)
    if kre:  # DecWork's date can be wrong (Z1 2023 6: 2023-01-07, printed 7. November 2023)
        for km in kre.finditer(text, after):
            dates = list(_ANY_DATE_RE.finditer(text, max(after, km.start() - 200), km.start()))
            if dates:
                sig = _signature_at(text, spans, dates[-1])
                if sig and sig[1] >= km.end():
                    return sig
                # the docket on a line of its own: "..., vom 7. November 2023" / "(Z1 2023 6)"
                if sig and 0 <= km.start() - sig[1] <= 2:
                    return sig[0], spans[_line_at(spans, km.end())][1]
    return None


def _entry_end(text: str, sig: tuple[int, int], heads: set[str]) -> int:
    """Extend the signature over its trailer lines."""
    spans = _line_spans(text)
    end = sig[1]
    acc = 0
    sig_line = spans[_line_at(spans, sig[1])][2].strip()
    # "25. November 2010; eine gegen die Verfügung" runs on to the next line
    runs_on = sig_line.endswith(_RUNS_ON)
    # "vom 5. Januar 2023 (Z2" / page break / "2022 37)": the docket's
    # parenthesis closes on the next page
    sig_text = text[spans[_line_at(spans, sig[0])][0]:sig[1]]  # may span lines
    depth = max(0, sig_text.count("(") - sig_text.count(")"))
    # a signature closes on a date, a docket, "." or ")": one ending in a word
    # ("... des Obergerichts BZ" / page break / "2022 69 vom ...") runs on
    cont = (
        (";" in sig_line and not sig_line.endswith((".", ")")))
        or runs_on
        or depth > 0
        or sig_line[-1:].isalpha()
    )
    for _, b, line in spans[_line_at(spans, sig[1]) + 1:]:
        s = line.strip()
        if _is_furniture(s, heads):
            continue
        starts_next = bool(
            (_HEADING_RE.match(s) and not _DATE_START_RE.match(s))
            or _NEXT_START_RE.match(s)
            or _REGESTE_LABEL_RE.match(s)
        )
        lower = s[:1].islower()  # "sowie des Urteils ...": continues the line before
        if (cont and (depth > 0 or runs_on or not starts_next)) or ((_TRAILER_RE.match(s) or lower) and not starts_next):
            acc += len(s)
            if acc > _TRAILER_MAX:
                break
            end = b
            depth = max(0, depth + s.count("(") - s.count(")"))
            runs_on = s.endswith(_RUNS_ON)
            cont = depth > 0 or runs_on or not (s.endswith((".", ")")) or "rechtskräftig" in s)
            continue
        break
    return end


_REGESTE_DASH_RE = re.compile(r"\S\s+[–—-]\s+\S|\S[–—]\S")
_BODY_START_RE = re.compile(r"^\s*(?:Aus den Erwägungen|Sachverhalt|Erwägungen)\b")


def _trailer_only(head: str, heads: set[str]) -> bool:
    """True when the text before the own entry is nothing but the previous
    entry's trailer, its signature being on the page before ("2022 37)" /
    "Das Urteil ist rechtskräftig.")."""
    lines = [ln.strip() for ln in head.split("\n") if not _is_furniture(ln, heads)]
    return bool(lines) and sum(map(len, lines)) <= 250 and all(_TRAILER_RE.match(ln) for ln in lines)


def _closes_with_signature(head: str, heads: set[str]) -> bool:
    """True when the text before the own entry ends with an entry's signature
    (plus at most its trailer lines)."""
    if _trailer_only(head, heads):
        return True
    spans = _line_spans(head)
    tail_start = max(0, len(head) - _TRAILER_MAX - 250)
    for m in _ANY_DATE_RE.finditer(head, tail_start):
        sig = _signature_at(head, spans, m)
        if sig and _substantive(head[sig[1]:], heads) <= _TRAILER_MAX:
            return True
    return False


def _opens_like_entry(tail: str, heads: set[str]) -> bool:
    """True when the text after the own entry starts like a yearbook entry: a
    numbered or chapter heading, "Regeste", or a regeste line ("Art. 576 ZGB. –
    ...", "Zustellfiktion bei ... — ..."), or a few regeste lines followed
    by "Aus den Erwägungen"."""
    lines = [ln.strip() for ln in tail.split("\n") if not _is_furniture(ln.strip(), heads)]
    lines = [ln for ln in lines if ln]
    if not lines:
        return False
    first = lines[0]
    if _BODY_START_RE.match(first):
        return False  # "Aus den Erwägungen des Bundesgerichts:" of the own appeal note
    if (_HEADING_RE.match(first) and not _DATE_START_RE.match(first)) or _NEXT_START_RE.match(first) or _REGESTE_LABEL_RE.match(first):
        return True
    # a regeste whose dash comes after a line break or two ("Nach Abschluss
    # ... gestützt / auf das Schulgesetz ausgeschlossen – § 5 Abs. 2 SchulG")
    if _REGESTE_DASH_RE.search(" ".join(lines[:4])[:300]):
        return True
    # a regeste without a dash: the next entry's body opens a few lines on
    # (not on the first line: that is the own body after a false signature)
    return any(_BODY_START_RE.match(ln) for ln in lines[1:12])


def _entry_boundary_between(text: str, lo: int, hi: int, heads: set[str]) -> bool:
    """True when a signature followed by an entry opening lies in text[lo:hi],
    i.e. the span holds the end of one entry and the start of another."""
    spans = _line_spans(text)
    for m in _ANY_DATE_RE.finditer(text, lo, hi):
        sig = _signature_at(text, spans, m)
        if not sig or sig[1] >= hi:
            continue
        line = text[sig[0]:sig[1]].lstrip("( ")
        # a real entry signature opens with the deciding body; a cited federal
        # ruling ("Urteil des Bundesgerichts 5A_409/2008 vom ...") is body text
        if not _SIG_WHO_RE.match(line) or "Bundesgericht" in line:
            continue
        after = text[_entry_end(text, sig, heads):hi]
        if _substantive(after, heads) > _SUBSTANTIVE_MIN and _opens_with_regeste(after, heads):
            return True
    return False


_STATUTE_REGESTE_RE = re.compile(r"^(?:Art\.|§§?)\s.{0,160}?\s[–—]\s")


def _opens_with_regeste(text: str, heads: set[str]) -> bool:
    """Stricter than _opens_like_entry: within its first four lines the text
    shows a regeste ("Regeste:" or a statute line with a dash, "Art. 83 Abs. 2
    ZGB. – ..."), as every yearbook entry does and a numbered Erwägung does not."""
    seen = 0
    for line in text.split("\n"):
        s = line.strip()
        if _is_furniture(s, heads):
            continue
        if _REGESTE_LABEL_RE.match(s) or _STATUTE_REGESTE_RE.match(s):
            return True
        seen += 1
        if seen >= 4:
            break
    return False


def _in_regeste(text: str, sig: tuple[int, int], regeste: str | None) -> bool:
    """True when the signature match is a decision reference the regeste
    itself quotes (old volumes close the regeste with "(RRB ... vom <date>)")."""
    if not regeste:
        return False
    spans = _line_spans(text)
    line_start = spans[_line_at(spans, sig[0])][0]
    key = _norm_with_map(text[line_start:sig[1]])[0]
    return len(key) >= 12 and key in _norm_with_map(regeste)[0]


def own_gvp_entry(
    text: str, regeste: str | None, decision_date: str, docket: str | None
) -> tuple[int, int, str] | None:
    """(start, end, status) of the decision's own yearbook entry in a page-range
    text, or None when there is nothing safe to cut.

    status: "complete" (no foreign text left on either side), "head" (the
    foreign head is cut, the end is not: the signature is not in the text, or
    what follows it does not open like an entry), "tail" (the foreign tail is
    cut, the head is not: the regeste is not in the text, the entry starting
    before the PDF). A side is cut only if more than a few characters of foreign text
    lie beyond it."""
    if not text or "(cid:" in text:
        return None
    heads = _page_heads(text)
    anchor = _regeste_anchor(text, regeste)
    start = _entry_start(text, anchor, heads) if anchor is not None else None
    sig = _own_signature(text, decision_date, docket, after=start or 0)
    if sig and _in_regeste(text, sig, regeste):
        sig = None  # "(RRB i.S. X. AG vom 20. Oktober 1998)." closing the regeste
    if sig and start is not None and _entry_boundary_between(text, start, sig[0], heads):
        sig = None  # the date/docket match lies in a later entry: no safe end
    end = _entry_end(text, sig, heads) if sig else None
    if start is not None and end is not None and end <= start:
        return None
    # Cut a side only when what lies beyond it is demonstrably another entry:
    # the head must close with that entry's signature, the tail must open like
    # an entry. Born-digital PDFs (one entry, or a whole ruling with its own
    # header and signature block) then stay untouched.
    cut_head = (
        start is not None
        and (_substantive(text[:start], heads) > _SUBSTANTIVE_MIN or _trailer_only(text[:start], heads))
        and _closes_with_signature(text[:start], heads)
    )
    cut_tail = (
        end is not None
        and _substantive(text[end:], heads) > _SUBSTANTIVE_MIN
        and _opens_like_entry(text[end:], heads)
    )
    if not (cut_head or cut_tail):
        return None
    s = start if cut_head else 0
    e = end if cut_tail else len(text)
    if _substantive(text[s:e], heads) < _OWN_MIN:
        return None
    # "complete" only when no foreign text is left on either side: an end
    # found but not cut (the text after it does not open like an entry) keeps
    # that text, so the entry is not known to be whole.
    head_clean = cut_head or (start is not None and _substantive(text[:start], heads) <= _SUBSTANTIVE_MIN)
    tail_clean = cut_tail or (end is not None and _substantive(text[end:], heads) <= _SUBSTANTIVE_MIN)
    if head_clean and tail_clean:
        status = "complete"
    else:
        status = "head" if cut_head else "tail"
    return s, e, status


def own_entry_whole(text: str, regeste: str | None, decision_date: str, docket: str | None) -> bool:
    """True when the text holds the entry's regeste and its signature, i.e.
    nothing of the own entry lies outside it."""
    if not text or "(cid:" in text:
        return False
    anchor = _regeste_anchor(text, regeste)
    if anchor is None:
        return False
    start = _entry_start(text, anchor, _page_heads(text))
    return _own_signature(text, decision_date, docket, after=start) is not None


def assemble_pages(page_lists: list[list[tuple[int | None, str]]]) -> dict[int, str]:
    """One text per printed page from the page lists of several PDFs of the
    same volume. A page two PDFs disagree on is dropped (it would join
    unrelated text); pages without a number are skipped."""
    pages: dict[int, str] = {}
    conflict: set[int] = set()
    for plist in page_lists:
        for number, page in plist:
            if number is None or number in conflict:
                continue
            if number not in pages:
                pages[number] = page
            elif _norm_with_map(pages[number])[0][:400] != _norm_with_map(page)[0][:400]:
                conflict.add(number)
                del pages[number]
    return pages


def entry_from_volume(
    own_text: str,
    pages: dict[int, str],
    regeste: str | None,
    decision_date: str,
    docket: str | None,
    reach: int = 8,
) -> str | None:
    """The complete own entry cut from the assembled volume pages around the
    decision's own pages, or None. Used when the own PDF holds only part of
    the entry (DecWork's page range starts or ends an entry too early)."""
    own_numbers = [n for n, _ in gvp_pages(own_text) if n is not None]
    if not own_numbers:
        return None
    lo, hi = min(own_numbers), max(own_numbers)
    window = []
    for n in range(lo - reach, hi + reach + 1):
        if n in pages:
            window.append((n, pages[n]))
        elif lo <= n <= hi:
            return None
    # keep the contiguous run that holds the own pages
    run: list[tuple[int, str]] = []
    for n, page in window:
        if run and n != run[-1][0] + 1:
            if run[-1][0] >= lo:
                break
            run = []
        run.append((n, page))
    if not run or run[0][0] > lo or run[-1][0] < hi:
        return None
    joined = "\n\n".join(page for _, page in run)
    cut = own_gvp_entry(joined, regeste, decision_date, docket)
    if not cut or cut[2] != "complete":
        return None
    return joined[cut[0]:cut[1]].strip()


# ============================================================
# Scraper
# ============================================================


class ZGGVPScraper(BaseScraper):
    """
    Zug GVP (Gerichts- und Verwaltungspraxis) via the DecWork API.

    Strategy (as AG):
    1. POST chronology → all decree stubs in one call
    2. For each unknown stub: detail JSON (publication_date, retracted),
       PDF download, text extraction, Decision
    3. Polite rate limit (1.5 s between requests)

    Rows land in output/decisions/zg_gvp.jsonl under the SPECIFIC court code
    (zg_verwaltungsgericht, zg_obergericht, zg_kantonsgericht, …); the
    scraper key only names the source and its state file.
    """

    REQUEST_DELAY = 1.5
    TIMEOUT = 60
    MAX_ERRORS = 50

    @property
    def court_code(self) -> str:
        return "zg_gvp"

    # ---- discovery ------------------------------------------------------

    def _fetch_chronology(self) -> dict:
        logger.info("Fetching ZG GVP chronology index...")
        response = self.post(CHRONOLOGY_URL, headers=HEADERS, json={})
        data = response.json()
        count = data.get("count", "?")
        if isinstance(count, int):
            self.portal_count = count
        logger.info(f"ZG GVP chronology: {count} total decisions")
        return data

    @staticmethod
    def stub_from_entry(entry: dict) -> dict:
        """Build the discovery stub for one chronology entry (pure)."""
        decree_id = str(entry["decree_id"])
        docket = clean_docket(entry.get("number"))
        institution = entry.get("institution_name") or ""
        specific_court, _ = parse_institution(institution)
        # Deterministic id from court + docket — the same id the Tribuna
        # scrapers mint, so overlapping rows collapse in the build.
        decision_id = (
            make_decision_id(specific_court, docket)
            if docket
            else f"{specific_court}_{EXTERNAL_ID_PREFIX}{decree_id}"
        )
        summary = entry.get("guidance_summary") or ""
        return {
            "decree_id": decree_id,
            "docket_number": docket,
            "decree_date": entry.get("decree_date") or "",
            "institution_name": institution,
            "guiding_decree": bool(entry.get("guiding_decree", False)),
            "guidance_summary": summary.strip(),
            "decision_id": decision_id,
        }

    def discover_new(self, since_date=None) -> Iterator[dict]:
        """Yield stubs for decisions not yet in state, newest first."""
        data = self._fetch_chronology()
        chronology = data.get("chronology", {}) or {}

        if since_date and isinstance(since_date, str):
            since_date = parse_date(since_date)

        total = 0
        yielded = 0
        for year in sorted(chronology.keys(), key=int, reverse=True):
            if since_date and int(year) < since_date.year:
                continue
            # Month buckets are keyed by German month NAME ("Dezember"), not
            # by number; every entry carries its own decree_date, so order a
            # year's entries by that instead of trusting the key.
            months = chronology[year] or {}
            entries = [e for bucket in months.values() for e in (bucket or [])]
            entries.sort(key=lambda e: e.get("decree_date") or "", reverse=True)
            total += len(entries)
            for entry in entries:
                if since_date and entry.get("decree_date"):
                    entry_date = parse_date(entry["decree_date"])
                    if entry_date and entry_date < since_date:
                        continue
                stub = self.stub_from_entry(entry)
                if self.state.is_known(stub["decision_id"]):
                    continue
                yielded += 1
                yield stub

        logger.info(f"ZG GVP discovery: {total} total entries, {yielded} new to scrape")

    # ---- fetch ----------------------------------------------------------

    def _fetch_detail(self, decree_id: str) -> dict:
        """Detail JSON for one decree ({} on any failure — never blocks the PDF)."""
        try:
            response = self.get(
                f"{DETAIL_URL}/{decree_id}",
                headers={"Origin": ORIGIN, "Accept": "application/json"},
                timeout=self.TIMEOUT,
            )
            data = response.json()
        except Exception as e:
            logger.debug(f"ZG GVP detail fetch failed for id={decree_id}: {e}")
            return {}
        detail = data.get("decree") if isinstance(data, dict) else None
        return detail if isinstance(detail, dict) else {}

    def fetch_decision(self, stub: dict) -> Decision | None:
        decree_id = stub["decree_id"]
        docket = stub["docket_number"]

        # === 1. Detail metadata (best effort) ===
        detail = self._fetch_detail(decree_id)
        if detail.get("retracted"):
            logger.warning(f"ZG GVP {docket} (id={decree_id}) is retracted upstream — skipped")
            return None

        # === 2. Download PDF ===
        pdf_endpoint = f"{PDF_URL}/{decree_id}"
        try:
            response = self.get(
                pdf_endpoint,
                headers={"Origin": ORIGIN},
                timeout=self.TIMEOUT,
            )
        except Exception as e:
            logger.warning(f"ZG GVP PDF download failed for {docket} (id={decree_id}): {e}")
            return None

        content_type = response.headers.get("Content-Type", "")
        if "pdf" not in content_type and len(response.content) < 100:
            logger.warning(
                f"ZG GVP unexpected response for {docket}: "
                f"Content-Type={content_type}, size={len(response.content)}"
            )
            return None

        # === 3. Extract text ===
        full_text = extract_pdf_text(response.content)
        if not full_text or len(full_text) < 50:
            logger.warning(
                f"ZG GVP PDF text extraction too short for {docket}: "
                f"{len(full_text or '')} chars"
            )
            if not full_text:
                full_text = f"[PDF text extraction failed for {docket}]"

        # === 4. Metadata ===
        institution = stub.get("institution_name", "")
        specific_court, chamber = parse_institution(institution)
        decree_date = parse_date(stub["decree_date"])
        if not decree_date:
            logger.warning(f"ZG GVP unparseable date for {docket}: {stub['decree_date']}")
            return None
        publication_date = parse_date(detail.get("publication_date") or "") or None

        # Court-authored headnote, verbatim (chronology; detail as fallback)
        regeste = stub.get("guidance_summary") or (detail.get("guidance_summary") or "").strip() or None

        # A yearbook page range: keep only this decision's entry (see
        # own_gvp_entry). An entry that starts or ends in a neighbour's PDF
        # keeps what its own PDF holds of it; scripts/repair_zg_gvp_entries.py
        # completes it from the volume's other PDFs in the shard.
        cut = own_gvp_entry(full_text, regeste, stub["decree_date"], docket)
        if cut:
            full_text = full_text[cut[0]:cut[1]].strip()

        language = detect_language(full_text) if len(full_text) > 100 else "de"

        # Title from the de-duplicated parts: "Obergericht, Justizkommission — JA 2000 7",
        # not the API's "Obergericht, Obergericht, Justizkommission — …".
        institution_label = ", ".join(institution_parts(institution))
        title = f"{institution_label} — {docket}" if institution_label else docket

        return Decision(
            decision_id=stub["decision_id"],
            court=specific_court,
            canton=CANTON,
            chamber=chamber,
            docket_number=docket or f"{EXTERNAL_ID_PREFIX}{decree_id}",
            decision_date=decree_date,
            publication_date=publication_date,
            language=language,
            title=title,
            regeste=regeste,
            full_text=full_text,
            source_url=SOURCE_URL_TEMPLATE.format(decree_id=decree_id),
            pdf_url=pdf_endpoint,
            decision_type="Leitentscheid" if stub.get("guiding_decree") else None,
            cited_decisions=extract_citations(full_text) if len(full_text) > 200 else [],
            external_id=f"{EXTERNAL_ID_PREFIX}{decree_id}",
        )
