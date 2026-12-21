"""
TG — Thurgauer Steuerpraxis, Steuerverwaltung des Kantons Thurgau.
==================================================================

steuerpraxis.tg.ch (a Confluence "Scroll Sites" export) publishes the whole
handbook as dated snapshots, ``/steuerpraxis/<YYYY-MM>/<page>``; every
snapshot since 2023-07 stays online (seven on 2026-12-20, ~550 pages each).
The sitemap (robots.txt → sitemap index → one sitemap) lists them all.

Only the newest snapshot is read. Its entries are the pages whose slug starts
``stp-`` (in force) or ``entfallen-stp-`` (withdrawn, kept under "Entfallene
Weisungen"); chapter and § placeholder pages are tables of contents. The
entry's <h1> is "StP 10 Nr. 1 Progressionsvorbehalt": "StP <§> Nr. <n>" is
the citation and names the § of the Thurgau StG commented on. The text is
the page's <article>, without its "Ältere Versionen" attachment table (old
scanned PDFs of the loose-leaf edition, not taken).

Entries carry no date of their own; the snapshot ("Stand 2026-09") is put in
topics and its year in date.
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urlsplit

from .common import SteuerKantonScraper, clean, html_text, soup_of

logger = logging.getLogger(__name__)

BASE = "https://steuerpraxis.tg.ch"
SITEMAP_INDEX = f"{BASE}/sitemap.xml"
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_SNAP = re.compile(r"/steuerpraxis/(\d{4}-\d{2})/([^/?#]+)$")
_STP = re.compile(r"^(?:(Entfallen)\s*[:\-–]?\s*)?(StP\s+\d+[a-z]?\s+Nr\.?\s*\d+[a-z]?)\s*(.*)$", re.I)


def latest_entries(sitemap_xml: str) -> tuple[str, list[str]]:
    """(newest snapshot, its entry URLs)."""
    by_snap: dict[str, list[str]] = {}
    for loc in _LOC.findall(sitemap_xml):
        m = _SNAP.search(urlsplit(loc).path)
        if not m:
            continue
        snap, slug = m.groups()
        if slug.startswith(("stp-", "entfallen-stp-")):
            by_snap.setdefault(snap, []).append(loc)
    if not by_snap:
        return "", []
    snap = max(by_snap)
    return snap, by_snap[snap]


def parse_entry(html: bytes | str) -> dict | None:
    soup = soup_of(html)
    h1 = soup.find("h1")
    art = soup.find("article") or soup.find(id="content")
    if h1 is None or art is None:
        return None
    heading = clean(h1.get_text(" ", strip=True))
    for h in art.find_all(["h1"]):
        h.decompose()
    # The "Ältere Versionen" attachment table and the breadcrumb are not text.
    for hd in art.find_all(["h2", "h3", "h4", "strong", "p", "div"]):
        if clean(hd.get_text(" ", strip=True)) == "Ältere Versionen":
            for sib in list(hd.find_all_next()):
                sib.decompose()
            hd.decompose()
            break
    for el in art.select("nav, .breadcrumbs, [aria-label=Breadcrumbs]"):
        el.decompose()
    body = html_text(art)
    body = re.sub(r"^Breadcrumbs\n", "", body)
    m = _STP.match(heading)
    if not m:
        return None
    return {
        "withdrawn": bool(m.group(1)),
        # One heading is spelled "Stp 76 Nr. 1" (2026-09).
        "number": re.sub(r"^stp\b", "StP", clean(m.group(2)), flags=re.I),
        "title": clean(m.group(3)) or heading,
        "body": body,
    }


class TgSteuerpraxisScraper(SteuerKantonScraper):
    CANTON = "TG"
    ISSUER = "Steuerverwaltung des Kantons Thurgau"
    HANDBOOK = "Thurgauer Steuerpraxis"

    def discover(self) -> Iterator[dict]:
        index = self.get_ok(SITEMAP_INDEX).text
        xml = "\n".join(self.get_ok(u).text for u in _LOC.findall(index))
        snap, urls = latest_entries(xml)
        logger.info("[%s] snapshot %s: %d entries", self.SOURCE_KEY, snap, len(urls))
        for url in urls:
            try:
                parsed = parse_entry(self.get_ok(url).content)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            if parsed and parsed["body"]:
                yield self.stub_for(url, snap, parsed)

    def stub_for(self, url: str, snap: str, parsed: dict) -> dict:
        para = re.search(r"StP\s+(\d+[a-z]?)", parsed["number"], re.I).group(1)
        topics = [f"Stand {snap}", f"§ {para} StG"]
        if parsed["withdrawn"]:
            topics.append("entfallen")
        return self.make_stub(
            title=parsed["title"], doc_number=f"TG {parsed['number']}", url=url,
            date=snap[:4], doc_type="weisung", body_text=parsed["body"], topics=topics)
