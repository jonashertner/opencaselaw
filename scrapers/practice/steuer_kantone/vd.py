"""
VD — Directives, circulaires et instructions de l'Administration cantonale
des impôts (ACI) du canton de Vaud.
==========================================================================

No collection: the ACI's hub page "Formulaires, directives et barèmes"
lists, in accordions, the forms of every tax year, the barèmes, and among
them the documents that state practice: Directives ("Directive sur
l'estimation des titres non cotés…", "Directives - 21565"), circulaires
(files Circulaire_*.pdf), Notices d'instructions for withholding-tax
debtors, and the Instructions générales / complémentaires of the tax
return (21001, 21003, 21004, 21007), one file per tax year. The employer
page for withholding tax repeats some of them. Everything else (forms,
questionnaires, lists, barèmes, the old annual tax laws, the two external
legal opinions) is left out: _PRACTICE / _NOT_PRACTICE.

Identity: the ACI form number where the title carries one ("21001",
"21530-1"), else the title. The tax year in the file name ("21001_2025.pdf")
is the edition, so each year's Instructions keep their own row. PDFs are
static files under /fileadmin/user_upload/organisation/dfin/aci/fichiers_pdf/.

Date: printed at the end ("Lausanne, janvier 2026", "Lausanne, le 12 mars
2024"), so the whole text is searched; a month without a day gives the year.
French only.
"""
from __future__ import annotations

import re

from ..base import first_date_iso, month_year_year
from .common import Listing, ListingSteuerScraper, clean, doc_type_from_title

_HUB = "https://www.vd.ch/etat-droit-finances/impots/formulaires-directives-et-baremes"
_IS = "https://www.vd.ch/etat-droit-finances/impots/pour-les-employeurs/impot-a-la-source/retenue-dimpot-a-la-source"
_PDF = r"/aci/fichiers_pdf/[^/]+\.pdf$"
_PRACTICE = re.compile(
    r"^(?:Directives?\b|Modification de la directive|Circulaire|Notice d.instructions|Notice explicative|"
    r"Notice \d{4} relative|Instructions (?:générales|complémentaires)|Information concernant|"
    r"Guide de l.organisateur|Tableaux synoptiques|Barèmes et instructions concernant)", re.I)
_PRACTICE_FILE = re.compile(r"/(?:Circulaire|Directive)[^/]*\.pdf$", re.I)
_NOT_PRACTICE = r"avis_de_droit|Loi_annuelle|Procuration|demande de d[ée]lai"
_FORM_NO = re.compile(r"\s+-\s+(\d{5}(?:-\d+)?(?:\s*\w{1,3})?)\s*$")
_FILE_YEAR = re.compile(r"[_-](20\d\d)\.pdf$", re.I)
_DATELINE = re.compile(r"Lausanne,?\s+(?:le\s+)?([^\n]{4,30})")


class VdSteuerScraper(ListingSteuerScraper):
    CANTON = "VD"
    ISSUER = "Administration cantonale des impôts du canton de Vaud"
    HANDBOOK = "Directives et instructions de l'ACI"
    DEFAULT_DOC_TYPE = "weisung"
    LISTINGS = (
        Listing(_HUB, "fr", include=_PDF, exclude=_NOT_PRACTICE),
        Listing(_IS, "fr", include=_PDF, exclude=_NOT_PRACTICE, topics=("Impôt à la source",)),
    )

    @staticmethod
    def is_practice(title: str, href: str) -> bool:
        return bool(_PRACTICE.search(title) or _PRACTICE_FILE.search(href))

    def stubs_from(self, listing: Listing, links: list[dict]):
        keep = [ln for ln in links if self.is_practice(ln["title"], ln["href"])]
        for ln in keep:
            number, edition = self.number(ln["title"], ln["href"], ln["context"])
            yield self.make_stub(
                title=ln["title"], doc_number=number, url=listing.url, pdf_url=ln["href"],
                language="fr", date=edition, doc_type=doc_type_from_title(ln["title"], self.DEFAULT_DOC_TYPE),
                topics=listing.topics, refs_from=[ln["title"]], edition=edition)

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        m = _FILE_YEAR.search(href)
        edition = m.group(1) if m else ""
        if title.startswith("Barèmes et instructions concernant"):
            # The employers' brochure, one per year; numbered 21535 only in 2020.
            return "VD 21535", edition
        f = _FORM_NO.search(title)
        if f:
            return f"VD {clean(f.group(1))}", edition
        return f"VD {title}"[:200], edition

    def body_date(self, body_text: str) -> str:
        for m in _DATELINE.finditer(body_text):
            d = first_date_iso(m.group(1)) or month_year_year(m.group(1))
            if d:
                return d
        return ""
