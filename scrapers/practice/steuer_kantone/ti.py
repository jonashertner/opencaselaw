"""
TI — Circolari e comunicazioni di prassi, Divisione delle contribuzioni.
=======================================================================

Two index pages on www4.ti.ch (Dipartimento delle finanze e dell'economia):

* ``circolari-attuale``: the circolari in force, one ``<li>`` each, "Circolare
  n. 26/2023 Deposito Sostituisce la circolare n. 26/2020". The number is
  kept across re-issues (n. 26/2020 → n. 26/2023), the year changes, and the
  page lists only the edition in force. doc_number is the series ("TI
  Circolare n. 26"), the year the edition, so each edition keeps its own row
  and search_practice collapses to the newest. The sentence after the title
  ("Abroga / Sostituisce / Modifica / Aggiorna / Annulla …") names the
  edition it replaces and goes into topics.
* ``comunicazioni-di-prassi``: dated, unnumbered practice notes ("20.06.2023
  Trattamento fiscale …"); the date names them ("TI Prassi 2023-06-20").

PDFs live under /fileadmin/DFE/DC/DOC-CIRC|DOC-PRASSI|DOC-IF/; file names
follow no single scheme and are not used as keys. Every page of a circolare
prints its date in the running header ("Divisione delle contribuzioni …
01.01.2023"), which BODY_DATE_RX reads; older ones print "Bellinzona,
gennaio 2003" and keep the year. Italian only. The host refuses the
production server's IP range: requests go through TI_PROXY when set.
"""
from __future__ import annotations

import re

from ..base import first_date_iso
from .common import Listing, ListingSteuerScraper, clean

_BASE = "https://www4.ti.ch/dfe/dc/basi-legali/"
_CIRC = re.compile(r"^Circolare\s+n\.?\s*°?\s*(\d+)\s*/\s*(\d{4})\s*(.*)$", re.I)
_REPLACES = re.compile(r"\s+((?:Abroga|Sostituisce|Modifica|Aggiorna|Annulla)\b.*)$")
_PRASSI = re.compile(r"^(\d{1,2}\.\d{1,2}\.\d{4})\s+(.*)$")
# "Art. 37 e 38 LT": the pair form common.article_refs does not split.
_ART_PAIR = re.compile(r"\bArt\.?\s*(\d+[a-z]?)\s+e\s+(\d+[a-z]?)\s+(LT|LIFD)\b", re.I)


class TiSteuerScraper(ListingSteuerScraper):
    CANTON = "TI"
    ISSUER = "Divisione delle contribuzioni del Cantone Ticino"
    HANDBOOK = "Circolari e prassi"
    DEFAULT_DOC_TYPE = "kreisschreiben"
    LISTINGS = (
        Listing(f"{_BASE}circolari/circolari-attuale", "it", include=r"/fileadmin/DFE/DC/.*\.pdf$",
                text_include=r"^Circolare", doc_type="kreisschreiben"),
        Listing(f"{_BASE}comunicazioni-di-prassi", "it", include=r"/fileadmin/DFE/DC/.*\.pdf$",
                text_include=r"^\d{1,2}\.\d{1,2}\.\d{4}\s", topics=("Comunicazioni della prassi",),
                doc_type="mitteilung"),
    )
    # Running header of the circolari since ~2019 ("Divisione delle
    # contribuzioni … 6501 Bellinzona … 01.05.2024"): the first dd.mm.yyyy on
    # the page. Older ones print only "Bellinzona, luglio 2009" (the year is
    # already the stub's date).
    BODY_DATE_RX = (re.compile(r"\b(\d{1,2}\.\d{1,2}\.\d{4})\b"),)
    BODY_DATE_CHARS = 500

    @staticmethod
    def split_title(title: str) -> tuple[str, str]:
        """('Circolare n. 1/2024 Usufrutto …', 'Abroga la circolare n. 1/2003')."""
        m = _REPLACES.search(title)
        if not m:
            return clean(title), ""
        return clean(title[: m.start()]), clean(m.group(1))

    def stubs_from(self, listing: Listing, links: list[dict]):
        for ln in links:
            title, note = self.split_title(ln["title"])
            m = _CIRC.match(title)
            p = _PRASSI.match(title)
            if m:
                number, edition = f"TI Circolare n. {int(m.group(1))}", m.group(2)
                date = edition
            elif p:
                date = first_date_iso(p.group(1))
                number, edition = f"TI Prassi {date}", ""
                title = clean(p.group(2))
            else:
                continue
            yield self.make_stub(
                title=title, doc_number=number, url=listing.url, pdf_url=ln["href"],
                language="it", date=date, doc_type=listing.doc_type,
                topics=[*listing.topics, note, *self.pair_refs(title)], refs_from=[title],
                edition=edition)

    @staticmethod
    def pair_refs(title: str) -> list[str]:
        return [f"Art. {n} {m.group(3)}" for m in _ART_PAIR.finditer(title) for n in m.group(1, 2)]
