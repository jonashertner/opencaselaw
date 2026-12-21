"""
BS — Merkblätter der Steuerverwaltung Basel-Stadt.
==================================================

bs.ch lists them on two pages: the natural persons' "Merkblätter und
Tariftabellen" page (one page), and the juristic persons' "Downloads
betreffend die Gewinn-, Kapital- und Grundstücksteuer" (paginated,
``?page=2..4``, Merkblätter alphabetically among the forms of every tax
year). The Erbschafts- und Schenkungssteuer page adds an FAQ. Files sit on
media.bs.ch (``/original_file/<sha1>/<name>.pdf``; the hash changes with
every upload, the name does not).

Numbering: the file name starts with the Steuerverwaltung's internal form
code — 18xxx Merkblätter natürliche Personen, 28xxx juristische Personen,
10xxx general, 33xxx Erbschaftssteuer, 39000 Neubewertung 2016 — which
becomes doc_number ("BS 28004 Gewinnsteuer"), with the title, since one code
can carry several documents (28012 Domizilgesellschaften and its three
Anhänge). A file without a code (the 2023 Steuererleichterungen) is numbered
by its title. The link text gives the issue date in brackets or after a
comma ("Gewinnsteuer, ab Steuerperiode 2019 (13.05.2022)"); the PDF prints
"Merkblatt <title> vom 07. Januar 2026 / gültig ab Steuerperiode 2025"
(or "vom 1. Januar 2020 / geändert am 6. Januar 2022"), which wins, the
amendment before the issue date. The PDF also prints a version code
("10016.a.01.22"), not used. Only the current version of each Merkblatt is online; the
"bis Steuerperiode 2019" ones (Holding-, Domizilgesellschaften) are kept,
being the practice for those years.

Left out: tariffs and tariff examples (17000, tar-bsp-…), the tables of
rates, exchange rates and deductions (18000), the repartition factors, the
list of tax-exempt charities (18003), and every form, form guide and cover
letter of the JP return (25xxx/26xxx "fw-jp-ste-…").

robots.txt: ``Crawl-delay: 10`` for all agents, nothing disallowed: hence
REQUEST_DELAY = 10. Impressum: "Alle Inhalte … urheberrechtlich geschützt";
no carve-out for official texts.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import unquote

from .common import Listing, ListingSteuerScraper, clean, logger, parse_listing

_TAX = "https://www.bs.ch/themen/arbeit-und-steuern/steuererklaerung"
_JP = "https://www.bs.ch/downloads-betreffend-die-gewinn-kapital-und-grundstuecksteuer-der-juristischen-personen"
_PDF = r"media\.bs\.ch/original_file/[0-9a-f]+/[^/]*(?:-mb-|merkblatt|-faq-)[^/]*\.pdf$"
_DROP = (r"-mb-np-tar|steuertarif|-ansaetze-devisenkurse|spendenliste|repartitions|"
         r"tariftabelle|tar-bsp|-fw-")

LISTINGS = (
    Listing(url=f"{_TAX}/steuererklaerung-natuerliche-person/merkblaetter-und-tariftabellen-natuerliche-personen",
            include=_PDF, exclude=_DROP, topics=("Natürliche Personen",), doc_type="merkblatt"),
    Listing(url=_JP, include=_PDF, exclude=_DROP, topics=("Juristische Personen",), doc_type="merkblatt"),
    Listing(url="https://www.bs.ch/fd/steuerverwaltung/erbschafts-und-schenkungssteuer",
            include=_PDF, exclude=_DROP, topics=("Erbschafts- und Schenkungssteuer",), doc_type="merkblatt"),
)

_NOISE = re.compile(r"\s*(?:\(Startet einen Download\)|Externer Link.*$)", re.IGNORECASE)
_DATE_TAIL = re.compile(r",?\s*\(?(?:Stand vom\s+)?(\d{2}\.\d{2}\.\d{4})\)?(?:\.pdf)?\s*$")
_CODE = re.compile(r"^(\d{3,5})-")


def file_stem(href: str) -> str:
    return re.sub(r"\.pdf$", "", unquote(href.rsplit("/", 1)[-1]), flags=re.IGNORECASE)


def bs_entry(text: str, href: str) -> tuple[str, str, str]:
    """(code, title, listing date) of one linked file. A link whose text is
    only the file name ("28019 Mb Jp Vereine ab2019 v2025_BF.pdf") gets a
    title from the name."""
    text = clean(_NOISE.sub("", text))
    m = _DATE_TAIL.search(text)
    date = ""
    if m:
        d, mth, y = m.group(1).split(".")
        date = f"{y}-{mth}-{d}"
        text = text[: m.start()].strip(" ,")
    code = (_CODE.match(file_stem(href)) or [None, ""])[1]
    if re.match(r"^\d{3,5}[ _]", text) or re.search(r"\.pdf$", text, re.IGNORECASE):
        # The file name as link text: drop code, "Mb Jp/Np/Allg", version tags.
        t = re.sub(r"\.pdf$", "", text, flags=re.IGNORECASE).replace("_", " ")
        t = re.sub(r"^\d{3,5}\s+(?:MB|Mb)\s+(?:JP|Jp|NP|Np|Allg)\s*", "", t)
        t = re.sub(r"\b(?:v\d{4}|BF|CD|cd|bf)\b", "", t)
        t = re.sub(r"\bab(\d{4})\b", r"ab Steuerperiode \1", t)
        text = clean(t)
    return code, text, date


class BsSteuerScraper(ListingSteuerScraper):
    CANTON = "BS"
    ISSUER = "Steuerverwaltung Basel-Stadt"
    HANDBOOK = "Merkblätter der Steuerverwaltung"
    DEFAULT_DOC_TYPE = "merkblatt"
    LISTINGS = LISTINGS
    REQUEST_DELAY = 10.0          # robots.txt Crawl-delay: 10

    # "vom 1. Januar 2020 / geändert am 6. Januar 2022": the amendment wins.
    _DATE = r"(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"
    BODY_DATE_RX = (
        re.compile(r"Merkblatt\b.{0,600}?\bge[äa]ndert am\s+" + _DATE, re.DOTALL),
        re.compile(r"Merkblatt\b.{0,400}?\bvom\s+(\d{1,2}\.\s*\w+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})", re.DOTALL),
        re.compile(r"\bStand(?: vom)?:?\s+(\d{1,2}\.\s*\w+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"),
    )
    BODY_DATE_CHARS = 1200

    def stubs_from(self, listing: Listing, links: list[dict]) -> Iterator[dict]:
        for ln in links:
            code, title, date = bs_entry(ln["title"], ln["href"])
            number = f"BS {code} {title}" if code else f"BS {title}"
            yield self.make_stub(
                title=title, doc_number=number[:200], url=listing.url, pdf_url=ln["href"],
                language="en" if re.search(r"englisch", ln["href"] + title, re.IGNORECASE) else listing.lang,
                date=date, doc_type=listing.doc_type, topics=listing.topics, refs_from=[title])

    def discover(self) -> Iterator[dict]:
        for listing in self.listings():
            try:
                html = self.get_ok(listing.url).content
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, listing.url, e)
                continue
            pages = [html]
            last = max((int(n) for n in re.findall(rb"\?page=(\d+)", html)), default=1)
            for n in range(2, min(last, 20) + 1):
                try:
                    pages.append(self.get_ok(f"{listing.url}?page={n}").content)
                except Exception as e:
                    logger.warning("[%s] %s?page=%d: %s", self.SOURCE_KEY, listing.url, n, e)
            links, seen = [], set()
            for page in pages:
                for ln in parse_listing(page, listing):
                    if ln["href"] not in seen:
                        seen.add(ln["href"])
                        links.append(ln)
            logger.info("[%s] %s: %d documents", self.SOURCE_KEY, listing.url, len(links))
            yield from self.stubs_from(listing, links)

