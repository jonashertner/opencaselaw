"""
AR — Gesetzesweisungen / Merkblätter, Kantonale Steuerverwaltung Appenzell
Ausserrhoden.
==========================================================================

One listing page: the numbered series "01 …" to "20 …" (Gesetzesweisungen /
Merkblätter, since 2020) and, above it, the Weisungen of the former
Staatssteuerkommission (until 2019), several editions of a document side by
side ("(ab 2020)", "(ab 2024)", "(2008)", "(2010)"). The number ("03 (1)") or,
for the older series, the title names the document; the parenthesised
period is its edition. The document prints "vom 17. Juni 2025" under its
title. Forms (Steuererlass Fragebogen) and the Immobilien office's interest
rate sheet are left out.
"""
from __future__ import annotations

import re

from .common import Listing, ListingSteuerScraper, split_edition

_NUM = re.compile(r"^(\d{2})(?:\s*\((\d)\))?\s+")


class ArSteuerScraper(ListingSteuerScraper):
    CANTON = "AR"
    ISSUER = "Kantonale Steuerverwaltung Appenzell Ausserrhoden"
    HANDBOOK = "Gesetzesweisungen und Merkblätter"
    LISTINGS = (
        Listing("https://ar.ch/verwaltung/departement-finanzen/steuerverwaltung/gesetzeweisungenmerkblaetter/",
                include=r"/Steuerverwaltung/Bibliothek/.*\.pdf", exclude=r"Fragebogen"),
    )
    BODY_DATE_RX = (re.compile(r"\bvom\s+(\d{1,2}\.\s*[A-Za-zäöü]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"),)

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        base, edition = split_edition(title)
        m = _NUM.match(base)
        if m:
            sub = f" ({m.group(2)})" if m.group(2) else ""
            return f"AR Merkblatt {m.group(1)}{sub}", edition
        if "Staatssteuerkommission" in href:
            return f"AR Staatssteuerkommission {base}"[:200], edition
        return f"AR {base}"[:200], edition
