"""
GE — pratique de l'Administration fiscale cantonale genevoise (AFC).
=====================================================================

ge.ch has no single handbook. The AFC publishes its practice as numbered
series in the canton's publication register (``/publication``, filter
``organisation=51`` = Direction générale de l'Administration fiscale
cantonale):

* "Information fiscale n/YYYY" (numbered per year, since 1987),
* "Notice n/YYYY",
* "Circulaire n° X" (intercantonal CSI circulars the AFC republishes),
* the yearly "Directives concernant l'imposition à la source YYYY" and
  "Directives YYYY concernant l'imposition à la source des prestations de
  prévoyance …" (until 2018 "Instructions … prévoyance YYYY"),
* "Instructions concernant l'estimation des titres non cotés …".

The register has no series filter, so the series are found by title search
(``titre=Information fiscale``, ``Notice``, ``Circulaire``, ``Directive``,
``Instructions``; 50 per page, ``page=N``) and kept by title. Left out: the
"Lettre d'information" to source-taxed employees, statistics, the yearly
tax-return guides ("Guide fiscal YYYY", "Aide au remplissage", type Guides,
~185 documents: forms help, not practice), and federal ESTV circulars the
AFC also lists (n° 12; n° 45, the ESTV's KS 45 on source taxation, in
estv_ks). Circulaire n° 35 (CSI, 26 August 2020) is kept: no other source
holds it.

A result links the document page ``/document/<slug>``; that page links the
PDF as ``/document/<nid>/telecharger`` or ``/document/<nid>/annexe/file/<fid>``.
Two CSI circulars (n° 22, n° 34) only link the Conférence suisse des impôts'
own PDF on ssk-csi.ch; they are not GE documents and are skipped. The register's date (publication or
last update) goes into the revision, so a re-issued document is fetched
again; the date the document prints ("Genève, le 28 janvier 2025") wins over
it. doc_number is the series number ("GE Information fiscale 1/2025"); the
yearly source-tax directives keep one doc_number per series with the year as
edition, so every year keeps its row and search_practice shows the newest.
French only.
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urlencode, urljoin

from .common import SteuerKantonScraper, clean, soup_of

logger = logging.getLogger(__name__)

BASE = "https://www.ge.ch"
ORGANISATION = "51"
KEYWORDS = ("Information fiscale", "Notice", "Circulaire", "Directive", "Instructions")
PER_PAGE = 50
MAX_PAGES = 6

_EXCLUDE = re.compile(
    r"Lettre d.information|Administration f[ée]d[ée]rale des contributions|Statistiques|"
    r"Informations pratiques|Guide fiscal|Aide au remplissage|"
    # Circulaire n° 45 (12 June 2019) is the ESTV's own Kreisschreiben Nr. 45
    # (AFC Berne header, 1-045-D-2019-f), already in estv_ks.
    r"^Circulaire\s*n\s*°\s*45\b", re.I)
_SERIES = (
    (re.compile(r"^Information(?:s)? fiscale\s*n?°?\s*(\d+)\s*/\s*(\d{4})", re.I),
     lambda m: (f"Information fiscale {int(m.group(1))}/{m.group(2)}", ""), "mitteilung"),
    (re.compile(r"^Notice\s*n?°?\s*(\d+)\s*/\s*(\d{4})", re.I),
     lambda m: (f"Notice {int(m.group(1))}/{m.group(2)}", ""), "merkblatt"),
    (re.compile(r"^Circulaire\s*n\s*°\s*(\d+)", re.I),
     lambda m: (f"Circulaire n° {int(m.group(1))}", ""), "kreisschreiben"),
    (re.compile(r"^(?:Directives|Instructions)\s+(?:(\d{4})\s+)?concernant l.imposition à la source"
                r"\s+des prestations de prévoyance.*?(\d{4})?$", re.I),
     lambda m: ("Directives concernant l'imposition à la source des prestations de prévoyance",
                m.group(1) or m.group(2) or ""), "weisung"),
    (re.compile(r"^Directives\s+concernant l.imposition à la source\s+(\d{4})$", re.I),
     lambda m: ("Directives concernant l'imposition à la source", m.group(1)), "weisung"),
    (re.compile(r"^(?:Directives?|Instructions)\b.+", re.I),
     lambda m: (clean(m.group(0).replace("’", "'"))[:200], ""), "weisung"),
)
_TELECHARGER = re.compile(r"^/document/(\d+)/(?:telecharger|annexe(?:/file)?/\d+)$")


def search_url(keyword: str, page: int = 0) -> str:
    return f"{BASE}/publication?" + urlencode({
        "titre": keyword, "organisation": ORGANISATION,
        "items_per_page": PER_PAGE, "page": page})


def parse_results(html: bytes | str) -> tuple[int | None, list[dict]]:
    """(result count the page announces, [{href, title, date}]) of one
    register page; only /document/ results (news items are /actualite/)."""
    soup = soup_of(html)
    view = soup.select_one(".view-publications")
    if view is None:
        return None, []
    total = None
    head = view.find("header")
    if head:
        m = re.search(r"(\d+)\s+r[ée]sultat", head.get_text(" ", strip=True))
        total = int(m.group(1)) if m else None
    out = []
    for a in view.select("li a[href]"):
        href = a["href"]
        if not href.startswith("/document/"):
            continue
        t = a.select_one(".text-title-small") or a
        tm = a.find("time")
        out.append({"href": urljoin(BASE, href),
                    "title": clean(t.get_text(" ", strip=True)),
                    "date": (tm.get("datetime") or "")[:10] if tm else ""})
    return total, out


def classify(title: str) -> tuple[str, str, str] | None:
    """(doc_number, edition, doc_type) of a practice document, None for
    anything else in the register."""
    title = clean(title.replace("’", "'"))
    if _EXCLUDE.search(title):
        return None
    for rx, num, kind in _SERIES:
        m = rx.match(title)
        if m:
            number, edition = num(m)
            return f"GE {number}", edition, kind
    return None


def pdf_link(html: bytes | str, page_url: str) -> str:
    """The document's PDF (``/document/<nid>/telecharger``) on its page."""
    soup = soup_of(html)
    for a in soup.find_all("a", href=True):
        href = a["href"].split("?")[0]
        if href.startswith(BASE):
            href = href[len(BASE):]
        if _TELECHARGER.match(href):
            return urljoin(BASE, href)
    return ""


class GeSteuerScraper(SteuerKantonScraper):
    CANTON = "GE"
    ISSUER = "Administration fiscale cantonale de Genève"
    HANDBOOK = "Pratique de l'AFC"
    DEFAULT_DOC_TYPE = "weisung"
    BODY_DATE_RX = (re.compile(r"Gen[èe]ve,\s*le\s+(\d{1,2}(?:er)?\s+[A-Za-zÀ-ÿ]+\s+\d{4})"),)

    def results(self, keyword: str) -> Iterator[dict]:
        page, seen = 0, 0
        while page < MAX_PAGES:
            total, items = None, []
            for attempt in range(2):
                total, items = parse_results(self.get_ok(search_url(keyword, page)).content)
                # ge.ch now and then answers with its maintenance page.
                if items or total == 0 or (total is not None and seen >= total):
                    break
            if not items:
                break
            yield from items
            seen += len(items)
            if total is None or seen >= total:
                break
            page += 1

    def discover(self) -> Iterator[dict]:
        found: dict[str, dict] = {}
        for kw in KEYWORDS:
            try:
                for r in self.results(kw):
                    found.setdefault(r["href"], r)
            except Exception as e:
                logger.warning("[%s] search %r: %s", self.SOURCE_KEY, kw, e)
        logger.info("[%s] %d documents in the register searches", self.SOURCE_KEY, len(found))
        for r in found.values():
            cls = classify(r["title"])
            if cls is None:
                continue
            try:
                pdf = pdf_link(self.get_ok(r["href"]).content, r["href"])
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, r["href"], e)
                continue
            if not pdf:
                logger.warning("[%s] no PDF on %s", self.SOURCE_KEY, r["href"])
                continue
            yield self.stub_for(r, cls, pdf)

    def stub_for(self, r: dict, cls: tuple[str, str, str], pdf: str) -> dict:
        number, edition, kind = cls
        topics = ["CSI"] if "CSI" in r["title"] else []
        if "imposition à la source" in number:
            topics.append("Impôt à la source")
        return self.make_stub(
            title=r["title"].replace("’", "'"), doc_number=number, url=r["href"], pdf_url=pdf,
            language="fr", date=r["date"], doc_type=kind, topics=topics, edition=edition)
