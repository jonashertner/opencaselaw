"""
JU — Circulaires, instructions et guides du Service des contributions (CTR)
de la République et Canton du Jura.
=========================================================================

No collection: the CTR's pages under jura.ch/fr/Autorites/Administration/
DFI/CTR link their documents in ``ul.docsBox`` lists beside forms and
barèmes. Read here: the service's home page (the current Guides for natural
and legal persons, the complementary guides for the self-employed and
farmers, the Mémento fiscal), the withholding-tax page (the Circulaires
"sur l'imposition à la source …", the Communication aux employeurs, the
information sheet for persons taxed at source), the securities-valuation
page (the Instructions, current and pre-2008), the salary-certificate page
(the directive for communes and parishes; the federal CSI guide and FAQ it
also links are not the canton's) and the legal-persons page (intercantonal
allocation examples). The AFC's federal circulars are left out.

PDFs sit at hashed paths ``/Htdocs/Files/v/<sha256>.pdf/<slug>.pdf``; a
re-upload changes the hash. Nothing is numbered: the title without its
edition ("Guide 2026 pour les personnes morales" → "Guide pour les personnes
morales", "2026"; "Instructions applicables dès le 1er janvier 2008") names
the document. Dates: "Valable dès le 1er janvier 2027" under the title, or
"Delémont, le …"; else the edition year. French only. jura.ch refuses the
production server's IP range: JU_PROXY.
"""
from __future__ import annotations

import re

from .common import Listing, ListingSteuerScraper, clean

_CTR = "https://www.jura.ch/fr/Autorites/Administration/DFI/CTR"
_PDF = r"/Htdocs/Files/.*\.pdf"
_EDITIONS = (
    re.compile(r"\s*-?\s*(?:Edition|[ÉE]dition|Mise à jour)\s+(\d{4}(?:-\d{4})?)", re.I),
    re.compile(r"\s+(?:valables?|applicables?)\s+((?:dès|jusqu.au)\s+(?:le\s+)?[\w.\s]*?\d{4})", re.I),
    re.compile(r"\s+(\d{4})(?=\s|$)"),
)


class JuSteuerScraper(ListingSteuerScraper):
    CANTON = "JU"
    ISSUER = "Service des contributions de la République et Canton du Jura"
    HANDBOOK = "Circulaires et guides du Service des contributions"
    DEFAULT_DOC_TYPE = "weisung"
    LISTINGS = (
        Listing(f"{_CTR}.html", "fr", include=_PDF, text_include=r"^(?:Guide|M[ée]mento)",
                exclude=r"allemand", doc_type="wegleitung"),
        Listing(f"{_CTR}/Impots-speciaux/Impot-a-la-source/Impot-a-la-source.html", "fr", include=_PDF,
                text_include=r"^(?:Circulaire sur|Communication aux employeurs|Informations destinées)",
                exclude=r"AFC", topics=("Impôt à la source",)),
        Listing(f"{_CTR}/Impots-speciaux/Estimation-des-titres/Estimation-des-titres.html", "fr",
                include=_PDF, text_include=r"^Instructions", topics=("Estimation des titres non cotés",)),
        Listing(f"{_CTR}/Personnes-physiques/Certificat-de-salaire.html", "fr", include=_PDF,
                text_include=r"^Directive relative", topics=("Certificat de salaire",)),
        Listing(f"{_CTR}/Personnes-morales/Personnes-morales.html", "fr", include=_PDF,
                text_include=r"^R[ée]partitions intercantonales", topics=("Personnes morales",)),
    )
    BODY_DATE_RX = (
        re.compile(r"Valable (?:dès le|dès|à partir du)\s+([^\n]{6,30})", re.I),
        re.compile(r"Del[ée]mont,?\s+le\s+([^\n]{6,30})"),
    )

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        for rx in _EDITIONS:
            m = rx.search(title)
            if m:
                base = clean(title[: m.start()] + " " + title[m.end():]).strip(" -")
                if base == "Instructions":
                    base = "Instructions sur l'estimation des titres non cotés"
                return f"JU {base}"[:200], clean(m.group(1))
        return f"JU {title}"[:200], ""

    def listing_date(self, title: str, context: str) -> str:
        years = re.findall(r"\b(?:19|20)\d\d\b", title)
        return years[-1] if years and "jusqu" not in title else (years[0] if years else "")
