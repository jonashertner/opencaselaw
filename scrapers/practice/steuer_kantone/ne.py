"""
NE — Directives, circulaires, notices et instructions du Service des
contributions (SCCO) de Neuchâtel.
====================================================================

No index: the SCCO links its documents from the topic pages under
www.ne.ch/themes/impots (personnes physiques / morales, impôt à la source,
gains immobiliers, …; the "documents et liens utiles" page keeps every tax
year's instructions and notices back to 2015). Discovery walks that tree
(at most MAX_PAGES pages) and keeps the PDFs whose file name says they
state practice (_PRACTICE_FILE: Directives…, Circulaire…, Notice…,
Instructions…, FichePratique, LettreCirc, CasPratiques); the federal AFC
circulars and notices the SCCO re-hosts, forms, barèmes, FAQs and software
guides are left out. Files live at /sites/default/files/<YYYY-MM>/SCCO_*.pdf;
the folder is the upload month of the 2025 site migration, not a date.

The link is often an empty overlay; the title is its aria-label ("Ouvrir
le document nommé … (PDF 87 k)", trimmed), else its text or its list item's
text, whichever is a real title (short lower-case link texts such as
"notice 5" are skipped). Identity: the SCCO's form code in the file name
("SCCO_I754_InstructionsGenerales_PP_2024.pdf" → "NE I754"), else the
title. The year at the end of the file name (or "Des2022", "2011-2021",
"FraisEntretien2009") is the edition; the current file carries none.

Dates: the documents mostly print none; "Neuchâtel, le …", "Etat au …" or
"valable dès …" is read where present, else the edition year, else (the
current file of a series, which has no year in its name) the year of the
upload folder, so the current file sorts as the newest of its series. French only.
The host refuses the production server's IP range: NE_PROXY.
"""
from __future__ import annotations

import re
from urllib.parse import urldefrag, urljoin

from ..base import first_date_iso
from .common import SteuerKantonScraper, clean, doc_type_from_title, logger, soup_of

_ROOT = "https://www.ne.ch/themes/impots"
_PAGE = re.compile(r"^https://www\.ne\.ch/themes/impots(?:/[^?#]*)?$")
_PRACTICE_FILE = re.compile(
    r"/SCCO_[^/]*?(?:Directives|Circulaire|Notice|Instructions|FichePratique|LettreCirc|CasPratiques|"
    r"Teletravail|AideMemoire)[^/]*\.pdf$", re.I)
_NOT_PRACTICE = re.compile(r"AFC|_CT\.pdf|Questionnaire|Explication|Attestation|Formule|Demande", re.I)
_CODE = re.compile(r"/SCCO_([A-Z]?\d{3,4})_")
_EDITION = re.compile(r"(?:_(\d{4}(?:-\d{4})?)|Des(\d{4})|FraisEntretien(\d{4}))(?:_\d)?(?:_[A-Z]{2,3})?\.pdf$", re.I)
_UPLOAD = re.compile(r"/files/(\d{4})-\d{2}/")
_SIZE = re.compile(r"\s*\((?:PDF|pdf)[^)]*\)")
_OPEN = re.compile(r"^Ouvrir le document(?: nommé)?\s+|\s+dans un nouvel onglet\s*$", re.I)


def _tidy(text: str) -> str:
    """'Ouvrir le document nommé Notice 1 (PDF 87 k) dans un nouvel onglet' → 'Notice 1'."""
    return clean(_SIZE.sub("", _OPEN.sub("", clean(text))))


def file_title(href: str) -> str:
    """'…/SCCO_FichePratiqueAccordsAmiablesFrontaliers_FR.pdf' → 'Fiche Pratique Accords
    Amiables Frontaliers': the fallback when no link to the file carries a title."""
    stem = href.rsplit("/", 1)[-1][:-4]
    stem = re.sub(r"^SCCO_(?:[A-Z]?\d{3,4}_)?", "", stem)
    stem = re.sub(r"(?:_\d)?(?:_[A-Z]{2,3})*$", "", stem)
    return clean(re.sub(r"(?<=[a-zé])(?=[A-Z])", " ", stem.replace("_", " ")))


def page_links(html: bytes | str, url: str) -> tuple[list[dict], list[str]]:
    """Practice PDFs ([{href, title, titled}]) and sub-pages of one
    /themes/impots page. ``titled`` is False where the title had to be made
    from the file name (the link was an inline "note y relative")."""
    soup = soup_of(html)
    docs: dict[str, dict] = {}
    pages: list[str] = []
    for a in soup.find_all("a", href=True):
        href = urldefrag(urljoin(url, a["href"].strip()))[0]
        if _PAGE.match(href):
            if href not in pages:
                pages.append(href)
            continue
        if not _PRACTICE_FILE.search(href) or _NOT_PRACTICE.search(href):
            continue
        title = ""
        for cand in (a.get("aria-label"), a.get_text(" ", strip=True)):
            cand = _tidy(cand or "")
            if len(cand) >= 15 and cand[0].isupper():
                title = cand
                break
        if href not in docs or (title and not docs[href]["titled"]):
            docs[href] = {"href": href, "title": title or file_title(href), "titled": bool(title)}
    return list(docs.values()), pages


class NeSteuerScraper(SteuerKantonScraper):
    CANTON = "NE"
    ISSUER = "Service des contributions du canton de Neuchâtel"
    HANDBOOK = "Directives et notices du Service des contributions"
    DEFAULT_DOC_TYPE = "weisung"
    REQUEST_DELAY = 1.5
    MAX_PAGES = 120
    BODY_DATE_RX = (
        re.compile(r"Neuchâtel,?\s+le\s+([^\n]{6,30})"),
        re.compile(r"[EÉ]tat au\s+([^\n]{6,30})", re.I),
        re.compile(r"[Vv]alable (?:dès le|dès|à partir du)\s+([^\n]{6,30})"),
    )

    @staticmethod
    def number(title: str, href: str) -> tuple[str, str]:
        m = _EDITION.search(href)
        edition = ""
        if m:
            year = next(g for g in m.groups() if g)
            edition = year if m.group(1) else f"dès {year}"
        c = _CODE.search(href)
        if c:
            return f"NE {c.group(1)}", edition
        base = re.sub(r"\s*[-–]\s*(?:Dès\s+)?\d{4}(?:\s*-\s*\d{4})?\s*$", "", title)
        base = re.sub(r"\s*[-–]\s*Applicable dès la taxation \d{4}.*$", "", base)
        return f"NE {base}"[:200], edition

    def stub_for(self, link: dict, page: str) -> dict:
        number, edition = self.number(link["title"], link["href"])
        year = re.match(r"(?:dès )?(\d{4})", edition) or _UPLOAD.search(link["href"])
        return self.make_stub(
            title=link["title"], doc_number=number, url=page, pdf_url=link["href"], language="fr",
            date=year.group(1) if year else "", doc_type=doc_type_from_title(link["title"], self.DEFAULT_DOC_TYPE),
            refs_from=[link["title"]], edition=edition)

    def discover(self):
        queue, seen_pages = [_ROOT], {_ROOT}
        found: dict[tuple, tuple[dict, bool]] = {}
        n = 0
        while queue and n < self.MAX_PAGES:
            url = queue.pop(0)
            n += 1
            try:
                r = self.get_ok(url)
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, e)
                continue
            if "html" not in r.headers.get("content-type", "html"):
                continue
            docs, pages = page_links(r.content, url)
            for p in pages:
                if p not in seen_pages:
                    seen_pages.add(p)
                    queue.append(p)
            for d in docs:
                stub = self.stub_for(d, url)
                key = (stub["doc_number"], stub.get("edition", ""))
                # Keep the first titled sighting of a file across pages.
                if key not in found or (d["titled"] and not found[key][1]):
                    found[key] = (stub, d["titled"])
        for stub, _ in found.values():
            yield stub

    # The documents print their date anywhere, if at all.
    def body_date(self, body_text: str) -> str:
        for rx in self.BODY_DATE_RX:
            m = rx.search(body_text)
            if m:
                d = first_date_iso(m.group(1))
                if d:
                    return d
        return ""
