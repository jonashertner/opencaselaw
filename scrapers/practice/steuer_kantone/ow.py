"""
OW — Dienstanleitungen, Weisungen und Merkblätter der Steuerverwaltung
Obwalden.
======================================================================

The Steuerverwaltung's publication page ("Steuergesetz, Vollziehungsverordnung,
Ausführungsbestimmungen, Dienstanleitung, Weisungen und Merkblätter",
``/_rtr/publikation_26122``) links three document lists: Dienstanleitungen DA
(``publikation_147``), Weisungen (``publikation_279``) and Merkblätter
(``publikation_3972``). Each is a table, one row per PDF, the link
``/_doc/<id>`` redirecting to ``/_docn/<id>/<file>.pdf``. The topic pages
(``/steuern/<id>``) link a few of the same files again; the three lists are
the complete set. The statutes and Ausführungsbestimmungen are on gdb.ow.ch
(the cantonal-law corpus).

Numbering: a Dienstanleitung is "DA 07/2025": the two-digit number is its
place in the series, the year its edition; a new edition replaces the old one
("DA 07/2025 … (ersetzt DA 7/2018)") under a new ``/_doc/`` id, and the old
one is not kept online. doc_number is "OW DA 07", so an edition replaces the
row and search_practice shows the newest; the edition year stays in the
title. A DA prints the StG article it implements at its head ("Dienstanleitung
zum Steuergesetz / Art. 159 Abs. 4 Bst. b StG"), which goes into topics, and
its date under the title ("DA 19/2001 vom 31. August 2001", "DA 11/2026 vom
August 2026"). Merkblätter are numbered by title ("2007 Merkblatt N1 …":
"OW Merkblatt N1"); two exist in English as well ("… EN").

Licence: the Impressum reserves rights and asks for written consent to
reproduce; DAs, Weisungen and Merkblätter are official texts (Art. 5 URG).
robots.txt is empty.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

from ..base import month_year_year
from .common import Listing, ListingSteuerScraper, clean, doc_type_from_title

_PUB = "https://www.ow.ch/_rtr/publikation_"
_DA = re.compile(r"^DA\s*(\d{1,2})[\s/_]+(\d{4})[\s_]*(.*)$")
_MB = re.compile(r"^(?:(\d{4})\s+)?Merkblatt\s+([A-Z]{1,2}\d)\b\s*(.*)$")
_LANG = re.compile(r"\s+(DE|EN|FR|IT)$")
# Head of a DA: "Dienstanleitung zum Steuergesetz  Art. 159 Abs. 4 Bst. b StG",
# "Art. 145 / 159 StG", "Art. 22/24/25 StG   Art. 20/22 DBG", "Art. 144/157".
_HEAD = "Dienstanleitung zum Steuergesetz"
_HEAD_ART = re.compile(r"Art\.\s*((?:\d+[a-z]?\s*/\s*)*\d+[a-z]?)((?:\s+(?:Abs|Bst|lit|Ziff)\.\s*\w+)*)"
                       r"\s*(StG|DBG|StHG)?")


def ow_entry(title: str) -> dict:
    """number, edition, title, language of one listed document."""
    title = clean(title.replace("_", " "))
    lang = "de"
    m = _LANG.search(title)
    if m:
        lang = m.group(1).lower()
        title = title[: m.start()]
    m = _DA.match(title)
    if m:
        num = f"{int(m.group(1)):02d}"
        return {"number": f"OW DA {num}", "edition": m.group(2),
                "title": f"DA {num}/{m.group(2)} {m.group(3)}".strip(), "lang": lang}
    m = _MB.match(title)
    if m:
        return {"number": f"OW Merkblatt {m.group(2)}", "edition": m.group(1) or "",
                "title": f"Merkblatt {m.group(2)} {m.group(3)}".strip(), "lang": lang}
    base = re.sub(r"^\d{4}\s+", "", title)
    return {"number": f"OW {base}"[:200], "edition": "", "title": base, "lang": lang}


def head_articles(body_text: str) -> list[str]:
    """The articles a Dienstanleitung names at its head, "Art. 144/157" →
    ["Art. 144 StG", "Art. 157 StG"]; a bare article is one of the StG."""
    text = clean(body_text[:1200])
    i = text.find(_HEAD)
    if i < 0:
        return []
    out: list[str] = []
    for m in _HEAD_ART.finditer(text[i + len(_HEAD): i + len(_HEAD) + 160]):
        law = m.group(3) or "StG"
        nums = re.split(r"\s*/\s*", m.group(1))
        refs = ([f"Art. {nums[0]}{m.group(2)} {law}"] if len(nums) == 1
                else [f"Art. {n} {law}" for n in nums])
        out += [r for r in refs if r not in out]
    return out


class OwSteuerScraper(ListingSteuerScraper):
    CANTON = "OW"
    ISSUER = "Kantonale Steuerverwaltung Obwalden"
    HANDBOOK = "Dienstanleitungen, Weisungen und Merkblätter"
    LISTINGS = (
        Listing(_PUB + "147", include=r"/_doc/\d+$", doc_type="weisung", topics=("Dienstanleitung",)),
        Listing(_PUB + "279", include=r"/_doc/\d+$", doc_type="weisung"),
        Listing(_PUB + "3972", include=r"/_doc/\d+$", doc_type="merkblatt"),
    )
    BODY_DATE_RX = (
        re.compile(r"\bDA\s*\d{1,2}/\d{4}\s+vom\s+(\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"),
        re.compile(r"\b(?:Stand|[Vv]om)\s*:?\s*(\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"),
    )
    BODY_DATE_CHARS = 800
    _DA_MONTH = re.compile(r"\bDA\s*\d{1,2}/\d{4}\s+vom\s+([A-Za-zäöü]+\s+\d{4})")

    def body_date(self, body_text: str) -> str:
        found = super().body_date(body_text)
        if found:
            return found
        m = self._DA_MONTH.search(body_text[: self.BODY_DATE_CHARS])
        return month_year_year(m.group(1)) if m else ""

    def stubs_from(self, listing: Listing, links: list[dict]) -> Iterator[dict]:
        for ln in links:
            e = ow_entry(ln["title"])
            yield self.make_stub(
                title=e["title"], doc_number=e["number"], url=listing.url, pdf_url=ln["href"],
                language=e["lang"], date=e["edition"] if e["number"].startswith("OW DA") else "",
                doc_type=listing.doc_type or doc_type_from_title(e["title"], "merkblatt"),
                topics=listing.topics)

    def _normalize(self, stub: dict, body_text: str) -> dict:
        doc = super()._normalize(stub, body_text)
        for ref in head_articles(body_text):
            if ref not in doc["topics"]:
                doc["topics"] = [*doc["topics"], ref]
        return doc

