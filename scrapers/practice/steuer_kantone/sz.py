"""
SZ — Schwyzer Steuerbuch, Weisungen und Merkblätter der Kantonalen
Steuerverwaltung Schwyz.
==================================================================

No single table of contents. The "Schwyzer Steuerrecht" page lists the
numbered Steuerbuch Weisungen ("Schwyzer_Steuerbuch_60_30_Weisung_….pdf",
printed "Schwyzer Steuerbuch · Lieferung 2023 · 60.30 … (Vom 4. Juli 2023)")
and links the topic pages that carry the Merkblätter and Wegleitungen:
Steuerwissen for private persons and for companies, Grundstückgewinnsteuer
and Quellensteuer. All files sit under /public/upload/assets/<id>/<name>.pdf;
the asset id and the ``?fp=`` counter change when a file is replaced, the
file name usually does not.

Numbering: a Steuerbuch Weisung is "SZ StB 60.30" (from the file name, also
"stb_70_22_2022.pdf"); a Merkblatt with a code is "SZ Merkblatt ME-NP-16",
the code's trailing letter ("16d", "16e", "21-b") being its edition; any
other document is numbered by its file name, without the edition the file
name ends in ("…_Stand_1_Januar_2026", "…_ab_1_Januar_2026"), which becomes
the edition. Superseded editions the page still links (Quellensteuer
Merkblätter "Stand 22. Mai 2024" beside "ab 1. Januar 2026", the Wegleitung
zur Quellenbesteuerung 2025/2026/2027) are kept, one row each.

Left out: tariffs (Steuerbuch 90.10, Quellensteuertarife, Steuerfusstabellen,
Kurslisten), forms and calculation sheets (Antrag, Abrechnung, Formular,
Bescheinigung, xls/xlsx), the annual Rechtsgrundlagen bundles and the statute
itself (the laws are in the cantonal-law corpus), copies of ESTV/SSK
Kreisschreiben (federal practice is its own source), the Wegleitung for
filling in the Grundstückgewinnsteuer return, and the court decisions of the
"Steuerpraxis" archive (stps_*.pdf; decisions belong in the case-law corpus).

Licence: Nutzungshinweise reserve rights "soweit vom Urheberrechtsgesetz
nicht zugelassen"; Weisungen and Merkblätter are official texts (Art. 5 URG).
robots.txt allows ``*`` except /route/ and /xml_1/ and names nine AI crawlers
(incl. ClaudeBot) with Disallow: /; the scraper identifies as OpenCaseLawBot.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import unquote, urljoin

from ..base import first_date_iso
from .common import (
    Listing,
    ListingSteuerScraper,
    clean,
    doc_type_from_title,
    logger,
    parse_listing,
    soup_of,
)

_BASE = "https://www.sz.ch/verwaltung/finanzdepartement/steuerverwaltung/"
_IDS = "8756-8758-8802-10332-10354-"

# Practice documents by file name; everything else on the pages is a form,
# tariff, statute, decision or calculation sheet.
_INCLUDE = (r"/upload/assets/\d+/(?:Schwyzer_Steuerbuch_(?!90_)|stb_\d|Merkbl|MBL|mb_|merkbl|"
            r"Weisung|weisung_|Wegleitung_(?!zur_Steuererkl)|Zusatzwegleitung|Information_|"
            r"Kommentar_|faq|Neuerungen_)[^/?#]*\.pdf(?:$|[?#])")
_EXCLUDE = r"Steuererklaerung_fuer|Antrag|Formular|Tarif"

_STB = re.compile(r"^(?:Schwyzer_Steuerbuch|stb)_(\d{2})_(\d{2})", re.IGNORECASE)
_ME = re.compile(r"ME[-_]NP[-_](\d+)([a-z]?)(?:[-_]([a-z]))?$", re.IGNORECASE)
_EDITION = re.compile(r"_(?:Stand|ab)_\d{1,2}_[A-Za-z]+_\d{4}$")
_GENERIC = re.compile(r"^(?:Abzug|Besteuerung|Kommentar|Voraussetzungen)\b|\b(?:ab|bis)\s+\d{4}$", re.IGNORECASE)


_YEAR = re.compile(r"^\d{4}$")


def sz_title(text: str, heading: str, topics: tuple[str, ...], edition: str) -> str:
    """The link text, which is often only "Abzug ab 2026" or "Hypothekargläubiger",
    prefixed with the heading it stands under (or the page's topic when the
    heading is a year), and the file name's edition."""
    title = text
    ctx = heading if heading and not _YEAR.match(heading) else (topics[0] if topics else "")
    if ctx and (len(title.split()) < 3 or _GENERIC.search(title)) and not title.startswith(ctx):
        title = f"{ctx}: {title}"
    if edition and edition.split()[-1] not in title:
        title = f"{title} ({edition})"
    return title


def file_stem(href: str) -> str:
    name = unquote(href.split("?")[0].rsplit("/", 1)[-1])
    return re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE).replace(" ", "_")


def sz_number(href: str) -> tuple[str, str]:
    """(doc_number, edition) from a document's file name."""
    stem = file_stem(href)
    m = _STB.match(stem)
    if m:
        return f"SZ StB {m.group(1)}.{m.group(2)}", ""
    m = _ME.search(stem)
    if m:
        return f"SZ Merkblatt ME-NP-{m.group(1)}", "".join(g for g in m.group(2, 3) if g)
    edition = ""
    e = _EDITION.search(stem)
    if e:
        edition = e.group(0).strip("_").replace("_", " ")
        stem = stem[: e.start()]
    return f"SZ {stem.replace('_', ' ')}"[:200], edition


class SzSteuerScraper(ListingSteuerScraper):
    CANTON = "SZ"
    ISSUER = "Kantonale Steuerverwaltung Schwyz"
    HANDBOOK = "Schwyzer Steuerbuch"
    LISTINGS = (
        Listing(_BASE + "steuerberater-und-vertreter/schwyzer-steuerrecht.html/" + _IDS + "13205-13446",
                include=_INCLUDE, exclude=_EXCLUDE, section=r"^Informationen, Weisungen und Merkbl"),
        Listing(_BASE + "privatpersonen/steuerwissen.html/" + _IDS + "13197-13431",
                include=_INCLUDE, exclude=_EXCLUDE, topics=("Natürliche Personen",)),
        Listing(_BASE + "unternehmen/steuerwissen.html/" + _IDS + "13198-13201",
                include=_INCLUDE, exclude=_EXCLUDE, topics=("Juristische Personen",)),
        Listing(_BASE + "privatpersonen/grundstueckgewinnsteuer.html/" + _IDS + "13197-13206",
                include=_INCLUDE, exclude=_EXCLUDE, topics=("Grundstückgewinnsteuer",)),
        Listing(_BASE + "privatpersonen/quellensteuer.html/" + _IDS + "13197-13432",
                include=_INCLUDE, exclude=_EXCLUDE, topics=("Quellensteuer",)),
    )
    # A Weisung prints "(Vom 4. Juli 2023)" under its title, an older
    # Merkblatt "Merkblatt … vom 30. Januar 2007" in its first lines; a newer
    # Merkblatt signs off at the end, "Schwyz, 21. März 2024", after
    # "Gültigkeit und Publikation". Law citations ("Steuergesetz vom 9.
    # Februar 2000") fill the rest of the head, so "vom" counts only there.
    BODY_DATE_RX = (
        re.compile(r"\(\s*[Vv]om\s+(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4})\s*\)"),
        re.compile(r"^.{0,300}?Merkblatt.{0,200}?\b[Vv]om\s+(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4})", re.DOTALL),
    )
    BODY_DATE_CHARS = 1500
    _SIGNED = re.compile(r"Schwyz,\s+(?:den\s+)?(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})")

    def body_date(self, body_text: str) -> str:
        head = super().body_date(body_text)
        if head:
            return head
        signed = list(self._SIGNED.finditer(body_text))
        return first_date_iso(signed[-1].group(1)) if signed else ""

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        return sz_number(href)

    def stubs_from(self, listing: Listing, links: list[dict]) -> Iterator[dict]:
        for ln in links:
            number, edition = self.number(ln["title"], ln["href"], ln["context"])
            title = sz_title(ln["title"], ln.get("heading", ""), listing.topics, edition)
            heading = ln.get("heading", "")
            topics = [*listing.topics]
            if heading and not _YEAR.match(heading) and heading not in topics:
                topics.append(heading)
            yield self.make_stub(
                title=title, doc_number=number, url=listing.url, pdf_url=ln["href"],
                language="de", doc_type=doc_type_from_title(file_stem(ln["href"]) + " " + title, "merkblatt"),
                topics=topics, edition=edition)

    def discover(self) -> Iterator[dict]:
        for listing in self.listings():
            try:
                html = self.get_ok(listing.url).content
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, listing.url, e)
                continue
            links = parse_sz_listing(html, listing)
            logger.info("[%s] %s: %d documents", self.SOURCE_KEY, listing.url, len(links))
            yield from self.stubs_from(listing, links)


def parse_sz_listing(html: bytes | str, listing: Listing) -> list[dict]:
    """parse_listing plus the heading (h3–h5) each link stands under, which
    names the topic of a link labelled only "Abzug ab 2026"."""
    links = parse_listing(html, listing)
    soup = soup_of(html)
    heads: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        h = a.find_previous(["h3", "h4", "h5"])
        heads.setdefault(urljoin(listing.url, a["href"].strip()),
                         clean(h.get_text(" ", strip=True)) if h is not None else "")
    for ln in links:
        ln["heading"] = heads.get(ln["href"], "")
    return links
