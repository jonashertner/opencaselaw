"""
LU — Luzerner Steuerbuch, Dienststelle Steuern des Kantons Luzern.
==================================================================

steuerbuch.lu.ch publishes the Steuerbuch as one HTML page per entry and an
XML sitemap (``/xmlsitemap``, ~390 URLs on 2026-12-20). Entries sit at
``/band<N>/<topic>/<entry>`` (and ``…/<topic>/anhang/<entry>`` for annexes);
band and topic pages are tables of contents and are skipped.

Entry page: the breadcrumb names band ("Band 1"), section ("Weisungen StG:
Einkommenssteuer") and entry ("§ 40 Nr. 1: Schuldzinsen"); the entry's date
("01.01.2024", the Stand of the entry) stands between the breadcrumb and the
<h1>; the text is in the ``div.textPortlet`` blocks. The Steuerbuch cites
itself as "LU StB Bd. 1 Weisungen StG § 40 Nr. 1"; that is the doc_number.

Past versions: steuerbuch.lu.ch/Archiv keeps full yearly snapshots of each
band since 2014 as downloads; they are not taken (current text only).
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urlsplit

from ..base import first_date_iso
from .common import SteuerKantonScraper, clean, doc_type_from_title, html_text, soup_of

logger = logging.getLogger(__name__)

BASE = "https://steuerbuch.lu.ch"
SITEMAP = f"{BASE}/xmlsitemap"
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_ENTRY_NUM = re.compile(r"^((?:§§?|Art\.)\s*[\d\w.\s/-]*?\bNr\.?\s*[\d\w.]+)\s*:\s*(.+)$")
# An entry that only points elsewhere ("siehe steuern.lu.ch (Publikationen >
# Steuereinheiten / Tarife)") has no text of its own and is skipped.
_POINTER = re.compile(r"^siehe\b", re.I)
_DATE = re.compile(r"\b\d{2}\.\d{2}\.\d{4}\b")


def entry_urls(sitemap_xml: str) -> list[str]:
    """Entry pages (depth >= 3 below the host); band and topic pages dropped."""
    out = []
    for loc in _LOC.findall(sitemap_xml):
        path = urlsplit(loc).path.strip("/")
        parts = path.split("/")
        if len(parts) >= 3 and re.match(r"band\d", parts[0], re.I):
            out.append(loc)
    return out


def parse_entry(html: bytes | str) -> dict | None:
    soup = soup_of(html)
    crumbs = [clean(a.get_text(" ", strip=True))
              for a in soup.select(".breadcrumb a.breadcrumb__link")]
    h1 = soup.find("h1", id="pageTitle") or soup.find("h1")
    blocks = soup.select("div.textPortlet")
    if not blocks or len(crumbs) < 3:
        return None
    body = "\n".join(html_text(b) for b in blocks).strip()
    if not body or (len(body) < 200 and _POINTER.match(body)):
        return None
    # The Stand: a bare date text node right before the <h1>.
    date = ""
    if h1 is not None:
        for prev in h1.find_all_previous(string=True, limit=12):
            m = _DATE.search(prev)
            if m:
                date = first_date_iso(m.group(0))
                break
    return {
        "band": crumbs[1] if len(crumbs) > 1 else "",
        "section": crumbs[2] if len(crumbs) > 2 else "",
        "entry": crumbs[-1],
        "h1": clean(h1.get_text(" ", strip=True)) if h1 else "",
        "date": date,
        "body": body,
    }


def doc_number(parsed: dict) -> tuple[str, str]:
    """('LU StB Bd. 1 Weisungen StG § 40 Nr. 1', 'Schuldzinsen')."""
    band = re.sub(r"^Band\s*", "Bd. ", parsed["band"])
    series = parsed["section"].split(":")[0].strip()
    m = _ENTRY_NUM.match(parsed["entry"])
    if m:
        return clean(f"LU StB {band} {series} {m.group(1)}"), clean(m.group(2))
    return clean(f"LU StB {band} {series}: {parsed['entry']}"), parsed["h1"] or parsed["entry"]


class LuSteuerbuchScraper(SteuerKantonScraper):
    CANTON = "LU"
    ISSUER = "Dienststelle Steuern des Kantons Luzern"
    HANDBOOK = "Luzerner Steuerbuch"

    def discover(self) -> Iterator[dict]:
        urls = entry_urls(self.get_ok(SITEMAP).text)
        logger.info("[%s] %d entry pages in the sitemap", self.SOURCE_KEY, len(urls))
        for url in urls:
            try:
                parsed = parse_entry(self.get_ok(url).content)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            if parsed is None:
                continue
            yield self.stub_for(url, parsed)

    def stub_for(self, url: str, parsed: dict) -> dict:
        number, title = doc_number(parsed)
        series, _, section = parsed["section"].partition(":")
        topics = [section.strip()]
        # "Weisungen StG § 40 Nr. 1" comments on § 40 StG; GGStG, HStG, … alike.
        law = re.search(r"Weisungen\s+([A-Za-z]+G)\b", series)
        para = re.search(r"§§?\s*(\d+[a-z]?)", number)
        if law and para:
            topics.append(f"§ {para.group(1)} {law.group(1)}")
        return self.make_stub(
            title=title, doc_number=number, url=url, date=parsed["date"],
            doc_type=doc_type_from_title(parsed["section"] + " " + title, "weisung"),
            body_text=parsed["body"], topics=topics)
