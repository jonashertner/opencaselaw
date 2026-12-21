"""
NW — Steuerpraxis Nidwalden (StP-NW), Kantonales Steueramt Nidwalden.
=====================================================================

The Steueramt's own site steuern-nw.ch (WordPress) lists its Richtlinien,
Weisungen and Merkblätter on two flat pages, one for natural persons
(``/services/np-weisungen-richtlinine/``, sic) and one for companies
(``/services/jp-weisungen-richtlinien/``); the Infoblätter on property
valuation and the Quellensteuer Wegleitung and Merkblätter sit on their own
service pages. Files are static PDFs under ``/app/uploads/<yyyy>/<mm>/``.

Numbering: the older documents carry their place in the "Steuerpraxis
Nidwalden" loose-leaf collection in the file name and print it in the
header ("STEUERPRAXIS NIDWALDEN 153"): "NW StP 153". Newer ones have no
number and are named by their title ("NW Richtlinie Pauschalspesen"); a date
in the title ("… 01.01.2025") is the edition. Each PDF prints its own date,
"vom 07.02.2008 / Aktualisiert per: 01.01.2011"; the update date is taken
where there is one. Only the current version is linked: a revised Richtlinie
replaces the file (often under a new upload path), and ``revision`` re-fetches it.

Left out: the interest-rate sheet (Zinssätze), the STAF Einführungsverordnung
(a statute, in the cantonal-law corpus), forms, tariffs and Steuererklärung
Wegleitungen.

Licence: the Impressum reserves all rights and asks for written consent to
reproduce; Richtlinien and Merkblätter of the Steueramt are official texts
(Art. 5 URG). robots.txt blocks only /wp/wp-admin/.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

from .common import Listing, ListingSteuerScraper, doc_type_from_title, split_edition

_BASE = "https://www.steuern-nw.ch/services/"
_STP = re.compile(r"/StP-NW_(\d+)_", re.IGNORECASE)
_DATE_SUFFIX = re.compile(r"\s+(\d{1,2}\.\d{1,2}\.\d{4})$")


class NwSteuerScraper(ListingSteuerScraper):
    CANTON = "NW"
    ISSUER = "Kantonales Steueramt Nidwalden"
    HANDBOOK = "Steuerpraxis Nidwalden"
    DEFAULT_DOC_TYPE = "richtlinie"
    LISTINGS = (
        Listing(_BASE + "np-weisungen-richtlinine/", include=r"/app/uploads/.*\.pdf$",
                exclude=r"Zinsen_|Zinss[aä]tze", topics=("Natürliche Personen",)),
        Listing(_BASE + "jp-weisungen-richtlinien/", include=r"/app/uploads/.*\.pdf$",
                exclude=r"Zinsen_|Zinss[aä]tze|einfuehrungsverordnung", topics=("Juristische Personen",)),
        Listing(_BASE + "infoblaetter-immobilienbewertung/", include=r"/app/uploads/.*\.pdf$",
                topics=("Immobilienbewertung",), doc_type="merkblatt"),
        Listing(_BASE + "formulare-quellensteuer/", include=r"/app/uploads/.*\.pdf$",
                text_include=r"Wegleitung|Merkblatt|Informationen zum", topics=("Quellensteuer",)),
    )
    # "Merkblatt … vom 07.02.2008 / Aktualisiert per: 01.01.2011": the update
    # first, then the issue date, then a "Stand".
    BODY_DATE_RX = (
        re.compile(r"Aktualisiert\s+(?:per|am)\s*:?\s*(\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4})"),
        re.compile(r"(?:Richtlinie|Merkblatt|Weisung|Praxis).{0,160}?\bvom\s+(\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4})", re.DOTALL),
        re.compile(r"\bStand(?:\s+per)?\s*:?\s*(\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4})"),
    )
    BODY_DATE_CHARS = 1500

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        m = _STP.search(href)
        if m:
            return f"NW StP {m.group(1)}", ""
        base, edition = split_edition(re.sub(r"^NW\s+", "", title))
        d = _DATE_SUFFIX.search(base)
        if d:
            base, edition = base[: d.start()], (edition + " " + d.group(1)).strip()
        return f"NW {base}"[:200], edition

    def stubs_from(self, listing: Listing, links: list[dict]) -> Iterator[dict]:
        # The Quellensteuer page labels links "QST Wegleitung | Wegleitung zur
        # Quellensteuer": the part after the bar is the title.
        links = [{**ln, "title": ln["title"].rsplit(" | ", 1)[-1]} for ln in links]
        for stub in super().stubs_from(listing, links):
            if not listing.doc_type and stub["doc_type"] == self.DEFAULT_DOC_TYPE:
                # "Pauschale Steueranrechnung (DA-M)" is Merkblatt_pStA_DA-M.pdf.
                stub["doc_type"] = doc_type_from_title(stub["pdf_url"].rsplit("/", 1)[-1], self.DEFAULT_DOC_TYPE)
            yield stub
