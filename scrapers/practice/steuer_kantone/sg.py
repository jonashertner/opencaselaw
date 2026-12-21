"""
SG — St. Galler Steuerbuch, Kantonales Steueramt St. Gallen.
============================================================

The Steuerbuch follows the Steuergesetz: an entry "StB 39 Nr. 7" is the
seventh Weisung on Art. 39 StG. One page,
``…/steuerbuch/inhaltsverzeichnis.html``, lists every entry (243 on
2026-12-20) in eleven tables, one per chapter of the StG ("Art. 29 - 52 StG
- Einkommenssteuer"); a row is the number ("StB 039 Nr. 7") and the title,
both linking the entry's PDF under ``/content/dam/sgch/…/steuerbuch/``.
The book's front matter in the first table (Inhaltsverzeichnis,
Stichwortverzeichnis, organisation charts A–D, S) is left out.

Each PDF prints its number, its Stand as a date standing alone on a line of
the page head ("01.07.2011") and the edition it replaced ("ersetzt
01.09.2003"); the Stand is the date. Entries are replaced in place, so
``revision`` (URL plus date) re-fetches a re-issued entry. The archive page
(``…/steuerbuch/archiv.html``) keeps the PDFs of repealed entries ("StB 33
Nr. 2 … Bereinigung (aufgehoben per 1. Juli 2017)"); they are taken as
edition "aufgehoben" with their note in topics.

robots.txt disallows ``/content/`` for every crawler, the path every
Steuerbuch PDF is served from (the HTML pages are allowed). The source is
registered as experimental until that is settled.
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urljoin

from .common import SteuerKantonScraper, clean, soup_of

logger = logging.getLogger(__name__)

BASE = "https://www.sg.ch"
TOC = f"{BASE}/steuern-finanzen/steuern/steuerbuch/inhaltsverzeichnis.html"
ARCHIVE = f"{BASE}/steuern-finanzen/steuern/steuerbuch/archiv.html"
_NUM = re.compile(r"^StB\s+0*(\d+)\s*([a-z]*)\s+Nr\.\s*(\d+[a-z]?)$")


def norm_number(text: str) -> tuple[str, str] | None:
    """('StB 39 Nr. 7', 'Art. 39 StG') from 'StB 039 Nr. 7'; None for the
    front matter ('A', 'Inhaltsverzeichnis')."""
    m = _NUM.match(clean(text))
    if not m:
        return None
    art = f"{m.group(1)}{m.group(2)}"
    return f"StB {art} Nr. {m.group(3)}", f"Art. {art} StG"


def parse_toc(html: bytes | str) -> list[dict]:
    """[{number, article, title, href, chapter}] of the table of contents."""
    soup = soup_of(html)
    out = []
    for table in soup.select("table.handbuch"):
        head = table.find_previous(["h2", "h3", "h4"])
        chapter = clean(head.get_text(" ", strip=True)) if head else ""
        for tr in table.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) < 2:
                continue
            num = norm_number(tds[0].get_text(" ", strip=True))
            a = tr.find("a", href=True)
            if num is None or a is None or ".pdf" not in a["href"]:
                continue
            out.append({"number": num[0], "article": num[1],
                        "title": clean(tds[1].get_text(" ", strip=True)) or num[0],
                        "href": urljoin(BASE, a["href"]), "chapter": chapter})
    return out


def parse_archive(html: bytes | str) -> list[dict]:
    """[{number, article, href, date, note}] of the repealed entries."""
    soup = soup_of(html)
    out = []
    for tr in soup.find_all("tr"):
        cells = [clean(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        a = tr.find("a", href=re.compile(r"\.pdf"))
        if len(cells) < 2 or a is None:
            continue
        num = norm_number(cells[1])
        if num is None:
            continue
        out.append({"number": num[0], "article": num[1], "href": urljoin(BASE, a["href"]),
                    "date": cells[0], "note": cells[-1]})
    return out


class SgSteuerbuchScraper(SteuerKantonScraper):
    CANTON = "SG"
    ISSUER = "Kantonales Steueramt St. Gallen"
    HANDBOOK = "St. Galler Steuerbuch"
    DEFAULT_DOC_TYPE = "weisung"
    # The Stand: a date alone on a line of the page head ("01.07.2011"),
    # not the "ersetzt 01.09.2003" line beside it.
    BODY_DATE_RX = (re.compile(r"(?m)^[ \t]*(\d{2}\.\d{2}\.\d{4})[ \t]*$"),)
    BODY_DATE_CHARS = 600

    def discover(self) -> Iterator[dict]:
        entries = parse_toc(self.get_ok(TOC).content)
        logger.info("[%s] %d entries in the table of contents", self.SOURCE_KEY, len(entries))
        for e in entries:
            yield self.make_stub(
                title=e["title"], doc_number=f"SG {e['number']}", url=TOC, pdf_url=e["href"],
                topics=[e["chapter"], e["article"]])
        try:
            repealed = parse_archive(self.get_ok(ARCHIVE).content)
        except Exception as ex:
            logger.warning("[%s] archive: %s", self.SOURCE_KEY, ex)
            return
        for e in repealed:
            yield self.make_stub(
                title=f"{e['number']} (aufgehoben)", doc_number=f"SG {e['number']}",
                url=ARCHIVE, pdf_url=e["href"], edition="aufgehoben",
                topics=[e["article"], "nicht mehr in Kraft", e["note"]])

    def _normalize(self, stub: dict, body_text: str) -> dict:
        doc = super()._normalize(stub, body_text)
        if stub.get("edition") == "aufgehoben":
            # The archive table names no title; the PDF prints it below its
            # number, Stand and "ersetzt" lines.
            printed = head_title(body_text)
            if printed:
                doc["title"] = f"{printed} (aufgehoben)"
        return doc


_HEAD_NOISE = re.compile(r"^(?:StB\s.*|-\s*\d+\s*-|ersetzt\b.*|\d{2}\.\d{2}\.\d{4}|)$")


def head_title(body_text: str) -> str:
    """The entry's title from the head of its PDF text: the first line that
    is not its number, a date, a page number or the "ersetzt" note."""
    for line in body_text[:800].splitlines():
        line = clean(line)
        if line and not _HEAD_NOISE.match(line):
            return line
    return ""
