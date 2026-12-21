"""
SO — Solothurner Steuerbuch, Steueramt des Kantons Solothurn.
=============================================================

steuerbuch.so.ch (TYPO3): ``/steuern/<chapter>/[<sub-chapter>/]<n>-nr-<m>/``,
one page per entry, plus ``/steuern/einzelfragen/einzelfragen-nr-<m>/``.
Chapters and sub-chapters are tables of contents; they are walked from
``/steuern/`` (about 15 pages) to reach every entry.

Entry page: the title is ``h2.PageTitle`` ("Allgemeines"); the uploads box
links the entry's PDF under "§ 48 Nr. 1 Version vom 26.09.2017"
(``/fileadmin/steuerbuch/aktuell/048-01_2017-09-26.pdf``). The PDF is the
text of record and is stored; its "Version vom" is the date. Only the
current version is published.
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urljoin, urlsplit

from ..base import first_date_iso
from .common import SteuerKantonScraper, clean, soup_of

logger = logging.getLogger(__name__)

BASE = "https://steuerbuch.so.ch"
ROOT = f"{BASE}/steuern/"
_ENTRY = re.compile(r"^/steuern/(?:[^/]+/)+(?:\d+[a-z]*|einzelfragen)-nr-\d+[a-z]?/$")
_NUMBER = re.compile(r"^(?:§\s*\d+\w*|Einzelfragen)\s+Nr\.\s*\d+\w*$")
_FILE_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_VERSION = re.compile(r"^(.*?)\s+Version vom\s+(\d{1,2}\.\d{1,2}\.\d{4})", re.I)


def links(html: bytes | str) -> list[str]:
    """Absolute /steuern/ links of a page, in order, without repeats."""
    out: list[str] = []
    for a in soup_of(html).find_all("a", href=True):
        url = urljoin(BASE, a["href"].strip())
        u = urlsplit(url)
        if u.netloc == urlsplit(BASE).netloc and u.path.startswith("/steuern/") \
                and not u.path.endswith(".pdf"):
            url = f"{BASE}{u.path}"
            if url not in out:
                out.append(url)
    return out


def is_entry(url: str) -> bool:
    return bool(_ENTRY.match(urlsplit(url).path))


def parse_entry(html: bytes | str) -> dict | None:
    soup = soup_of(html)
    content = soup.find("section", id="Content") or soup
    title = content.find("h2", class_="PageTitle")
    title_text = clean(title.get_text(" ", strip=True)) if title else ""
    pdfs = [a for a in content.select(".coEluploads a[href]")
            if a["href"].lower().endswith(".pdf") and "Inhaltsverzeichnis" not in a["href"]]
    for a in pdfs:
        label = clean(a.get("title") or a.get_text(" ", strip=True))
        m = _VERSION.match(label)
        if m:
            return {
                "number": clean(m.group(1)),
                "date": first_date_iso(m.group(2)),
                "pdf_url": urljoin(BASE, a["href"]),
                "title": title_text or clean(m.group(1)),
            }
    # A few entries label the PDF with its title only ("§ 48 Nr. 3
    # Besteuerung von …"): the number is the page's own breadcrumb item, the
    # date the one in the file name ("048-03_2017-10-26.pdf").
    crumb = content.select_one(".RootlineNavigation .current") or soup.select_one(".RootlineNavigation .current")
    number = clean(crumb.get_text(" ", strip=True)) if crumb else ""
    if pdfs and _NUMBER.match(number):
        href = pdfs[0]["href"]
        m = _FILE_DATE.search(href)
        return {
            "number": number,
            "date": m.group(0) if m else first_date_iso(href.replace("_", " ")),
            "pdf_url": urljoin(BASE, href),
            "title": title_text or number,
        }
    # Pages without a document say "Das gewünschte Kapitel ist noch in
    # Bearbeitung" and are skipped.
    return None


class SoSteuerbuchScraper(SteuerKantonScraper):
    CANTON = "SO"
    ISSUER = "Steueramt des Kantons Solothurn"
    HANDBOOK = "Solothurner Steuerbuch"
    MAX_TOC_PAGES = 80

    def discover(self) -> Iterator[dict]:
        queue, seen, entries, fetched = [ROOT], {ROOT}, [], 0
        while queue and fetched < self.MAX_TOC_PAGES:
            page = queue.pop(0)
            fetched += 1
            try:
                found = links(self.get_ok(page).content)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, page, e)
                continue
            for url in found:
                if url in seen:
                    continue
                seen.add(url)
                (entries if is_entry(url) else queue).append(url)
        logger.info("[%s] %d entries", self.SOURCE_KEY, len(entries))
        for url in entries:
            try:
                parsed = parse_entry(self.get_ok(url).content)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            if parsed:
                yield self.stub_for(url, parsed)

    def stub_for(self, url: str, parsed: dict) -> dict:
        chapter = urlsplit(url).path.split("/")[2].replace("-", " ").capitalize()
        topics = [chapter]
        para = re.match(r"§\s*(\d+\w*)", parsed["number"])
        if para:
            topics.append(f"§ {para.group(1)} StG")
        return self.make_stub(
            title=parsed["title"], doc_number=f"SO StB {parsed['number']}", url=url,
            pdf_url=parsed["pdf_url"], date=parsed["date"], doc_type="weisung", topics=topics)
