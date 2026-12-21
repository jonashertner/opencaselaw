"""
FR — Pratique du Service cantonal des contributions (SCC) de Fribourg.
=====================================================================

No collection and no index: the SCC links its practice notes, instructions
and directives from the topic pages of www.fr.ch/impots, beside forms,
barèmes and calculators. Each link is a Drupal node ``/document/<nid>`` that
302-redirects to ``/sites/default/files/<YYYY-MM>/<file>.pdf``; the node
URL is the stable link and goes into pdf_url. The pages read here are the
ones that carry practice; on each, forms, barèmes, calculators, federal
(AFC) notices and lists are dropped by title (_NOT_PRACTICE).

Nothing is numbered: the title, without its edition marker ("Instructions
générales PM 2026", "Instructions impôt à la source dès 2027", "… - valable
du 01.01.2022 au 31.12.2023"), names the document, the marker is the
edition. Several editions are linked side by side and each keeps its row.

Dates: the documents print them inconsistently ("Dernière adaptation : 11
octobre 2023", "Valable à partir du 01.01.2027", "Etat au 1er janvier
2023", "Edition 2023") or not at all. Where none is printed, the year of the
upload folder the node redirects to (``files/2023-08/``) is used, and failing
that the edition year. French only (the German pages link the same files
for some topics).
"""
from __future__ import annotations

import re

from ..base import first_date_iso
from .common import Listing, ListingSteuerScraper, clean

_IMP = "https://www.fr.ch/impots/"
_DOC = r"/document/\d+$"
# Forms, barèmes, calculators, federal notices, lists and contracts.
_NOT_PRACTICE = (r"Bar[eè]me|Calculette|Calculez|[Ff]ormulaire|Form\.|^D[ée]claration|Demande|demande|Liste|"
                 r"Coefficients|Procuration|Questionnaire|Annexe relative|^DA-|S-167|Notice AFC|"
                 r"Aper[çc]u des CDI|Circulaire f[ée]d[ée]rale|Attestation|D[ée]compte|D[ée]lais|contrat|"
                 r"Guide d.utilisation|Calendrier|Extrait de la Loi|Bases l[ée]gales|FAQ|Pr[ée]avis|Annonce|"
                 r"^Annexe|Estimation des d[ée]penses|Situation individuelle|Explications|Taux|Word|Excel|xls|Infos PIS|rachat fictif")
_PAGES = (
    ("personnes-physiques/impot-des-personnes-physiques-themes-particuliers", "Personnes physiques"),
    ("personnes-physiques/activite-independante", "Activité indépendante"),
    ("personnes-physiques/taxation-selon-la-depense-personnes-physiques", "Imposition selon la dépense"),
    ("personnes-physiques/estimation-des-immeubles", "Estimation des immeubles"),
    ("personnes-physiques/fortune-a-letranger-personnes-physiques", "Fortune à l'étranger"),
    ("personnes-morales/impot-des-personnes-morales-generalites-et-documents", "Personnes morales"),
    ("impot-a-la-source/debiteurs-dune-prestation-imposable-dpi", "Impôt à la source"),
    ("impot-sur-les-gains-immobiliers/impot-sur-les-gains-immobiliers", "Impôt sur les gains immobiliers"),
    ("impot-sur-les-successions-et-les-donations/limpot-sur-les-donations-et-les-successions",
     "Impôt sur les successions et donations"),
    ("paiement-des-impots/payer-ses-impots-generalites-et-documents", "Perception"),
)
_EDITION = re.compile(
    r"\s*(?:-\s*)?(?:valable du .*|d[èe]s (?:le )?[\d.]+(?:\s+\d{4})?|\(?\d{4}(?:\s*[-/]\s*\d{4})?\)?)$", re.I)
_QUOTES = re.compile(r"[«»\"“”]")
_UPLOAD = re.compile(r"/files/(\d{4})-\d{2}/")
# The link text ends with the file type and size: "Gains de loterie PDF, 143.23k".
_SIZE = re.compile(r"\s*\b(?:PDF|XLSX?|XLSM|DOCX?)\s*,\s*[\d.,]+\s*[kKMG]B?\s*$")


class FrSteuerScraper(ListingSteuerScraper):
    CANTON = "FR"
    ISSUER = "Service cantonal des contributions du canton de Fribourg"
    HANDBOOK = "Pratique du Service cantonal des contributions"
    DEFAULT_DOC_TYPE = "weisung"
    LISTINGS = tuple(Listing(f"{_IMP}{path}", "fr", include=_DOC, exclude=_NOT_PRACTICE, topics=(topic,))
                     for path, topic in _PAGES)
    BODY_DATE_RX = (
        re.compile(r"Derni[èe]re (?:adaptation|mise à jour|modification)\s*:?\s*([^\n]{6,40})", re.I),
        re.compile(r"Valable (?:à partir du|dès le|dès)\s+([^\n]{6,30})", re.I),
        re.compile(r"Etat au\s+([^\n]{6,30})", re.I),
        re.compile(r"Fribourg, le\s+([^\n]{6,30})"),
    )

    def stubs_from(self, listing: Listing, links: list[dict]):
        for ln in links:
            ln["title"] = clean(_SIZE.sub("", ln["title"]))
        yield from super().stubs_from(listing, links)

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        base = clean(_QUOTES.sub(" ", title))
        edition = ""
        m = _EDITION.search(base)
        if m and m.start() > 0:
            edition = clean(m.group(0)).strip("-() ")
            base = clean(base[: m.start()])
        return f"FR {base}"[:200], edition

    def listing_date(self, title: str, context: str) -> str:
        m = re.search(r"\b(20\d\d|19\d\d)\b", title)
        return m.group(1) if m else ""

    # The date is printed anywhere (usually at the end): search the whole text.
    def body_date(self, body_text: str) -> str:
        for rx in self.BODY_DATE_RX:
            m = rx.search(body_text)
            if m:
                d = first_date_iso(m.group(1))
                if d:
                    return d
        return ""

    def get(self, url: str, **kw):
        r = super().get(url, **kw)
        self._last_url = r.url
        return r

    def _normalize(self, stub: dict, body_text: str) -> dict:
        doc = super()._normalize(stub, body_text)
        if not self.body_date(body_text):
            m = _UPLOAD.search(getattr(self, "_last_url", "") or "")
            if m and not stub.get("date"):
                doc["date"] = m.group(1)
        return doc
