"""
GL — Weisungen, Richtlinien und Merkblätter der Kantonalen Steuerverwaltung
Glarus.
===========================================================================

No handbook page: the documents sit in the canton's "Online-Schalter"
category tree, ``/verwaltung/online-schalter.html/1368/opendcategory/<id>``.
Under Steuerverwaltung (208) the categories natürliche Personen (2981),
juristische Personen (2982), Quellensteuer (3078), Spezialsteuern (3079) and
Verrechnungssteuer (3081) branch into leaves ("Ebene 5: Weisungen", "Ebene 5:
Merkblätter") that list PDFs under ``/public/upload/assets/<id>/<name>.pdf``.
The scraper walks the tree from those five categories, one level down at a
time (the page's navigation lists a category's children right after it, one
"Ebene" deeper), and skips the Steuererklärung year folders, the archive of
returns, the Gemeindezuschläge/Tarife folders, the forms (2993) and IPV
Prämienverbilligung (3080).

Numbering: each list numbers its documents ("04 Merkblatt Besteuerung
PV-Anlagen"); the number is local to the list, so doc_number is the title
without it ("GL Merkblatt Besteuerung PV-Anlagen") and the list's name goes
into topics. A document prints "Glarus, 1. Januar 2026" at its head. Left out:
copies of ESTV Kreisschreiben (federal practice is its own source), forms and
requests (Antrag, Gesuch, Fragebogen, Steuererklärung, Bescheinigung) and
federal ordinances the lists also carry.

Glarus blocks foreign server ranges for some hosts; gl.ch goes through
GL_PROXY on the VPS like the existing gl.ch sources.

Licence: the Impressum reserves rights "soweit vom Urheberrechtsgesetz nicht
zugelassen"; Weisungen, Richtlinien and Merkblätter are official texts (Art.
5 URG). robots.txt allows ``*`` except /route/ and names nine AI crawlers
(incl. ClaudeBot) with Disallow: /; the scraper identifies as OpenCaseLawBot.
"""
from __future__ import annotations

import re
from collections.abc import Iterator

from .common import (
    Listing,
    ListingSteuerScraper,
    clean,
    doc_type_from_title,
    logger,
    parse_listing,
    soup_of,
    split_edition,
)

_CAT = "https://www.gl.ch/verwaltung/online-schalter.html/1368/opendcategory/"
_ROOTS = (("2981", "Natürliche Personen"), ("2982", "Juristische Personen"),
          ("3078", "Quellensteuer"), ("3079", "Spezialsteuern"), ("3081", "Verrechnungssteuer"))
# Return forms by year, their archive, tariffs, forms, premium reductions, and
# the Verrechnungssteuer folder of federal refund forms and ESTV sheets.
_SKIP = re.compile(r"Steuererkl[äa]rung|Archiv|Gemeindezuschl|Tarif|Formular|IPV|Prämienverbill|"
                   r"Wertschriften- und Guthaben", re.IGNORECASE)
_LEVEL = re.compile(r"^Ebene\s+(\d+)\s*:\s*(.+)$")
_CAT_ID = re.compile(r"/opendcategory/(\d+)$")
_LOCAL_NO = re.compile(r"^\d{1,3}[a-zA-Z]?\s+")
_INCLUDE = r"/public/upload/assets/\d+/[^/?#]+\.pdf(?:$|[?#])"
# Forms and requests (Antrag, Gesuch, Fragebogen, Bestellung, Steuererklärung,
# Bescheinigung), tariffs, federal ordinances and copies of ESTV Kreisschreiben.
# The ESTV's Merkblatt on German dividends (federal) is left out by name.
# A Weisung/Merkblatt/Richtlinie/Wegleitung is kept whatever else its title says
# ("Weisung über die Bescheinigung der Entschädigung aus Freiwilligenarbeit").
_EXCLUDE = (r"Steuerentlastung f(?:ü|%C3%BC|ue)r deutsche|"
            r"^(?!.*(?:Weisung|Merkblatt|Richtlinie|Wegleitung)).*(?:Kreisschreiben|Formular|Gemeindezuschl|Tarif|Antrag|Gesuch|Fragebogen|Bestellung|"
            r"Steuererkl[äa]rung|Anfrage|Ausschlagung|Bescheinigung|Verordnung)")


def category_nav(html: bytes | str) -> list[tuple[str, int, str]]:
    """(category id, level, name) of the navigation's "Ebene N: name" links, in order."""
    out = []
    for a in soup_of(html).find_all("a", href=True):
        m, c = _LEVEL.match(clean(a.get_text(" ", strip=True))), _CAT_ID.search(a["href"].strip())
        if m and c:
            out.append((c.group(1), int(m.group(1)), m.group(2).strip()))
    return out


def child_categories(html: bytes | str, cat_id: str) -> list[tuple[str, str]]:
    """Children of category ``cat_id``: the entries one level deeper listed
    right after it in the navigation, up to the next entry at its level."""
    nav = category_nav(html)
    idx = next((i for i, (c, _, _) in enumerate(nav) if c == cat_id), None)
    if idx is None:
        return []
    level = nav[idx][1]
    out = []
    for c, lv, name in nav[idx + 1:]:
        if lv <= level:
            break
        if lv == level + 1:
            out.append((c, name))
    return out


class GlSteuerScraper(ListingSteuerScraper):
    CANTON = "GL"
    ISSUER = "Kantonale Steuerverwaltung Glarus"
    HANDBOOK = "Weisungen und Merkblätter"
    DEFAULT_DOC_TYPE = "merkblatt"
    MAX_CATEGORIES = 40
    BODY_DATE_RX = (re.compile(r"\bGlarus,\s+(?:den\s+)?(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"),
                    re.compile(r"\(Erlassen\s+(?:vom\s+\w+\s+)?am\s+(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4})"),
                    re.compile(r"\b(?:Stand|[Gg]ültig ab)\s*:?\s*(\d{1,2}\.\s*[A-Za-zäöüÄÖÜ]+\s+\d{4}|\d{1,2}\.\d{1,2}\.\d{4})"))
    BODY_DATE_CHARS = 800

    def number(self, title: str, href: str, context: str) -> tuple[str, str]:
        base, edition = split_edition(_LOCAL_NO.sub("", title).replace("_", " "))
        return f"GL {base}"[:200], edition

    def discover(self) -> Iterator[dict]:
        queue = [(cid, (name,)) for cid, name in _ROOTS]
        seen: set[str] = set()
        while queue and len(seen) < self.MAX_CATEGORIES:
            cid, path = queue.pop(0)
            if cid in seen:
                continue
            seen.add(cid)
            url = _CAT + cid
            try:
                html = self.get_ok(url).content
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            for child, name in child_categories(html, cid):
                if not _SKIP.search(name):
                    queue.append((child, (*path, name)))
            listing = Listing(url, include=_INCLUDE, exclude=_EXCLUDE, section=None, topics=path)
            links = parse_listing(main_of(html), listing)
            if links:
                logger.info("[%s] %s (%s): %d documents", self.SOURCE_KEY, url, " / ".join(path), len(links))
            links = [{**ln, "title": ln["title"].replace("_", " ")} for ln in links]
            for stub in self.stubs_from(listing, links):
                stub["doc_type"] = doc_type_from_title(stub["title"], self.DEFAULT_DOC_TYPE)
                yield stub


def main_of(html: bytes | str) -> str:
    """The page's main content: the navigation also links assets (a holiday
    calendar) that are not documents of the category."""
    soup = soup_of(html)
    node = soup.find(id="main") or soup.find("main") or soup
    return str(node)
