"""
VS — Directives de taxation / Veranlagungsweisungen du Service cantonal des
contributions (SCC) du Valais.
=========================================================================

One index page per language, www.vs.ch/fr/web/scc/directives and
/de/web/scc/directives: a numbered series grouped by theme (1.xx activité
indépendante, 2.xx agriculture, 3.xx mandats publics, 4.xx immeubles, 5.xx
3e pilier, 6.xx frais professionnels, 7.xx déductions, 8.xx dénonciation
spontanée), one list item each, "1.01 Promotion immobilière …" (French) or
"1.01: Liegenschaftshandel" (German). The number names the directive in
both languages ("VS Directive 1.05a"); a handful of unnumbered items (the
2020 Covid-19 aid directive of the DFE) are named by their title. The page
"anciennes versions" keeps the old instructions for the tax return (DIPP
2004–2010) and guides, one per year.

Documents are Liferay files under /documents/ (old: /documents/508074/
<folder>/<name>.pdf/<uuid>?t=…, new: /documents/d/scc/<slug>). The date is
printed at the end ("Sion, le 15 décembre 2026" / "Sitten, 15. Dezember
2026"), so the whole text is searched.

robots.txt of www.vs.ch disallows /documents/ and *.pdf for every user
agent, i.e. every file this source would download. The module is
registered as experimental pending a decision; the listing pages it reads
for discovery are not disallowed.
"""
from __future__ import annotations

import re

from ..base import first_date_iso, month_year_year
from .common import Listing, ListingSteuerScraper, clean, doc_type_from_title

_SCC = "https://www.vs.ch/{lang}/web/scc/{page}"
_DOC = r"/documents/"
_NUM = re.compile(r"^(\d+\.\d+[a-z]?(?:_\d+)?)\s*:?\s+")
_YEAR = re.compile(r"\b((?:19|20)\d\d)\b")
_DATELINE = re.compile(r"(?:Sion,?\s+le|Sitten,?(?:\s+den)?)\s+([^\n]{5,30})")


class VsSteuerScraper(ListingSteuerScraper):
    CANTON = "VS"
    ISSUER = "Service cantonal des contributions du Valais"
    HANDBOOK = "Directives de taxation"
    DEFAULT_DOC_TYPE = "weisung"
    LISTINGS = (
        Listing(_SCC.format(lang="fr", page="directives"), "fr", include=_DOC),
        Listing(_SCC.format(lang="de", page="directives"), "de", include=_DOC),
        Listing(_SCC.format(lang="fr", page="anciennes-versions"), "fr", include=_DOC,
                topics=("Anciennes versions",), doc_type="wegleitung"),
    )

    def stubs_from(self, listing: Listing, links: list[dict]):
        for ln in links:
            context = clean(ln["context"]) or ln["title"]
            m = _NUM.match(context)
            if m:
                title = clean(context[m.end():]) or ln["title"]
                number, edition = f"VS Directive {m.group(1)}", ""
                date = ""
            else:
                # Unnumbered: the old DIPP / guides ("DIPP 2004", "Guide 2006")
                # and the DFE's 2020 directive.
                title = ln["title"]
                y = _YEAR.search(title)
                edition = y.group(1) if y and listing.doc_type else ""
                base = clean(_YEAR.sub("", title)) if edition else title
                number, date = f"VS {base}"[:200], (y.group(1) if y else "")
            yield self.make_stub(
                title=title, doc_number=number, url=listing.url, pdf_url=ln["href"],
                language=listing.lang, date=date,
                doc_type=listing.doc_type or doc_type_from_title(title, self.DEFAULT_DOC_TYPE),
                topics=listing.topics, refs_from=[title], edition=edition)

    def body_date(self, body_text: str) -> str:
        for m in _DATELINE.finditer(body_text):
            d = first_date_iso(m.group(1)) or month_year_year(m.group(1))
            if d:
                return d
        return ""
