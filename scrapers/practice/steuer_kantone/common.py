"""
Shared base for the cantonal tax-practice sources (Steuerbücher).
=================================================================

One source key per canton (``steuer_zh``, ``steuer_be``, …), one JSONL file
each, so a canton whose site changes fails on its own line of the practice
health report instead of hiding inside a 26-canton aggregate. Every row is
filed under the canton code as its issuing_authority, so ``search_practice
canton=ZH`` returns the Zürcher Steuerbuch beside the canton's other practice.

Identity: ``doc_number`` is the handbook's own number for an entry ("ZStB Nr.
17.1", "StB 31 Nr. 1", "LU StB Bd. 1 Weisungen StG § 25 Nr. 1") and is stable
across editions, so search_practice collapses editions to the newest.
``doc_id`` = source key + doc_number + language. Entries are edited in place
at stable URLs; ``revision`` (the PDF URL plus the printed date, or the hash
of an HTML page's text) re-fetches an entry when the canton re-issues it, and
build_practice_db upserts the new edition over the old one.

Statute references the entry itself names in its number or title ("§ 25
StG", "Art. 33 DBG") go into ``topics``, which is full-text indexed.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Iterable, Iterator
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString

from ..base import PracticeScraper, first_date_iso, sha256_hex, slugify

logger = logging.getLogger(__name__)

# Hosts that refuse the production server's IP range and go through the
# reverse-SOCKS tunnel when the variable is set (see opencaselaw-practice.service).
TUNNEL_ENV = {
    "be.ch": "BE_PROXY",
    "ne.ch": "NE_PROXY",
    "jura.ch": "JU_PROXY",
    "ti.ch": "TI_PROXY",
    "gl.ch": "GL_PROXY",
}

# "§ 25 StG", "§§ 25 und 26 StG", "Art. 33 DBG", "art. 16 LI", "Art. 7 Abs. 1 StHG".
_LAW = r"(StG|DBG|StHG|LI|LIFD|LHID|LT|LIFD|LICD|LIPP|LCdir|LTrib|StV|StGV|VStG|MWSTG|ESchG|ErbStG|GStG)"
_REF_RX = (
    re.compile(r"§§?\s*(\d+[a-z]?(?:\s*(?:Abs\.|lit\.|Ziff\.)\s*[\w.]+)*)\s+" + _LAW + r"\b"),
    re.compile(r"\b(?:Art\.|art\.|Artikel|article|articolo)\s*(\d+[a-z]?(?:\s*(?:Abs\.|al\.|cpv\.|lit\.|let\.|Ziff\.|ch\.)\s*[\w.]+)*)\s+"
               + _LAW + r"\b"),
)


def clean(text: str | None) -> str:
    return " ".join((text or "").split())


def article_refs(*texts: str) -> list[str]:
    """Statute references named in an entry's number or title, normalised to
    "§ 25 StG" / "Art. 33 DBG", in order, without repeats."""
    out: list[str] = []
    for text in texts:
        text = clean(text)
        for rx in _REF_RX:
            for m in rx.finditer(text):
                num = clean(m.group(1))
                ref = (f"§ {num} {m.group(2)}" if rx is _REF_RX[0]
                       else f"Art. {num} {m.group(2)}")
                if ref not in out:
                    out.append(ref)
    return out


def html_text(node) -> str:
    """Visible text of a BeautifulSoup node, one line per block (see
    rich_text), blank lines and repeated whitespace dropped. The node is
    modified (scripts, navigation and forms removed)."""
    for tag in node.find_all(["script", "style", "noscript", "nav", "button", "svg", "form"]):
        tag.decompose()
    return rich_text(str(node))


def _table_text(html: str) -> str:
    soup = soup_of(html)
    rows = []
    for tr in soup.find_all("tr"):
        cells = [clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
        # Empty cells stay (as ""), so a figure keeps its column.
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows) if rows else clean(soup.get_text(" "))


_BLOCK_TAGS = ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "dt", "dd")


def rich_text(html: str) -> str:
    """Text of a rich-text fragment in reading order: one line per
    paragraph, heading or list item, inline markup (<strong>, <a>, <em>)
    kept inside its line with the source's own spacing; a table one line
    per row, cells joined by " | "."""
    soup = soup_of(html)
    for tag in soup.find_all(["script", "style", "noscript", "button", "svg"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    lines: list[str] = []

    def emit(text: str) -> None:
        for part in text.split("\n"):
            if clean(part):
                lines.append(clean(part))

    def walk(node) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                if not isinstance(child, Comment):
                    emit(str(child))
            elif child.name == "table":
                emit(_table_text(str(child)))
            elif child.find(_BLOCK_TAGS + ("table", "div")):
                walk(child)
            else:
                emit(child.get_text())

    walk(soup)
    return "\n".join(lines)


def soup_of(content: bytes | str) -> BeautifulSoup:
    return BeautifulSoup(content, "html.parser")


def id_slug(text: str) -> str:
    """slugify() cuts at 80 characters, so two long titles that differ only
    at the end would share an id (and discover_documents would drop the
    second). Past 80, keep the first 60 and add a hash of the whole text."""
    full = re.sub(r"[^A-Za-z0-9]+", "_", text.strip().lower()).strip("_")
    if len(full) <= 80:
        return full
    return f"{full[:60].rstrip('_')}_{sha256_hex(text)[:8]}"


class SteuerKantonScraper(PracticeScraper):
    """Base for one canton's tax-practice source. Subclasses set CANTON,
    ISSUER and implement discover_documents() with make_stub()."""

    CANTON: str = ""
    ISSUER: str = ""                   # e.g. "Kantonales Steueramt Zürich"
    HANDBOOK: str = ""                 # e.g. "Zürcher Steuerbuch"
    DEFAULT_DOC_TYPE = "weisung"
    REVISION_FIELD = "revision"
    # Entries are re-issued under a stable file name: a cache hit would
    # re-index the old text.
    CACHE_PDFS = False
    OCR_SCANS = True
    NO_TEXT_LAYER_BODY = "[Textlayer fehlt: gescanntes PDF]"
    REQUEST_DELAY = 1.0

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if cls.CANTON:
            cls.SOURCE_KEY = f"steuer_{cls.CANTON.lower()}"
            cls.ISSUING_AUTHORITY = cls.CANTON

    # ── HTTP: tunnel for hosts that block the server ──
    def get(self, url: str, **kw):
        host = urlsplit(url).hostname or ""
        for domain, var in TUNNEL_ENV.items():
            if host == domain or host.endswith("." + domain):
                proxy = os.environ.get(var, "")
                if proxy:
                    kw.setdefault("proxies", {"http": proxy, "https": proxy})
                break
        return super().get(url, **kw)

    def get_ok(self, url: str, **kw):
        r = self.get(url, **kw)
        r.raise_for_status()
        return r

    # ── record shape ──
    def make_stub(self, *, title: str, doc_number: str, url: str, language: str = "de",
                  pdf_url: str = "", date: str = "", doc_type: str | None = None,
                  body_text: str | None = None, topics: Iterable[str] = (),
                  refs_from: Iterable[str] = (), edition: str = "") -> dict:
        title = clean(title)
        refs = article_refs(doc_number, title, *refs_from)
        tps = ["Steuern", self.CANTON]
        if self.HANDBOOK:
            tps.append(self.HANDBOOK)
        for t in (*topics, *refs):
            if t and t not in tps:
                tps.append(t)
        stub = {
            "title": title,
            "doc_number": clean(doc_number),
            "doc_type": doc_type or self.DEFAULT_DOC_TYPE,
            "date": date or "",
            "language": language,
            "url": url,
            "pdf_url": pdf_url,
            "topics": tps,
        }
        if edition:
            stub["edition"] = edition
        if body_text is not None:
            stub["body_text"] = body_text
            stub["revision"] = sha256_hex(body_text)
        else:
            stub["revision"] = f"{pdf_url}|{date}"
        return stub

    def _make_doc_id(self, stub: dict) -> str:
        num = re.sub(rf"^{self.CANTON}\s+", "", stub["doc_number"])
        did = f"{self.SOURCE_KEY}_{id_slug(num)}"
        if stub.get("edition"):
            # A series re-issued every year under one name (GE's annual
            # source-tax directives): doc_number stays the series, so
            # search_practice collapses to the newest; each year keeps its row.
            did = f"{did}_{slugify(stub['edition'])}"
        return f"{did}_{stub.get('language', 'de')}"

    # Patterns for the date the document itself prints ("Genève, le 28
    # janvier 2025", "Stand: 1. Januar 2026", "Valable dès le 1er janvier
    # 2027"). The first group is handed to first_date_iso. Checked in order
    # on the first BODY_DATE_CHARS characters of the text, and preferred to
    # the listing date: listings show when a file was uploaded, not issued.
    BODY_DATE_RX: tuple[re.Pattern, ...] = ()
    BODY_DATE_CHARS = 3000

    def body_date(self, body_text: str) -> str:
        head = body_text[: self.BODY_DATE_CHARS]
        for rx in self.BODY_DATE_RX:
            m = rx.search(head)
            if m:
                d = first_date_iso(m.group(1))
                if d:
                    return d
        return ""

    def _normalize(self, stub: dict, body_text: str) -> dict:
        doc = super()._normalize(stub, body_text)
        doc["revision"] = stub.get("revision", "")
        printed = self.body_date(body_text)
        if printed:
            doc["date"] = printed
        return doc

    def discover_documents(self) -> Iterator[dict]:
        seen: dict[str, str] = {}
        for stub in self.discover():
            did = self._make_doc_id(stub)
            if did in seen:
                if seen[did] == stub["title"]:
                    logger.debug("[%s] duplicate entry %s skipped", self.SOURCE_KEY, did)
                    continue
                # Two different entries under one printed number: keep both.
                stub["doc_number"] = f"{stub['doc_number']} ({slugify(stub['title'])[:40]})"
                did = self._make_doc_id(stub)
                if did in seen:
                    logger.warning("[%s] %s: second entry with the same id and title "
                                   "slug skipped (%s)", self.SOURCE_KEY, did, stub.get("pdf_url") or stub["url"])
                    continue
            seen[did] = stub["title"]
            yield stub

    def discover(self) -> Iterator[dict]:          # pragma: no cover - abstract
        raise NotImplementedError


# Document type from the words an entry's title or number uses. Values are
# the existing search_practice doc_type enum: a practice note / Information /
# Comunicazione is a "mitteilung", a Kreisschreiben / circulaire / circolare a
# "kreisschreiben", an unlabelled handbook entry the class's DEFAULT_DOC_TYPE.
_TYPE_RULES = (
    (re.compile(r"Merkbl[aä]tt|\bnotice\b|Informationsblatt|promemoria", re.I), "merkblatt"),
    (re.compile(r"Kreisschreiben|circulaire|circolare|Rundschreiben", re.I), "kreisschreiben"),
    (re.compile(r"Richtlinie|lignes directrices", re.I), "richtlinie"),
    (re.compile(r"Praxishinweis|Praxisfestlegung|Praxismitteilung|Information(?:s)? fiscale|"
                r"\bInformation\s+(?:n|N)|comunicazion|Mitteilung", re.I), "mitteilung"),
    (re.compile(r"Weisung|Dienstanweisung|directive|direttiv|instruction", re.I), "weisung"),
    (re.compile(r"Wegleitung|guide\b|Anleitung|istruzion", re.I), "wegleitung"),
)


def doc_type_from_title(title: str, default: str) -> str:
    for rx, kind in _TYPE_RULES:
        if rx.search(title or ""):
            return kind
    return default


# ── Listing-page sources ─────────────────────────────────────────────────
#
# Most cantons publish their practice as PDFs linked from one or a few
# listing pages. A ListingSteuerScraper names those pages (Listing rows);
# each canton module only adds what is particular to it: which links are
# practice (include / text_include / exclude), how an entry is numbered
# (number()), and where the document prints its date (BODY_DATE_RX).

from dataclasses import dataclass          # noqa: E402
from urllib.parse import unquote, urljoin          # noqa: E402

_PAREN_EDITION = re.compile(
    r"\s*\((?:(?:g(?:ü|ue)ltig\s+)?(?:ab|bis|dès|des|dal|fino al)\s+[^()]*|"
    r"\d{4}(?:\s*[-/]\s*\d{2,4})?|Stand[^()]*|alle Steuerperioden|alle Jahre)\)\s*", re.I)
_FILE_NOISE = re.compile(r"\s*\((?:pdf|PDF|docx?)[^)]*\)\s*$|\s*\b(?:PDF|pdf)\s*[|,]?\s*\d[\d.,']*\s*[kKM]B\b.*$")
_HEADINGS = ("h1", "h2", "h3", "h4", "h5")


@dataclass(frozen=True)
class Listing:
    url: str
    lang: str = "de"
    include: str = r"\.pdf(?:$|[?#])"          # regex on the absolute href
    text_include: str | None = None             # regex on the link text
    exclude: str | None = None                  # regex on href or link text
    section: str | None = None                  # only links under this heading
    topics: tuple[str, ...] = ()
    doc_type: str | None = None


def link_title(a, href: str) -> str:
    text = clean(a.get_text(" ", strip=True)) or clean(a.get("title") or "")
    text = re.sub(r"^(?:Download|Herunterladen|Télécharger|Scaricare)\s*:?\s*", "", text, flags=re.I)
    text = _FILE_NOISE.sub("", text).strip(" -–|,")
    if len(text) < 4:
        stem = unquote(href.split("?")[0].rstrip("/").rsplit("/", 1)[-1])
        text = re.sub(r"\.(pdf|docx?)$", "", stem, flags=re.I).replace("_", " ").replace("-", " ")
    return clean(text)


def split_edition(title: str) -> tuple[str, str]:
    """('Kinderabzug', 'ab 2020') from 'Kinderabzug (ab 2020)'. The edition
    marker keeps a series' editions apart; the rest names the document."""
    eds = [m.group(0).strip(" ()") for m in _PAREN_EDITION.finditer(title)]
    base = clean(_PAREN_EDITION.sub(" ", title))
    return base, " ".join(eds)


def anchors_under(soup, section: str | None) -> list:
    if not section:
        return soup.find_all("a", href=True)
    rx = re.compile(section, re.I)
    head = next((h for h in soup.find_all(_HEADINGS) if rx.search(h.get_text(" ", strip=True))), None)
    if head is None:
        return []
    level = _HEADINGS.index(head.name)
    out = []
    for el in head.find_all_next():
        if el.name in _HEADINGS and _HEADINGS.index(el.name) <= level:
            break
        if el.name == "a" and el.get("href"):
            out.append(el)
    return out


def row_text(a) -> str:
    """Text of the table row / list item a link stands in (its context)."""
    for parent in a.parents:
        if parent.name in ("tr", "li"):
            return clean(parent.get_text(" ", strip=True))
        if parent.name in ("table", "ul", "ol", "body"):
            break
    return ""


def parse_listing(html: bytes | str, listing: Listing) -> list[dict]:
    """Links of one listing page that pass its filters:
    [{href, title, context}] in page order, each href once."""
    soup = soup_of(html)
    base = soup.find("base", href=True)
    root = urljoin(listing.url, base["href"].strip()) if base else listing.url
    inc = re.compile(listing.include, re.I)
    tinc = re.compile(listing.text_include, re.I) if listing.text_include else None
    exc = re.compile(listing.exclude, re.I) if listing.exclude else None
    out: list[dict] = []
    by_href: dict[str, dict] = {}
    for a in anchors_under(soup, listing.section):
        href = urljoin(root, a["href"].strip())
        if not inc.search(href):
            continue
        has_text = bool(clean(a.get_text(" ", strip=True)) or clean(a.get("title") or ""))
        title = link_title(a, href)
        if href in by_href:
            # An icon link before the titled one: keep the titled one's text.
            if has_text and not by_href[href]["_text"]:
                by_href[href].update(title=title, _text=True)
            continue
        if exc and (exc.search(href) or exc.search(title)):
            continue
        row = {"href": href, "title": title, "context": row_text(a), "_text": has_text}
        by_href[href] = row
        out.append(row)
    result = []
    for row in out:
        if tinc and not tinc.search(row["title"]):
            continue
        result.append({k: v for k, v in row.items() if k != "_text"})
    return result


class ListingSteuerScraper(SteuerKantonScraper):
    LISTINGS: tuple[Listing, ...] = ()
    # robots.txt Crawl-delay of the canton's host, if it sets one.
    REQUEST_DELAY = 1.5

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        """(doc_number, edition) of a listed document. Default: the title
        without its edition marker, prefixed with the canton."""
        base, edition = split_edition(title)
        return f"{self.CANTON} {base}"[:200], edition

    def extra_topics(self, title: str, href: str, context: str) -> list[str]:
        return []

    def listing_date(self, title: str, context: str) -> str:
        return first_date_iso(title) or first_date_iso(context)

    def stubs_from(self, listing: Listing, links: list[dict]) -> Iterator[dict]:
        for ln in links:
            number, edition = self.number(ln["title"], ln["href"], ln["context"])
            yield self.make_stub(
                title=ln["title"], doc_number=number, url=listing.url, pdf_url=ln["href"],
                language=listing.lang, date=self.listing_date(ln["title"], ln["context"]),
                doc_type=listing.doc_type or doc_type_from_title(ln["title"], self.DEFAULT_DOC_TYPE),
                topics=[*listing.topics, *self.extra_topics(ln["title"], ln["href"], ln["context"])],
                refs_from=[ln["context"]], edition=edition)

    def listings(self) -> Iterator[Listing]:
        yield from self.LISTINGS

    def discover(self) -> Iterator[dict]:
        for listing in self.listings():
            try:
                links = parse_listing(self.get_ok(listing.url).content, listing)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, listing.url, e)
                continue
            logger.info("[%s] %s: %d documents", self.SOURCE_KEY, listing.url, len(links))
            yield from self.stubs_from(listing, links)
