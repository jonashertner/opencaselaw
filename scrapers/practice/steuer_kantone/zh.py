"""
ZH — Zürcher Steuerbuch (ZStB), Kantonales Steueramt Zürich.
============================================================

Index: the Steuerbuch page's "Datenbanksuche" is fed by an AEM flexdata JSON
(``…/steuerbuch/jcr:content/main/flexdatasearch.zhweb-flexdata.zhweb-cache.json
?page=N``, 25 rows a page, 162 rows on 2026-12-20): Thema, Titel,
ZStB-Nummer, "Dokument vom" and the entry page's path. Four rows carry no
ZStB number ("-" or empty): the Steuergesetz, the Steuerverordnung, the ESchG
and its Verordnung — statutes, already in the cantonal-laws corpus, skipped.

Entry page (``…/steuerbuch-definition/zstb-30-8.html``): a metadata block
(Thema, Unterthema, Titel, Erlassdatum, Gültig ab, ZStB-Nummer), a short
lead, and the PDF of the entry under "Download". The PDF is the text of
record and is what is stored; superseded editions are linked under "Ältere
…" with the link text ending "gültig bis <date>" and are stored as their own
rows (edition = the "gültig bis" date), so include_superseded finds them.

The ZStB number is the § of the StG the entry mainly concerns (30.8 → § 30
StG); it is added to topics as "§ 30 StG".
"""
from __future__ import annotations

import logging
import re
from typing import Iterator
from urllib.parse import urljoin

from ..base import first_date_iso
from .common import SteuerKantonScraper, clean, doc_type_from_title, soup_of

logger = logging.getLogger(__name__)

BASE = "https://www.zh.ch"
INDEX = f"{BASE}/de/steuern-finanzen/steuern/treuhaender/steuerbuch.html"
FLEX = (f"{BASE}/de/steuern-finanzen/steuern/treuhaender/steuerbuch/jcr:content/main/"
        "flexdatasearch.zhweb-flexdata.zhweb-cache.json")
_F = "recordfield-flexdataschema"
_NUM = re.compile(r"^\d+[a-z]?(?:\.\d+[a-z]?)*$")
_BIS = re.compile(r"g(?:ü|ue)ltig\s+bis\s+(.+)$", re.I)


def flex_rows(data: dict) -> list[dict]:
    """Rows of one flexdata page: {number, title, theme, date, url}. Statutes
    without a ZStB number are left out."""
    out = []
    for r in data.get("data") or []:
        num = clean(r.get(f"{_F}inputfzstb-nummer"))
        if not _NUM.match(num):
            continue
        out.append({
            "number": num,
            "title": clean(r.get(f"{_F}inputftitel")),
            "theme": clean(r.get(f"{_F}combin-left")),
            "date": first_date_iso(r.get(f"{_F}inputfdokument-vom") or ""),
            "url": urljoin(BASE, r.get("link") or ""),
        })
    return out


def parse_entry(html: bytes | str) -> dict:
    """Metadata and PDF links of one entry page."""
    soup = soup_of(html)
    main = soup.find("main") or soup
    lines = [clean(t) for t in main.get_text("\n").split("\n")]
    lines = [t for t in lines if t]
    meta: dict[str, str] = {}
    for key in ("Thema", "Unterthema", "Titel", "Erlassdatum", "Gültig ab", "ZStB-Nummer"):
        if key in lines:
            i = lines.index(key)
            if i + 1 < len(lines):
                meta[key] = lines[i + 1]
    current, older = None, []
    for a in main.find_all("a", href=True):
        href = a["href"]
        if ".pdf" not in href.lower():
            continue
        text = clean(a.get_text(" ", strip=True))
        text = re.sub(r"^Download\s+", "", text)
        text = re.sub(r"\s*PDF\s*\|.*$", "", text)
        pdf = urljoin(BASE, href)
        m = _BIS.search(text)
        if m:
            older.append({"pdf_url": pdf, "title": text, "until": clean(m.group(1))})
        elif current is None:
            current = {"pdf_url": pdf, "title": text}
    return {"meta": meta, "current": current, "older": older}


class ZhSteuerbuchScraper(SteuerKantonScraper):
    CANTON = "ZH"
    ISSUER = "Kantonales Steueramt Zürich"
    HANDBOOK = "Zürcher Steuerbuch"
    # Under the title: "(vom 22. Mai 2026)". Older versions (no Erlassdatum
    # on the page for them) get their date from here.
    BODY_DATE_RX = (re.compile(r"\(vom\s+(\d{1,2}\.\s*[A-Za-zÄÖÜäöü]+\s+\d{4})\)"),)

    def discover(self) -> Iterator[dict]:
        rows: list[dict] = []
        page, pages = 1, 1
        while page <= pages:
            data = self.get_ok(f"{FLEX}?page={page}").json()
            pages = int(data.get("numberOfResultPages") or 1)
            rows += flex_rows(data)
            page += 1
        logger.info("[%s] %d entries in the index", self.SOURCE_KEY, len(rows))
        for row in rows:
            try:
                entry = parse_entry(self.get_ok(row["url"]).content)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, row["url"], e)
                continue
            yield from self.stubs_for(row, entry)

    def stubs_for(self, row: dict, entry: dict) -> Iterator[dict]:
        meta = entry["meta"]
        number = f"ZStB Nr. {row['number']}"
        title = meta.get("Titel") or row["title"]
        para = row["number"].split(".")[0]
        topics = [row["theme"], meta.get("Unterthema", ""), f"§ {para} StG"]
        date = first_date_iso(meta.get("Erlassdatum", "")) or row["date"]
        if entry["current"]:
            yield self.make_stub(
                title=title, doc_number=number, url=row["url"],
                pdf_url=entry["current"]["pdf_url"], date=date,
                doc_type=doc_type_from_title(title, "weisung"), topics=topics)
        for old in entry["older"]:
            yield self.make_stub(
                title=old["title"], doc_number=number, url=row["url"],
                pdf_url=old["pdf_url"], date="", edition=f"bis {old['until']}",
                doc_type=doc_type_from_title(old["title"], "weisung"),
                topics=[*topics, "nicht mehr in Kraft"])
