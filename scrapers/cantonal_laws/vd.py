"""
VD scraper — Base législative vaudoise (BLV), the canton's own law portal.

    https://prestations.vd.ch/pub/blv-publication/

The portal is an Angular app over a JSON API. This scraper calls the same
endpoints the app does, with the same parameters:

    api/actes/rechercher?textes=…&statuts=EN_VIGUEUR&importances=…
                        &categories=CONSOLIDE&sortBy=COTE   → every act in force
    api/actes/CONSOLIDE?id=…&cote=…                         → its versions
    api/actes/{htmlId}/html                                 → one version's text

`sortBy` is not optional: without it the portal's firewall answers 403
"Accès non autorisé" to the search (seen 2026-12-02), with it the call
answers like the app's own.

What it covers. VD splits its collection into "actes majeurs" (laws,
regulations, concordats: 896 in force on 2026-12-02) and "actes mineurs"
(1,859: commencement orders, credit and loan-guarantee decrees, electoral
decrees and proclamations, temporary drone bans, cantonal initiatives).
LexFind, our earlier source for VD, carries only the majeurs. Both kinds
are in force and published by the canton, so both are kept; every row
says which it is (`importance`, and "acte mineur" in `category`) so a
count or a search can leave the minor acts out.

A minor act often carries the number (cote) of the act it implements:
hundreds of commencement orders sit under 170.50, and electoral decrees
under 101.01, the constitution's own number. The cote therefore cannot
identify a VD act on its own. Each row carries the portal's act id as
`source_key`, which the DB build uses for the law's id, and readers that
look an act up by number prefer the majeur.
"""
from __future__ import annotations

import html as html_lib
import logging
import re
import time
from typing import Iterator

import requests
from bs4 import BeautifulSoup, Tag

from . import mount_retries

logger = logging.getLogger(__name__)

BASE_URL = "https://prestations.vd.ch/pub/blv-publication"
USER_AGENT = (
    "SwissCaselawBot/1.0 (https://github.com/jonashertner/caselaw-repo; "
    "legal research; respects rate limits)"
)
SEARCH_PATH = (
    "/api/actes/rechercher?textes=ABREVIATION%2CCOTE%2CTITRE&statuts=EN_VIGUEUR"
    "&importances={importance}&categories=CONSOLIDE&sortBy=COTE"
)
IMPORTANCES = ("MAJEUR", "MINEUR")
MINOR_LABEL = "acte mineur"

# First word of the portal title -> category label (French, as published).
_CATEGORY_WORDS = {
    "CONSTITUTION": "Constitution",
    "LOI": "Loi",
    "CODE": "Code",
    "RÈGLEMENT": "Règlement",
    "ARRÊTÉ": "Arrêté",
    "DÉCRET": "Décret",
    "CONVENTION": "Convention",
    "CONCORDAT": "Concordat",
    "ACCORD": "Accord",
    "ACCORD-CADRE": "Accord",
    "TRAITÉ": "Traité",
    "TARIF": "Tarif",
    "PROCLAMATION": "Proclamation",
}

_ART_NUM_RE = re.compile(r"^\s*Art(?:icle)?\.?\s*(.+?)\s*$", re.IGNORECASE)


def category_for(title: str, importance: str) -> str:
    word = (title or "").split(" ", 1)[0].upper()
    label = _CATEGORY_WORDS.get(word, "")
    if importance == "MINEUR":
        return f"{label} ({MINOR_LABEL})" if label else MINOR_LABEL
    return label


def act_url(stub: dict) -> str:
    """The act's page on the portal, as the app links it."""
    return (f"{BASE_URL}/actes/{(stub.get('categorie') or 'CONSOLIDE').lower()}/"
            f"{stub['cote']}?id={stub['id']}")


def current_version(versions: list[dict]) -> dict | None:
    """The version in force today: the one the portal marks ACTUELLE."""
    if not versions:
        return None
    for v in versions:
        if v.get("versionType") == "ACTUELLE":
            return v
    in_force = [v for v in versions if v.get("statut") == "EN_VIGUEUR"]
    return (in_force or versions)[-1]


def _text(node: Tag | None) -> str:
    if node is None:
        return ""
    text = node.get_text(" ", strip=True)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_noise(root: Tag) -> None:
    """Drop what is not statute text: amendment notes, popups, scripts."""
    for sel in (".akn-modifiants-container", ".akn-modifiants", ".akn-modification",
                ".akn-modifiant-number", ".popper", "script", "style", ".nav",
                ".akn-commentaire-link"):
        for n in root.select(sel):
            n.decompose()


def _body_lines(body: Tag) -> list[str]:
    """Paragraphs and list points of one article, in document order."""
    lines: list[str] = []
    for el in body.find_all(True):
        classes = el.get("class") or []
        if "akn-alinea" in classes:
            num = _text(el.find("sup", class_="akn-sup-num"))
            sup = el.find("sup", class_="akn-sup-num")
            if sup is not None:
                sup.extract()
            para = _text(el)
            if num:
                sup_line = f"{num} {para}".strip()
            else:
                sup_line = para
            if sup_line:
                lines.append(sup_line)
        elif "akn-point" in classes:
            num = _text(el.find("td", class_="akn-num"))
            content = _text(el.find("td", class_="akn-pointContent"))
            if content:
                lines.append(f"{num} {content}".strip())
    return lines


def parse_act_html(html: str) -> tuple[list[dict], str]:
    """-> (articles, full_text) from one version's HTML.

    Each `div.akn-article-container` holds the article number and heading;
    its paragraphs follow in the next `div.collapse` sibling. An act with no
    articles (some decrees are a single paragraph) is kept as full text.
    """
    soup = BeautifulSoup(html, "html.parser")
    root = soup.body or soup
    _strip_noise(root)

    parts: list[str] = []
    preface = root.find(class_="akn-preface")
    if preface is not None:
        p = _text(preface)
        if p:
            parts.append(p)
    preamble = [_text(n) for n in root.select(".akn-preamble-element")]
    parts.extend(t for t in preamble if t)

    articles: list[dict] = []
    for cont in root.find_all("div", class_="akn-article-container"):
        num_raw = _text(cont.find("td", class_="akn-num"))
        m = _ART_NUM_RE.match(num_raw)
        art_num = m.group(1) if m else num_raw
        heading = _text(cont.find("div", class_="akn-heading"))
        body = cont.find_next_sibling("div")
        lines = _body_lines(body) if body is not None and "collapse" in (body.get("class") or []) else []
        text = "\n".join(lines)
        if not (text or heading):
            continue
        articles.append({"article_num": art_num, "heading": heading, "text": text})
        header = f"Art. {art_num}" + (f" {heading}" if heading else "")
        parts.append(header)
        if text:
            parts.append(text)

    if not articles:
        # No article structure: keep every paragraph and point there is.
        lines = _body_lines(root)
        parts.extend(lines)

    return articles, "\n".join(parts).strip()


class VDScraper:
    """Every act in force in the Base législative vaudoise."""

    REQUEST_DELAY: float = 1.0
    # The runner's --delay (0.5 s by default) never goes below this: BLV is
    # the API of an interactive app, about three requests per act.
    MIN_REQUEST_DELAY: float = 1.0

    def __init__(self, canton: str = "VD"):
        if canton != "VD":
            raise ValueError("VDScraper covers VD only")
        self.canton = canton
        self.lang = "fr"
        self.portal_count: int | None = None
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        mount_retries(self.session)
        self._last_request = 0.0
        self._session_ready = False

    def _ready(self) -> None:
        if self._session_ready:
            return
        # The app loads its shell first; do the same so the API sees a
        # normal session (cookies, Referer).
        self._get("/", accept_json=False)
        self.session.headers["Referer"] = BASE_URL + "/"
        self._session_ready = True

    def _get(self, path: str, params: dict | None = None,
             accept_json: bool = True) -> requests.Response:
        elapsed = time.time() - self._last_request
        if elapsed < self.REQUEST_DELAY:
            time.sleep(self.REQUEST_DELAY - elapsed)
        headers = {"Accept": "application/json, text/plain, */*"} if accept_json else {}
        r = self.session.get(BASE_URL + path, params=params, headers=headers, timeout=60)
        self._last_request = time.time()
        r.raise_for_status()
        return r

    def enumerate_laws(self) -> Iterator[dict]:
        self._ready()
        stubs: list[dict] = []
        for importance in IMPORTANCES:
            acts = self._get(SEARCH_PATH.format(importance=importance)).json()
            logger.info("VD: %d %s acts in force", len(acts), importance.lower())
            for a in acts:
                stubs.append({
                    "id": a["id"],
                    "sr_number": a["cote"],
                    "cote": a["cote"],
                    "categorie": a.get("categorie") or "CONSOLIDE",
                    "title": a.get("titre") or "",
                    "title_full": a.get("titreCompletSansCote") or "",
                    "abbreviation": a.get("abreviation") or "",
                    "importance": a.get("importance") or importance,
                    "statut": a.get("statut"),
                    "date_adoption": a.get("dateAdoption"),
                    "date_in_force": a.get("dateMiseEnVigueur"),
                    "date_version": a.get("dateMiseEnVigueurVersion"),
                })
        self.portal_count = len(stubs)
        yield from stubs

    def fetch_law(self, stub: dict) -> dict | None:
        self._ready()
        versions = self._get(
            f"/api/actes/{stub['categorie'].upper()}",
            params={"id": stub["id"], "cote": stub["cote"]},
        ).json()
        cur = current_version(versions)
        if cur is None or not cur.get("htmlId"):
            logger.warning("VD %s (%s): no current version", stub["cote"], stub["id"])
            return None
        html = self._get(f"/api/actes/{cur['htmlId']}/html", accept_json=False).text
        if "akn-" not in html:
            # A 200 that is not an act (maintenance or error page) would
            # otherwise be kept whole as the act's text. Raising counts as an
            # error, so the run keeps the previous shard.
            raise ValueError(f"VD {stub.get('cote')}: version {cur['htmlId']} is not an act page")
        articles, full_text = parse_act_html(html)
        title = stub.get("title_full") or stub.get("title") or ""
        return to_row(stub, cur, articles, full_text, title)


def to_row(stub: dict, version: dict, articles: list[dict], full_text: str,
           title: str) -> dict:
    importance = stub.get("importance") or "MAJEUR"
    return {
        "canton": "VD",
        "sr_number": stub["cote"],
        "source_key": stub["id"],
        "title": title,
        "abbreviation": stub.get("abbreviation") or "",
        "language": "fr",
        "is_active": (version.get("statut") or stub.get("statut")) == "EN_VIGUEUR",
        "importance": importance,
        "category": category_for(stub.get("title") or title, importance),
        "original_url": act_url(stub),
        "version_active_since": version.get("versionDateMiseEnVigueur")
        or version.get("dateMiseEnVigueur") or stub.get("date_version") or "",
        "date_of_decision": version.get("dateAdoption") or stub.get("date_adoption") or "",
        "text_source": "blv",
        "full_text": full_text,
        "articles": articles,
    }
