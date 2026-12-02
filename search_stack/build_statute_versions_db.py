#!/usr/bin/env python3
"""
Build statute_versions.db: dated texts of federal acts, article by article.

A sidecar beside statutes.db (whose schema is untouched). It holds:

  * tier ``fedlex_xml``: every dated Fedlex consolidation that has an Akoma
    Ntoso XML file (about 12,300 German editions, plus French and Italian),
    parsed with the parser the statutes.db build uses. Verbatim.
  * tier ``bs_1948``: the Bereinigte Sammlung (BS / RS / CS), the federal law
    as it stood on 1 January 1948, from the Federal Archives' open-data Akoma
    Ntoso 2.0 files (opendata.swiss dataset
    ``official-compilation-of-federal-legislation-bs-as-1947-2018``). The text
    was generated from scans: it is OCR and flagged as such. An act is tied to
    its Fedlex work only when the act's date and title agree (see
    ``match_bs_to_works``); the edition then stands for the Fedlex
    consolidation that applied on 1 January 1948.

Fedlex lists every dated consolidation of a work, including the many before
2000 that have no file. All of them go into ``consolidation_dates`` so the read
side can tell how long a text applied: an edition's text holds from its
``date_applicability`` until the next dated consolidation of the same work.

Article texts are stored once (``texts``, keyed by SHA-1); most articles do
not change between editions.

Usage:
    python -m search_stack.build_statute_versions_db \\
        --output output/statute_versions.db --cache-dir <volume>/statute_versions_cache \\
        [--bs-dir <BAR dump root>] [--sr 210 --sr 220] [--offline] [--workers 4]

``--cache-dir`` keeps the Fedlex listing (listing.json) and every downloaded
XML file (gzip, never re-fetched: a dated consolidation does not change).
``--offline`` builds from the cache alone. The build writes ``<output>.tmp``
and swaps it in with os.replace, keeping ``<output>.prev``; it refuses to
replace a DB whose edition count would shrink by more than 2 % unless
``--allow-shrink``.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime as _dt
import gzip
import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from search_stack.build_statutes_db import extract_text, parse_root  # noqa: E402

log = logging.getLogger("build_statute_versions")

SPARQL_ENDPOINT = "https://fedlex.data.admin.ch/sparqlendpoint"
USER_AGENT = "OpenCaseLaw/1.0 (+https://opencaselaw.ch)"
JOLUX = "http://data.legilux.public.lu/resource/ontology/jolux#"
XML_FORMAT = "https://fedlex.data.admin.ch/vocabulary/user-format/xml"
LANG_URIS = {
    "de": "http://publications.europa.eu/resource/authority/language/DEU",
    "fr": "http://publications.europa.eu/resource/authority/language/FRA",
    "it": "http://publications.europa.eu/resource/authority/language/ITA",
}
LANG_OF_URI = {v: k for k, v in LANG_URIS.items()}
BS_STAND = "1948-01-01"
# BAR file prefixes of the Bereinigte Sammlung, per language.
BS_PREFIX = {"BS": "de", "RS": "fr", "CS": "it"}
_BS_FILE_RE = re.compile(r"^(?P<src>BS|RS|CS)_1947_(?P<chap>\d+)_(?P<n>\d+)\.xml$")
SCHEMA_VERSION = "1"

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE works (
    work_uri TEXT PRIMARY KEY,
    sr TEXT,                 -- historicalLegalId, else the taxonomy notation
    date_document TEXT,
    eif TEXT,
    nlif TEXT,
    in_force_status TEXT
);
CREATE TABLE work_srs (work_uri TEXT, sr TEXT, PRIMARY KEY (work_uri, sr));
CREATE TABLE work_titles (
    work_uri TEXT, lang TEXT, title TEXT, abbr TEXT,
    PRIMARY KEY (work_uri, lang)
);
CREATE TABLE consolidation_dates (
    work_uri TEXT, date_applicability TEXT,
    PRIMARY KEY (work_uri, date_applicability)
);
CREATE TABLE texts (text_id INTEGER PRIMARY KEY, sha1 TEXT UNIQUE NOT NULL, body TEXT NOT NULL);
CREATE TABLE editions (
    edition_id INTEGER PRIMARY KEY,
    tier TEXT NOT NULL,                -- fedlex_xml | bs_1948
    verbatim TEXT NOT NULL,            -- verbatim | ocr
    work_uri TEXT,                     -- NULL for a BS act not tied to a Fedlex work
    sr TEXT,
    lang TEXT NOT NULL,
    date_applicability TEXT,           -- the Fedlex consolidation this text realises
    stand_date TEXT,                   -- the date the source states its text for
    consolidation_uri TEXT,
    source_url TEXT,                   -- public page of the edition
    file_url TEXT,                     -- the file the text was parsed from
    file_sha256 TEXT,
    bar_file TEXT,                     -- BS: the BAR open-data file name
    bar_volume TEXT,                   -- BS: <publication vol=...> as the file gives it
    first_page INTEGER,                -- BS: ch:actFirstPageNumber
    last_page INTEGER,                 -- BS: ch:actLastPageNumber
    source_title TEXT,                 -- the title the source file itself carries
    body_text_id INTEGER,              -- BS: the act's whole body text (also for acts with no articles)
    article_count INTEGER NOT NULL
);
CREATE UNIQUE INDEX editions_key ON editions (tier, lang, COALESCE(work_uri, bar_file), date_applicability);
CREATE INDEX editions_sr ON editions (sr, lang, date_applicability);
CREATE INDEX editions_work ON editions (work_uri, lang, date_applicability);
CREATE TABLE edition_articles (
    edition_id INTEGER NOT NULL,
    ord INTEGER NOT NULL,
    article_num TEXT NOT NULL,
    section TEXT NOT NULL,
    section_heading TEXT,
    heading TEXT,
    text_id INTEGER NOT NULL,
    footnote_id INTEGER,
    eid TEXT,
    PRIMARY KEY (edition_id, ord)
);
CREATE INDEX edition_articles_num ON edition_articles (article_num, edition_id);
CREATE VIEW statute_versions AS
    SELECT e.sr, e.work_uri AS work, e.date_applicability, e.lang, e.tier, e.verbatim,
           a.section, a.article_num AS article, t.body AS text
    FROM edition_articles a
    JOIN editions e ON e.edition_id = a.edition_id
    JOIN texts t ON t.text_id = a.text_id;
"""


# ── Fedlex listing ──────────────────────────────────────────────────────────

def sparql(query: str, session=None, retries: int = 3) -> list[dict]:
    import requests
    s = session or requests
    for attempt in range(retries):
        try:
            r = s.post(SPARQL_ENDPOINT, data={"query": query},
                       headers={"Accept": "application/sparql-results+json",
                                "User-Agent": USER_AGENT}, timeout=600)
            r.raise_for_status()
            return [{k: v["value"] for k, v in b.items()}
                    for b in r.json()["results"]["bindings"]]
        except Exception as e:  # pragma: no cover - network
            if attempt == retries - 1:
                raise
            log.warning("SPARQL retry %d after %s", attempt + 1, e)
            time.sleep(5 * (attempt + 1))
    return []


def collect_listing(srs: set[str] | None = None, sparql_fn=sparql) -> dict:
    """Everything the build needs from Fedlex, as plain JSON.

    works: SR, dates and status of every ConsolidationAbstract (the SR is the
    UNION of historicalLegalId and the taxonomy notation, as str());
    titles: per work and language; dates: every dated consolidation;
    xml: every consolidation with an XML file in de/fr/it.
    """
    pre = f"PREFIX jolux: <{JOLUX}>\nPREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n"
    works: dict[str, dict] = {}
    for r in sparql_fn(pre + """
    SELECT DISTINCT ?w ?dd ?eif ?nlif ?status WHERE {
      ?w a jolux:ConsolidationAbstract .
      OPTIONAL { ?w jolux:dateDocument ?dd }
      OPTIONAL { ?w jolux:dateEntryInForce ?eif }
      OPTIONAL { ?w jolux:dateNoLongerInForce ?nlif }
      OPTIONAL { ?w jolux:inForceStatus ?status }
    }"""):
        w = works.setdefault(r["w"], {"srs": []})
        for k in ("dd", "eif", "nlif", "status"):
            if r.get(k) and not w.get(k):
                w[k] = r[k][:10] if k != "status" else r[k]
    hist: dict[str, set] = collections.defaultdict(set)
    for r in sparql_fn(pre + """
    SELECT DISTINCT ?w ?sr ?kind WHERE {
      ?w a jolux:ConsolidationAbstract .
      { ?w jolux:historicalLegalId ?sr0 . BIND(str(?sr0) AS ?sr) BIND("h" AS ?kind) } UNION
      { ?w jolux:classifiedByTaxonomyEntry ?t . ?t skos:notation ?n0 . BIND(str(?n0) AS ?sr) BIND("t" AS ?kind) }
    }"""):
        if r["w"] in works and r.get("sr"):
            hist[(r["w"], r["kind"])].add(r["sr"].strip())
    for uri, w in works.items():
        h = sorted(hist.get((uri, "h"), ()))
        t = sorted(hist.get((uri, "t"), ()))
        w["srs"] = sorted(set(h) | set(t))
        w["sr"] = (h or t or [None])[0]
    titles: dict[str, dict] = collections.defaultdict(dict)
    for r in sparql_fn(pre + """
    SELECT DISTINCT ?w ?lang ?title ?abbr WHERE {
      ?w a jolux:ConsolidationAbstract ; jolux:isRealizedBy ?e .
      ?e jolux:language ?lang .
      OPTIONAL { ?e jolux:title ?title }
      OPTIONAL { ?e jolux:titleShort ?abbr }
    }"""):
        lang = LANG_OF_URI.get(r.get("lang"))
        if lang and r["w"] in works:
            cur = titles[r["w"]].setdefault(lang, {})
            for k in ("title", "abbr"):
                if r.get(k) and not cur.get(k):
                    cur[k] = r[k]
    dates: dict[str, set] = collections.defaultdict(set)
    for r in sparql_fn(pre + """
    SELECT DISTINCT ?w ?d WHERE {
      ?w a jolux:ConsolidationAbstract . ?c jolux:isMemberOf ?w ; jolux:dateApplicability ?d .
    }"""):
        if r["w"] in works:
            dates[r["w"]].add(r["d"][:10])
    xml_rows = sparql_fn(pre + f"""
    SELECT DISTINCT ?c ?d ?w ?lang ?url WHERE {{
      ?w a jolux:ConsolidationAbstract .
      ?c jolux:isMemberOf ?w ; jolux:dateApplicability ?d ;
         jolux:isRealizedBy ?e . ?e jolux:language ?lang .
      ?e jolux:isEmbodiedBy ?m . ?m jolux:userFormat <{XML_FORMAT}> ; jolux:isExemplifiedBy ?url .
    }}""")
    xml: list[dict] = []
    seen = set()
    for r in xml_rows:
        lang = LANG_OF_URI.get(r.get("lang"))
        if not lang or r["w"] not in works:
            continue
        key = (r["c"], lang)
        if key in seen:
            # Two files for one edition and language: keep the first by URL
            # order so the choice is stable; logged so it is visible.
            log.info("second XML file for %s %s ignored: %s", r["c"], lang, r["url"])
            continue
        seen.add(key)
        xml.append({"consolidation": r["c"], "date": r["d"][:10], "work": r["w"],
                    "lang": lang, "url": r["url"]})
    if srs:
        keep = {u for u, w in works.items() if set(w["srs"]) & srs}
        works = {u: w for u, w in works.items() if u in keep}
        xml = [x for x in xml if x["work"] in keep]
    return {
        "collected_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "works": works,
        "titles": {u: t for u, t in titles.items() if u in works},
        "dates": {u: sorted(d) for u, d in dates.items() if u in works},
        "xml": sorted(xml, key=lambda x: (x["work"], x["date"], x["lang"])),
    }


def cache_path(cache_dir: Path, url: str) -> Path:
    h = hashlib.sha1(url.encode()).hexdigest()
    return cache_dir / "xml" / h[:2] / f"{h}.xml.gz"


def fetch_missing(listing: dict, cache_dir: Path, workers: int = 4, get_fn=None) -> dict:
    """Download every listed XML file not yet in the cache. Returns counts."""
    import requests
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    get = get_fn or (lambda url: session.get(url, timeout=120))
    todo = [x for x in listing["xml"] if not cache_path(cache_dir, x["url"]).exists()]
    stats = collections.Counter(listed=len(listing["xml"]), to_fetch=len(todo))

    def one(x):
        for attempt in range(3):
            try:
                r = get(x["url"])
                if r.status_code == 200 and r.content:
                    p = cache_path(cache_dir, x["url"])
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_suffix(".tmp")
                    with gzip.open(tmp, "wb") as fh:
                        fh.write(r.content)
                    os.replace(tmp, p)
                    return "fetched"
                if r.status_code == 404:
                    return "missing_404"
            except Exception as e:  # pragma: no cover - network
                log.warning("fetch %s: %s", x["url"], e)
            time.sleep(2 * (attempt + 1))
        return "failed"

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i, outcome in enumerate(ex.map(one, todo), 1):
            stats[outcome] += 1
            if i % 500 == 0:
                log.info("fetched %d / %d", i, len(todo))
    return dict(stats)


# ── Bereinigte Sammlung (BAR open data, AKN 2.0) ────────────────────────────

def strip_namespaces(root):
    """Drop namespaces in place so parse_root's non-namespaced fallback reads
    AKN 2.0 (the parser is written for AKN 3.0)."""
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith("{"):
            el.tag = el.tag.split("}", 1)[1]
        for k in list(el.attrib):
            if k.startswith("{"):
                el.attrib[k.split("}", 1)[1]] = el.attrib.pop(k)
    return root


def read_bs_file(path: Path) -> dict | None:
    """Metadata and articles of one BAR BS/RS/CS file, or None if unparseable."""
    m = _BS_FILE_RE.match(path.name)
    if not m:
        return None
    try:
        root = strip_namespaces(ET.parse(path).getroot())
    except ET.ParseError as e:
        log.warning("BS parse error %s: %s", path.name, e)
        return None
    pub = root.find(".//publication")
    title_el = root.find(".//docTitle")
    first = root.find(".//actFirstPageNumber")
    last = root.find(".//actLastPageNumber")

    def _int(el):
        try:
            return int(el.get("value"))
        except (AttributeError, TypeError, ValueError):
            return None

    articles = parse_root(root, source=path.name)
    for a in articles:
        a.pop("xml", None)
    repair_ocr_article_numbers(articles)
    repair_duplicated_numbers(articles)
    articles = split_merged_articles(articles)
    assign_restart_sections(articles)
    body = root.find(".//body")
    body_text = extract_text(body) if body is not None else ""
    return {
        "file": path.name,
        "lang": BS_PREFIX[m["src"]],
        "chapter": m["chap"],
        "n": m["n"],
        "date": (pub.get("date") if pub is not None else None),
        "vol": (pub.get("vol") if pub is not None else None),
        "title": " ".join("".join(title_el.itertext()).split()) if title_el is not None else "",
        "first_page": _int(first),
        "last_page": _int(last),
        "articles": articles,
        "body_text": body_text,
    }


_MERGED_HEADER_RE = re.compile(
    r"(?<=[.;:])\s+Art\.\s?(\d+)((?:" + "|".join(
        ("duodecies", "undecies", "decies", "novies", "octies", "septies", "sexies",
         "quinquies", "quater", "ter", "bis")) + r"|[a-z])?)\s+(?=\d\s|[A-ZÄÖÜÉÈ])")


def _one_digit_apart(a: int, b: int) -> bool:
    x, y = str(a), str(b)
    return len(x) == len(y) and sum(1 for i, j in zip(x, y) if i != j) == 1


def repair_duplicated_numbers(articles: list[dict]) -> None:
    """Undo an OCR misread that duplicates a neighbour's number.

    OR in the BS reads "Art. 64, 66, 66, 67": the first 66 is Art. 65. A
    plain number that equals the next one while the previous is two below
    becomes the missing one (and the mirror case: equal to the previous,
    next two above), only if the two numbers differ in one digit. A gap
    without a duplicate (a repealed article left out) is never touched.
    The original is kept in `num_ocr`.
    """
    plain = [int(a["article_num"]) if a["article_num"].isdigit() else None for a in articles]
    for i, n in enumerate(plain):
        if n is None or i == 0 or i + 1 >= len(plain):
            continue
        prev, nxt = plain[i - 1], plain[i + 1]
        fix = None
        if nxt == n and prev == n - 2 and _one_digit_apart(n, n - 1):
            fix = n - 1
        elif prev == n and nxt == n + 2 and _one_digit_apart(n, n + 1):
            fix = n + 1
        if fix is not None:
            articles[i]["num_ocr"] = articles[i]["article_num"]
            articles[i]["article_num"] = str(fix)
            plain[i] = fix


def split_merged_articles(articles: list[dict]) -> list[dict]:
    """Split BS articles into which the OCR conversion ran the next article.

    0.04 % of German BS articles carry the following article's header
    inline ("... im Tagebuch abgegeben werden. Art. 965 1 Grundbuchliche
    ..."). A split is made only at a sentence end, before "Art. K" with K
    one to three above the article's own number, followed by a paragraph
    number or a capital. If the file already has an Art. K, the tail is
    dropped from the merged article and not added twice.
    """
    present = {a["article_num"] for a in articles}
    out: list[dict] = []
    for a in articles:
        cur = a
        while True:
            m0 = re.match(r"\d+", cur["article_num"])
            if not m0 or not cur.get("text"):
                break
            k = int(m0.group(0))
            hit = None
            for m in _MERGED_HEADER_RE.finditer(cur["text"]):
                if k < int(m.group(1)) <= k + 3:
                    hit = m
                    break
            if not hit:
                break
            num = hit.group(1) + (hit.group(2) or "")
            head, tail = cur["text"][:hit.start()].rstrip(), cur["text"][hit.end():].strip()
            out.append(dict(cur, text=head, split_from_merged=True))
            if num in present:
                cur = None
                break
            present.add(num)
            cur = {**a, "article_num": num, "heading": None, "text": tail, "footnote": None,
                   "eid": "", "split_from_merged": True}
        if cur is not None:
            out.append(cur)
    return out


def assign_restart_sections(articles: list[dict]) -> None:
    """Give the articles after each restart of the numbering their own section.

    The BAR files carry no eIds, so parse_root files every article under
    section ''. The final and transitional titles restart at Art. 1 (ZGB
    Schlusstitel, OR Schluss- und Übergangsbestimmungen), and without a
    section they would shadow the main body's Art. 1, 2, ... A restart is a
    drop to Art. 1–3 after Art. 10 or later that the next numbered article
    continues (one to three above it) or that ends the file, so one misread number ("2l8ter" read
    as 2 between Art. 218bis and 219) is not a restart; everything from a
    restart on is 'restart_<k>'. The main body keeps ''.
    """
    nums = []
    for a in articles:
        m = re.match(r"\d+", a["article_num"])
        nums.append(int(m.group(0)) if m else None)
    k = 0
    prev = 0
    for i, a in enumerate(articles):
        n = nums[i]
        if n is not None and n <= 3 and prev >= 10:
            nxt = next((x for x in nums[i + 1:] if x is not None), None)
            if nxt is None or n < nxt <= n + 3:
                k += 1
        if n is not None:
            prev = n
        if k:
            a["section"] = f"restart_{k}"


_OCR_DIGIT_FIXES = ((re.compile(r"(?<=\d)[lI]|[lI](?=\d)"), "1"),
                    (re.compile(r"(?<=\d)O|O(?=\d)"), "0"))


# Whole-number words. parse_root strips a leading "Art" from <num>, which
# cuts "Article premier" to "icle premier" (1,593 French BS articles on the
# 2 Dec 2026 build: Art. 1 of nearly every French act was unreachable as "1")
# and "Article unique" / "Articolo unico" to their tails. A lone "l" is the
# OCR's "1" (47 Italian articles); a lone "I" is left alone: Roman section
# numbers (I, II, ...) are real.
_WHOLE_NUM_FIXES = {
    "icle premier": "1", "article premier": "1", "premier": "1", "l": "1",
    "icle unique": "Article unique", "icolo unico": "Articolo unico",
}


def repair_ocr_article_numbers(articles: list[dict]) -> None:
    """'2l8ter' -> '218ter', '1O' -> '10': a letter l/I/O touching a digit in
    an article number is the OCR's misread digit. 'icle premier' -> '1' (see
    _WHOLE_NUM_FIXES). Numbers only, never text."""
    for a in articles:
        num = a["article_num"]
        fixed = _WHOLE_NUM_FIXES.get(num.strip().lower())
        if fixed is not None:
            if fixed != num:
                a.setdefault("num_ocr", num)
            a["article_num"] = fixed
            continue
        for rx, rep in _OCR_DIGIT_FIXES:
            num = rx.sub(rep, num)
        a["article_num"] = num


_TOKEN_RE = re.compile(r"[a-zäöüßàâçéèêëîïôûùüÿœ]{4,}")


def _tokens(s: str) -> set[str]:
    return set(_TOKEN_RE.findall((s or "").lower()))


def _title_overlap(bs_title: str, fedlex_title: str) -> float:
    """Share of the BS title's words found in the Fedlex title.

    The OCR splits words ("BUNDE SVERFAS SUNG"), so a word counts as found
    when it occurs anywhere in the Fedlex title with spaces and punctuation
    removed. Words of four letters or more only.
    """
    tb = _tokens(bs_title)
    if not tb:
        return 0.0
    flat = re.sub(r"[^a-zäöüßàâçéèêëîïôûùüÿœ]", "", (fedlex_title or "").lower())
    return sum(1 for t in tb if t in flat) / len(tb)


def match_bs_to_works(bs_de: list[dict], listing: dict, *, min_overlap: float = 0.5,
                      min_margin: float = 0.2) -> dict[str, str]:
    """German BS file name -> Fedlex work URI, only where certain.

    A candidate work has the act's dateDocument, was in force on 1 Jan 1948
    (entered by then, not ended before), and its German title shares at least
    half the BS title's words; with several candidates the best must lead the
    next by ``min_margin``. Everything else stays unmatched.
    """
    by_date: dict[str, list[str]] = collections.defaultdict(list)
    for uri, w in listing["works"].items():
        if not w.get("dd"):
            continue
        if w.get("eif") and w["eif"] > BS_STAND:
            continue
        if w.get("nlif") and w["nlif"] <= BS_STAND:
            continue
        by_date[w["dd"]].append(uri)
    out: dict[str, str] = {}
    for f in bs_de:
        cands = by_date.get(f.get("date") or "", [])
        if not cands or not _tokens(f.get("title", "")):
            continue
        scored = sorted(
            ((_title_overlap(f["title"], listing["titles"].get(u, {}).get("de", {}).get("title", "")), u)
             for u in cands), reverse=True)
        best, uri = scored[0]
        runner = scored[1][0] if len(scored) > 1 else 0.0
        if best >= min_overlap and best - runner >= min_margin:
            out[f["file"]] = uri
    # Treaties are printed twice in the BS: the text in one volume, a
    # title-only reference in another. When several files claim one work the
    # one with the longest body keeps it, if it is at least twice as long as
    # the next; otherwise none does.
    by_work: dict[str, list[str]] = collections.defaultdict(list)
    for name, uri in out.items():
        by_work[uri].append(name)
    size = {f["file"]: len(f.get("body_text") or "") for f in bs_de}
    for uri, names in by_work.items():
        if len(names) < 2:
            continue
        names.sort(key=lambda n: size.get(n, 0), reverse=True)
        keep = names[0] if size.get(names[0], 0) >= 2 * size.get(names[1], 0) else None
        for n in names:
            if n != keep:
                del out[n]
    return out


def consolidation_on(dates: list[str], day: str) -> str | None:
    """Latest dated consolidation on or before ``day`` (sorted ISO list)."""
    best = None
    for d in dates:
        if d <= day:
            best = d
        else:
            break
    return best


# ── Build ────────────────────────────────────────────────────────────────────

class _Texts:
    def __init__(self, conn):
        self.conn = conn
        self.ids: dict[str, int] = {}

    def id(self, body: str | None) -> int | None:
        if body is None:
            return None
        sha = hashlib.sha1(body.encode("utf-8")).hexdigest()
        tid = self.ids.get(sha)
        if tid is None:
            cur = self.conn.execute("INSERT INTO texts (sha1, body) VALUES (?, ?)", (sha, body))
            tid = self.ids[sha] = cur.lastrowid
        return tid


def _insert_edition(conn, texts: _Texts, row: dict, articles: list[dict]) -> int:
    cols = ["tier", "verbatim", "work_uri", "sr", "lang", "date_applicability", "stand_date",
            "consolidation_uri", "source_url", "file_url", "file_sha256", "bar_file",
            "bar_volume", "first_page", "last_page", "source_title", "body_text_id"]
    vals = [row.get(c) for c in cols] + [len(articles)]
    cur = conn.execute(
        f"INSERT INTO editions ({', '.join(cols)}, article_count) VALUES ({', '.join('?' * (len(cols) + 1))})",
        vals)
    eid = cur.lastrowid
    conn.executemany(
        "INSERT INTO edition_articles (edition_id, ord, article_num, section, section_heading, "
        "heading, text_id, footnote_id, eid) VALUES (?,?,?,?,?,?,?,?,?)",
        [(eid, i, a["article_num"], a.get("section") or "", a.get("section_heading"),
          a.get("heading"), texts.id(a.get("text") or ""), texts.id(a.get("footnote")),
          a.get("eid") or None)
         for i, a in enumerate(articles)])
    return eid


def snapshot_page_url(consolidation_uri: str, lang: str) -> str:
    return consolidation_uri.replace("fedlex.data.admin.ch", "www.fedlex.admin.ch").rstrip("/") + "/" + lang


def build(listing: dict, cache_dir: Path | None, output: Path, *, bs_dir: Path | None = None,
          allow_shrink: bool = False) -> dict:
    stats: collections.Counter = collections.Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    conn.executescript(SCHEMA)
    texts = _Texts(conn)
    works = listing["works"]
    conn.executemany(
        "INSERT INTO works VALUES (?,?,?,?,?,?)",
        [(u, w.get("sr"), w.get("dd"), w.get("eif"), w.get("nlif"), w.get("status"))
         for u, w in works.items()])
    conn.executemany("INSERT INTO work_srs VALUES (?,?)",
                     [(u, sr) for u, w in works.items() for sr in w.get("srs", [])])
    conn.executemany("INSERT INTO work_titles VALUES (?,?,?,?)",
                     [(u, lang, t.get("title"), t.get("abbr"))
                      for u, by in listing["titles"].items() for lang, t in by.items()])
    conn.executemany("INSERT INTO consolidation_dates VALUES (?,?)",
                     [(u, d) for u, ds in listing["dates"].items() for d in ds])

    # Tier 1: Fedlex XML editions.
    for x in listing["xml"]:
        p = cache_path(cache_dir, x["url"]) if cache_dir else None
        if not p or not p.exists():
            stats["xml_not_cached"] += 1
            continue
        raw = gzip.open(p, "rb").read()
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as e:
            stats["xml_parse_error"] += 1
            log.warning("parse error %s: %s", x["url"], e)
            continue
        arts = parse_root(root, stats, source=x["url"])
        for a in arts:
            a.pop("xml", None)
        if not arts:
            stats["xml_no_articles"] += 1
        w = works[x["work"]]
        _insert_edition(conn, texts, {
            "tier": "fedlex_xml", "verbatim": "verbatim", "work_uri": x["work"],
            "sr": w.get("sr"), "lang": x["lang"], "date_applicability": x["date"],
            "stand_date": x["date"], "consolidation_uri": x["consolidation"],
            "source_url": snapshot_page_url(x["consolidation"], x["lang"]),
            "file_url": x["url"], "file_sha256": hashlib.sha256(raw).hexdigest(),
        }, arts)
        stats["xml_editions"] += 1

    # Tier 2: Bereinigte Sammlung 1948.
    if bs_dir:
        files = sorted(p for p in Path(bs_dir).rglob("*.xml") if _BS_FILE_RE.match(p.name))
        parsed = [r for r in (read_bs_file(p) for p in files) if r]
        de = [r for r in parsed if r["lang"] == "de"]
        matched = match_bs_to_works(de, listing)
        de_by_key = {(r["chapter"], r["n"]): r for r in de}
        stats["bs_files"] = len(parsed)
        stats["bs_de_matched"] = len(matched)
        for r in parsed:
            de_twin = de_by_key.get((r["chapter"], r["n"]))
            work = None
            if de_twin and de_twin["file"] in matched and de_twin.get("date") == r.get("date"):
                work = matched[de_twin["file"]]
            if not r["articles"]:
                stats["bs_no_articles"] += 1
            date_app = (consolidation_on(listing["dates"].get(work, []), BS_STAND) if work else None)
            _insert_edition(conn, texts, {
                "tier": "bs_1948", "verbatim": "ocr", "work_uri": work,
                "sr": works[work].get("sr") if work else None, "lang": r["lang"],
                "date_applicability": date_app or BS_STAND, "stand_date": BS_STAND,
                "bar_file": r["file"], "bar_volume": r["vol"], "first_page": r["first_page"],
                "last_page": r["last_page"], "source_title": r["title"],
                "body_text_id": texts.id(r["body_text"] or None),
            }, r["articles"])
            stats["bs_editions"] += 1
            stats["bs_editions_tied" if work else "bs_editions_untied"] += 1

    n_editions = conn.execute("SELECT COUNT(*) FROM editions").fetchone()[0]
    meta = {
        "schema_version": SCHEMA_VERSION,
        "built_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "listing_collected_at": listing.get("collected_at"),
        "bs_stand": BS_STAND,
        "stats": json.dumps(dict(stats), sort_keys=True),
    }
    conn.executemany("INSERT INTO meta VALUES (?,?)", list(meta.items()))
    conn.commit()
    conn.execute("ANALYZE")
    conn.commit()
    conn.close()

    if output.exists() and not allow_shrink:
        old = sqlite3.connect(f"file:{output}?mode=ro", uri=True)
        try:
            old_n = old.execute("SELECT COUNT(*) FROM editions").fetchone()[0]
        except sqlite3.Error:
            old_n = 0
        old.close()
        if old_n and n_editions < old_n * 0.98:
            tmp.unlink()
            raise SystemExit(f"refusing swap: {n_editions} editions < 98% of {old_n} "
                             f"(pass --allow-shrink if intended)")
    if output.exists():
        os.replace(output, output.with_name(output.name + ".prev"))
    os.replace(tmp, output)
    stats["editions"] = n_editions
    return dict(stats)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--output", type=Path, default=Path("output/statute_versions.db"))
    ap.add_argument("--cache-dir", type=Path, required=True)
    ap.add_argument("--bs-dir", type=Path)
    ap.add_argument("--sr", action="append", help="restrict to these SR numbers (repeatable)")
    ap.add_argument("--offline", action="store_true", help="build from the cache only")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--allow-shrink", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S")
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    listing_path = args.cache_dir / "listing.json"
    if args.offline:
        listing = json.loads(listing_path.read_text(encoding="utf-8"))
    else:
        listing = collect_listing(set(args.sr) if args.sr else None)
        tmp = listing_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(listing, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, listing_path)
        log.info("listing: %d works, %d XML files", len(listing["works"]), len(listing["xml"]))
        log.info("fetch: %s", fetch_missing(listing, args.cache_dir, args.workers))
    stats = build(listing, args.cache_dir, args.output, bs_dir=args.bs_dir,
                  allow_shrink=args.allow_shrink)
    log.info("built %s: %s", args.output, json.dumps(stats, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
