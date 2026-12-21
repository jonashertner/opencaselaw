"""
AG — Merkblätter des Kantonalen Steueramts Aargau (Steuerbuch, Band /
Register).
====================================================================

ag.ch has no table of contents for them. The tax pages are "dynamic content"
items of ``/de/themen/steuern-finanzen/steuern-startseite/alles-zu-steuern``,
one per topic (``?dc=<uuid>_de``: Einkommenssteuer, Gewinnsteuer,
Erbschafts- und Schenkungssteuern, …); the site's own sitemap
(``/content/export/api/v1/xml/dynamiccontent``) lists them. Each topic page
links its Merkblätter as PDFs under
``/media/kanton-aargau/dfr/dokumente/steuern/…``; the scraper reads the
sitemap, then every topic page, and keeps the PDFs in the Merkblatt folders
(``merkblaetter-zu-steuern-natuerliche-personen``, ``…-juristische-personen``)
and the chapters of the Erbschafts- und Schenkungssteuer handbook.

Numbering: a Merkblatt prints its place in the loose-leaf Steuerbuch in its
header, "Band / Register: Bd. I Reg. 4.4", next to "Ausgabedatum 14. Juli
2008", "Stand 1. Januar 2023" and "Gültig ab 2020". That number, with the
title, becomes doc_number ("AG StB Bd. I Reg. 4.4: Dividendenentlastung")
when the PDF prints it; otherwise the
title does ("AG Merkblatt Rulinganfragen"). The date is the newest date in
the header (the Stand). A dated earlier version the page still links
("2020-07-01-…" beside the current file) is kept as its own row, its date
prefix being the edition. Four English information sheets are kept with
language "en".

Left out: forms and questionnaires (steuerformulare-…), tariffs, templates
(Mustervorlagen), application forms for tax exemption (…-gesuch-…), the list
of recognised charities, copies of SSK/ESTV Kreisschreiben, a court decision
(ZSU.2014.171) and a software manual (IVAR) linked from the handbook page.

robots.txt allows the media path and these pages for ``*`` (it disallows
/app/, which serves the same list as JSON: not used). Rechtliche Hinweise:
"Ausgenommen sind Rechtserlasse und amtliche Erlasse, Entscheidungen sowie
Protokolle und Berichte von Behörden" from the reservation of rights.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import unquote

from ..base import first_date_iso
from .common import ListingSteuerScraper, clean, link_title, logger, soup_of

_SITEMAP = "https://www.ag.ch/content/export/api/v1/xml/dynamiccontent"
_TOPIC = re.compile(r"/steuern-startseite/alles-zu-steuern\?dc=[0-9a-f-]+_de$")
_KEEP = re.compile(r"/dokumente/steuern/(?:natuerliche|juristische)-personen/"
                   r"(?:merkblaetter-zu-steuern-[a-z-]+|steuerarten-natuerliche-personen/erbschafts[^/]*)/"
                   r"[^/]+\.pdf$|/dokumente/steuern/steuergeheimnis\.pdf$", re.IGNORECASE)
_DROP = re.compile(r"kreisschrei|mustervorla|gesuch|zuwendungen|flyer|sin-ai|zsu-?\d|zsu\.|"
                   r"programmanleitung|ivar|tarif", re.IGNORECASE)
_ENGLISH = re.compile(r"leaflet|infosheet|taxation|information sheet", re.IGNORECASE)
_DATE_PREFIX = re.compile(r"^((?:19|20)\d{2})-?(\d{2})-?(\d{2})-")
_ESTATE = re.compile(r"/steuerarten-natuerliche-personen/erbschafts", re.IGNORECASE)
_BAND = re.compile(r"\bBd\.\s*([IVX]+)\s*Reg\.\s*(\d+(?:\.\d+)*)")
_FULL_DATE = re.compile(r"\b\d{1,2}\.\s*(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|"
                        r"Oktober|November|Dezember)\s+\d{4}|\b\d{1,2}\.\d{1,2}\.\d{4}")


def topic_urls(sitemap_xml: bytes | str) -> list[str]:
    """The German "alles-zu-steuern?dc=…" topic pages the sitemap lists."""
    text = sitemap_xml.decode("utf-8", "replace") if isinstance(sitemap_xml, bytes) else sitemap_xml
    locs = [unquote(u).replace("&amp;", "&") for u in re.findall(r"<loc>([^<]+)</loc>", text)]
    return [u for u in dict.fromkeys(locs) if _TOPIC.search(u)]


def page_topic(soup) -> str:
    t = soup.find("title")
    name = clean(t.get_text(" ", strip=True)) if t else ""
    return re.sub(r"\s*-\s*Kanton Aargau$", "", name)


def ag_links(html: bytes | str, url: str) -> list[dict]:
    """Merkblatt PDFs of one topic page: [{href, title, edition, lang}]."""
    soup = soup_of(html)
    topic = page_topic(soup)
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("/"):
            href = "https://www.ag.ch" + href
        if href in seen or not _KEEP.search(href) or _DROP.search(href):
            continue
        seen.add(href)
        title = link_title(a, href)
        if _ESTATE.search(href):
            title = f"Erbschafts- und Schenkungssteuern: {title}"
        stem = href.rsplit("/", 1)[-1]
        m = _DATE_PREFIX.match(stem)
        out.append({"href": href, "title": title, "topic": topic,
                    "edition": f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else "",
                    "lang": "en" if _ENGLISH.search(stem) else "de"})
    return out


def header_number(body_text: str) -> str:
    m = _BAND.search(body_text[:1500])
    return f"Bd. {m.group(1)} Reg. {m.group(2)}" if m else ""


def header_date(body_text: str) -> str:
    """The newest full date in the Merkblatt's header block (Ausgabedatum,
    Stand): the Stand, whatever order the PDF's columns come out in."""
    head = body_text[:600]
    cut = re.search(r"MERKBLATT|Merkblatt\s*\n|Inhalt", head)
    if cut and cut.start() > 80:
        head = head[: cut.start()]
    dates = sorted(filter(None, (first_date_iso(m.group(0)) for m in _FULL_DATE.finditer(head))))
    return dates[-1] if dates else ""


class AgSteuerScraper(ListingSteuerScraper):
    CANTON = "AG"
    ISSUER = "Kantonales Steueramt Aargau"
    HANDBOOK = "Merkblätter Kantonales Steueramt"
    DEFAULT_DOC_TYPE = "merkblatt"

    def body_date(self, body_text: str) -> str:
        return header_date(body_text)

    def discover(self) -> Iterator[dict]:
        try:
            pages = topic_urls(self.get_ok(_SITEMAP).content)
        except Exception as e:
            logger.warning("[%s] sitemap: %s", self.SOURCE_KEY, e)
            return
        first_href: dict[tuple[str, str, str], str] = {}
        for url in pages:
            try:
                links = ag_links(self.get_ok(url).content, url)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            if links:
                logger.info("[%s] %s: %d documents", self.SOURCE_KEY, url, len(links))
            for ln in links:
                key = (ln["title"], ln["edition"], ln["lang"])
                if first_href.setdefault(key, ln["href"]) != ln["href"]:
                    # Another file under the same title (an older version
                    # linked from another topic page): its file name tells
                    # them apart.
                    ln["edition"] = (ln["edition"] + " " + ln["href"].rsplit("/", 1)[-1][:-4]).strip()
                base = re.sub(r"^Merkblatt\s+", "", ln["title"])
                yield self.make_stub(
                    title=ln["title"], doc_number=f"AG Merkblatt {base}"[:200], url=url,
                    pdf_url=ln["href"], language=ln["lang"], topics=(ln["topic"],),
                    edition=ln["edition"])

    def _normalize(self, stub: dict, body_text: str) -> dict:
        doc = super()._normalize(stub, body_text)
        number = header_number(body_text)
        if number:
            # The printed Band/Register is the entry's identity across
            # editions; doc_id stays the one discovery gave it.
            # Several Merkblätter can share a Register (an estate-tax chapter
            # and its annexes), so the title stays in the number.
            title = re.sub(r"^Merkblatt\s+", "", doc["title"])
            doc["doc_number"] = f"AG StB {number}: {title}"[:160]
            if number not in doc["topics"]:
                doc["topics"] = [*doc["topics"], number]
        return doc

