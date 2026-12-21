"""
GR — Praxisfestlegungen der Steuerverwaltung Graubünden.
========================================================

Six topic pages under …/stv/dokumentation/praxis/Seiten/ (Einkommens- und
Vermögenssteuer, Gewinn- und Kapitalsteuer, Grundstückgewinnsteuer, Verfahren,
Steuererlass, Bezug/Sicherung; "Steuerbefreiung" has text only), in German
and Italian (``/IT/istituzioni/amministrazione/…``, files ``<code>-i.pdf``).
Each is a table: Erlass | Bestimmung | Titel | Info, one row per
Praxisfestlegung, the PDF named by its code ("041-01.pdf", "022-01-a-01.pdf",
which is the StG article it comments on; a few files carry a name instead,
"korrektursaetze-fuer-die-geldentwertung.pdf", and are numbered by title). The row's Erlass and Bestimmung
("StG", "Art. 41 Abs.1") go into topics. Files are replaced in place; no past
versions are kept. The Italian pages also link some German files (no
"-i"); those are the German document and are taken from the German page only.
"""
from __future__ import annotations

import re

from .common import Listing, ListingSteuerScraper, clean

_DE = "https://www.gr.ch/DE/institutionen/verwaltung/dfg/stv/dokumentation/praxis/Seiten/"
_IT = "https://www.gr.ch/IT/istituzioni/amministrazione/dfg/stv/dokumentation/praxis/Seiten/"
_PAGES = ("einkommens_und_vermoegenssteuer", "gewinn_und_kapitalsteuer", "grundstueckgewinnsteuer",
          "verfahren", "steuererlass", "bezug_sicherung")
_CODE = re.compile(r"/(\d{2,3}[a-z]?(?:-[\w]+)*?)(?:-i)?\.pdf$", re.I)
_ROW_REF = re.compile(r"^([A-Z][A-Za-z]{1,6})\s+((?:Art\.?|art\.?)\s*\d+\w*(?:\s*(?:Abs|cpv|al|lit|let|Ziff)\.?\s*\w+)*)")


class GrSteuerScraper(ListingSteuerScraper):
    CANTON = "GR"
    ISSUER = "Steuerverwaltung Graubünden"
    HANDBOOK = "Praxisfestlegungen"
    DEFAULT_DOC_TYPE = "weisung"
    LISTINGS = (
        *(Listing(f"{_DE}{p}.aspx", "de", include=r"/praxis/.*\.pdf$") for p in _PAGES),
        *(Listing(f"{_IT}{p}.aspx", "it", include=r"/praxis/.*-i\.pdf$") for p in _PAGES),
    )

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        m = _CODE.search(href)
        if m:
            return f"GR Praxisfestlegung {m.group(1)}", ""
        return f"GR {title}"[:200], ""

    def extra_topics(self, title: str, href: str, context: str) -> list[str]:
        m = _ROW_REF.match(clean(context))
        if not m:
            return []
        art = re.sub(r"^art\.?\s*", "Art. ", m.group(2), flags=re.I)
        return [f"{art} {m.group(1)}"]
