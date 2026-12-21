"""
BE — TaxInfo, Steuerverwaltung des Kantons Bern.
================================================

TaxInfo (www.be.ch/taxinfo → www.taxinfo.sv.fin.be.ch/taxinfo/) is the Bern
tax administration's practice handbook, a Phonemos wiki rendered on the
server: every page is plain HTML, its text in ``div.ak-renderer-document``
and its metadata (title, language) in the ``vike_pageContext`` JSON. Pages
are addressed by UUID (``/taxinfo/<uuid>``), German by default and French
with ``?lang=fr`` (which also sets a language cookie, so German is asked for
as ``?lang=de``).

Structure: the navigation lists eleven chapters ("1. Allgemeines" …
"11. Erbschafts- und Schenkungssteuern") and an index by tax-return form
("Formular 1" …). A chapter page is a list ordered by the StG: an article
link ("Art. 4 StG", to BELEX) followed by the entries on it. One row per
entry and language. Entries carry no number of their own; doc_number is the
entry's title ("BE TaxInfo Kryptowährungen") and the doc_id is keyed on the
UUID, so a retitled entry keeps its row. The articles an entry is listed
under go into topics, as do its chapter and forms.

Date: each entry ends "Fassung vom <date>" / "Version du <date>" (a date
node carrying a timestamp); that is the date. Only the current text is
published (the "Aktualisierungen" page lists recent changes); ``revision``
(the text's hash) re-fetches a changed entry.

be.ch refuses the production server's IP range since 2026-12-12: requests
go through BE_PROXY (the reverse-SOCKS tunnel) when it is set.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Iterator

from ..base import first_date_iso
from .common import SteuerKantonScraper, clean, rich_text, soup_of


logger = logging.getLogger(__name__)

BASE = "https://www.taxinfo.sv.fin.be.ch"
ROOT = f"{BASE}/taxinfo/"
LANGS = ("de", "fr")
_UUID = re.compile(r"/taxinfo/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
_CHAPTER = re.compile(r"^\d{1,2}\.\s+\S")
_FORM = re.compile(r"^Formular\b")
_ARTICLE = re.compile(r"\bArt(?:ikel|\.)?\s*(\d+[a-z]*)\s+(StG|DBG|StHG|GStG|ESchG|StV)\b")
_STAND = re.compile(r"(Fassung vom|Version du|Stand)\s*$", re.I)
# Older entries type the date: "Fassung vom 09.09.2022".
_STAND_TEXT = re.compile(r"(?:Fassung vom|Version du|[EÉ]tat au|Stand(?: vom)?)\s*:?\s*"
                         r"(\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{1,2}(?:er)?\.?\s+[A-Za-zÀ-ÿ]+\.?\s+\d{4})")


def page_url(uuid: str, lang: str = "de") -> str:
    # The language is always explicit: ?lang=fr sets a phonemos_language
    # cookie, and a later URL without ?lang would answer in French.
    return f"{BASE}/taxinfo/{uuid}?lang={lang}"


def nav_links(html: bytes | str) -> dict[str, list[tuple[str, str]]]:
    """{'chapters': [(uuid, '2. Einkommens- …')], 'forms': [(uuid, 'Formular 1')]}
    from a page's navigation."""
    soup = soup_of(html)
    out: dict[str, list[tuple[str, str]]] = {"chapters": [], "forms": []}
    seen = set()
    for a in soup.find_all("a", href=_UUID):
        uuid = _UUID.search(a["href"]).group(1)
        text = clean(a.get_text(" ", strip=True))
        if uuid in seen or not text:
            continue
        if _CHAPTER.match(text):
            out["chapters"].append((uuid, text))
        elif _FORM.match(text):
            out["forms"].append((uuid, text))
        else:
            continue
        seen.add(uuid)
    return out


def index_entries(html: bytes | str) -> list[dict]:
    """Entries a chapter or form page lists, in order: [{uuid, title,
    articles}], each entry once with every article it stands under."""
    soup = soup_of(html)
    doc = soup.select_one(".ak-renderer-document")
    if doc is None:
        return []
    entries: dict[str, dict] = {}
    article = ""
    for a in doc.find_all("a", href=True):
        text = clean(a.get_text(" ", strip=True))
        m = _UUID.search(a["href"])
        if not m:
            art = _ARTICLE.search(text)
            if art:
                article = f"Art. {art.group(1)} {art.group(2)}"
            continue
        e = entries.setdefault(m.group(1), {"uuid": m.group(1), "title": text, "articles": []})
        if article and article not in e["articles"]:
            e["articles"].append(article)
    return list(entries.values())


def _stand(doc) -> str:
    nodes = doc.select("[data-node-type=date][data-timestamp]")
    if not nodes:
        return ""
    chosen = nodes[-1]
    for node in nodes:
        prev = node.find_previous(string=True)
        if prev is not None and _STAND.search(clean(prev)):
            chosen = node
    try:
        ts = int(chosen["data-timestamp"]) / 1000
    except (TypeError, ValueError):
        return ""
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def parse_entry(html: bytes | str) -> dict | None:
    """{lang, title, body, date} of an entry page; None without text."""
    soup = soup_of(html)
    doc = soup.select_one(".ak-renderer-document")
    ctx = soup.find("script", id="vike_pageContext")
    if doc is None or ctx is None:
        return None
    try:
        page = json.loads(ctx.string or "{}").get("pageProps", {}).get("wikipage") or {}
    except ValueError:
        page = {}
    date = _stand(doc)
    body = rich_text(str(doc))
    if not body:
        return None
    if not date:
        typed = _STAND_TEXT.findall(body)
        date = first_date_iso(typed[-1].replace(". ", ".")) if typed else ""
    title = clean(page.get("title"))
    if not title:
        t = soup.find("title")
        title = clean(t.get_text().split(" - TaxInfo")[0]) if t else ""
    return {"lang": page.get("lang") or "", "title": title, "body": body, "date": date}


class BeTaxInfoScraper(SteuerKantonScraper):
    CANTON = "BE"
    ISSUER = "Steuerverwaltung des Kantons Bern"
    HANDBOOK = "TaxInfo"
    DEFAULT_DOC_TYPE = "weisung"

    def _make_doc_id(self, stub: dict) -> str:
        # Keyed on the page UUID: entries have no number and may be retitled.
        return f"{self.SOURCE_KEY}_{stub['uuid'].replace('-', '')[:16]}_{stub['language']}"

    def catalogue(self) -> list[dict]:
        """Every entry the chapters and form indexes list, with its chapter,
        forms and articles."""
        nav = nav_links(self.get_ok(ROOT).content)
        logger.info("[%s] %d chapters, %d form indexes", self.SOURCE_KEY,
                    len(nav["chapters"]), len(nav["forms"]))
        index_ids = {u for u, _ in nav["chapters"] + nav["forms"]}
        entries: dict[str, dict] = {}
        for kind, pages in (("chapter", nav["chapters"]), ("form", nav["forms"])):
            for uuid, name in pages:
                try:
                    listed = index_entries(self.get_ok(page_url(uuid)).content)
                except Exception as e:
                    logger.warning("[%s] %s %s: %s", self.SOURCE_KEY, kind, name, e)
                    continue
                for it in listed:
                    if it["uuid"] in index_ids:
                        continue
                    e = entries.setdefault(it["uuid"], {"uuid": it["uuid"], "title": it["title"],
                                                        "articles": [], "groups": []})
                    for art in it["articles"]:
                        if art not in e["articles"]:
                            e["articles"].append(art)
                    if name not in e["groups"]:
                        e["groups"].append(name)
        return list(entries.values())

    def discover(self) -> Iterator[dict]:
        entries = self.catalogue()
        logger.info("[%s] %d entries", self.SOURCE_KEY, len(entries))
        for e in entries:
            for lang in LANGS:
                url = page_url(e["uuid"], lang)
                try:
                    parsed = parse_entry(self.get_ok(url).content)
                except Exception as ex:
                    logger.warning("[%s] %s: %s", self.SOURCE_KEY, url, ex)
                    continue
                # A page with no French version answers in German.
                if parsed is None or (parsed["lang"] and parsed["lang"] != lang):
                    continue
                yield self.stub_for(e, lang, url, parsed)

    def stub_for(self, entry: dict, lang: str, url: str, parsed: dict) -> dict:
        title = parsed["title"] or entry["title"]
        stub = self.make_stub(
            title=title, doc_number=f"BE TaxInfo {title}", url=url, language=lang,
            date=parsed["date"], body_text=parsed["body"],
            topics=[*entry["groups"], *entry["articles"]])
        stub["uuid"] = entry["uuid"]
        return stub
