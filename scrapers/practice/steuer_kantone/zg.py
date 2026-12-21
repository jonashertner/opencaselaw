"""
ZG — Zuger Steuerbuch, Steuerverwaltung des Kantons Zug.
========================================================

zg.ch forwards the Steuerbuch to wissen.zg.ch, a Plone/Volto site whose REST
API answers through a public proxy:
``https://wissen.zg.ch/api-proxy?path=/++api++/steuerbuch/@book-toc`` is the
whole table of contents (one call, ~650 nodes on 2026-12-20), and
``…?path=/++api++/steuerbuch/<chapter>/<entry>`` is one node.

The book follows the Steuergesetz: 65 top-level chapters "Erläuterungen zu
§ 25 - Berufskosten bei unselbständiger Erwerbstätigkeit", each split into
numbered entries "16.1", "16.1.2", … down to four levels. A node's own text
is in ``slblocks`` (Paragraph blocks with HTML text, TableBlock tables with a
footnote), in the order ``slblocks_layout`` gives; a node with no blocks (most
chapter heads) is only a heading and is skipped. One row per node with text:
doc_number "ZG StB 16.1.2" (the book's own number), the chapter's paragraph
("§ 25 StG") and title in topics.

Date: the book prints no Stand. The node's and its blocks' ``modified``
timestamp (shown as "Letzte Änderungen" on the site) is the date of the
current text; every entry was re-created on 2025-11-03 when the book moved
to this platform, so no date is older than that. Past versions are not
published; the text is current only, and ``revision`` (the text's hash)
re-fetches an entry when it changes.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Iterator
from urllib.parse import urlencode

from .common import SteuerKantonScraper, _table_text, clean, rich_text

logger = logging.getLogger(__name__)

API = "https://wissen.zg.ch/api-proxy"
BACKEND = "https://wissen-backend.webcloud7.ch"
PUBLIC = "https://wissen.zg.ch"
TOC_PATH = "/++api++/steuerbuch/@book-toc"

# "Erläuterungen zu § 18 ter - …", "Erläuterung zu § 42 - …", "§ 46 A", "§ 37ter",
# "§§ 132 - 135 - Einspracheverfahren", "§§ 147 - 152 Inventaraufnahme".
_CHAPTER_PARA = re.compile(
    r"§§?\s*(\d+)\s*(bis|ter|quater|[a-zA-Z](?![a-zA-Z]))?(?:\s*-\s*(\d+)(?=\s*(?:-|[A-ZÄÖÜ]|$)))?")


def api_url(path: str) -> str:
    return f"{API}?{urlencode({'path': path})}"


def node_api_path(node_id: str) -> str:
    """'https://wissen-backend.webcloud7.ch/steuerbuch/x/y' -> '/++api++/steuerbuch/x/y'."""
    return "/++api++" + node_id[len(BACKEND):] if node_id.startswith(BACKEND) else node_id


def public_url(node_id: str) -> str:
    return PUBLIC + node_id[len(BACKEND):] if node_id.startswith(BACKEND) else node_id


def chapter_paragraph(title: str) -> list[str]:
    """['§ 25 StG'] from 'Erläuterungen zu § 25 - Berufskosten …';
    ['§ 18ter StG'], ['§ 46a StG'], ['§§ 132-135 StG', '§ 132 StG']."""
    m = _CHAPTER_PARA.search(title or "")
    if not m:
        return []
    num = m.group(1) + (m.group(2) or "").lower()
    if m.group(3):
        return [f"§§ {num}-{m.group(3)} StG", f"§ {num} StG"]
    return [f"§ {num} StG"]


def toc_nodes(toc: dict) -> list[dict]:
    """Every node of the book in reading order, each with its top-level
    chapter: [{id, number, title, chapter_title}]."""
    out: list[dict] = []

    def walk(items, chapter_title):
        for it in items:
            ct = chapter_title or it.get("title", "")
            out.append({"id": it["@id"], "number": str(it.get("number") or ""),
                        "title": clean(it.get("title")), "chapter_title": clean(ct)})
            walk(it.get("items") or [], ct)

    walk(toc.get("items") or [], "")
    return out




def _html_field(value) -> str:
    if isinstance(value, dict) and value.get("content-type") == "text/html":
        return value.get("data") or ""
    return ""


def _layout_ids(layout: dict) -> list[str]:
    ids: list[str] = []

    def walk(items):
        for it in items or []:
            if isinstance(it, str):
                ids.append(it)
            elif isinstance(it, dict):
                walk(it.get("items"))

    walk((layout or {}).get("items"))
    return ids


def parse_node(data: dict) -> dict | None:
    """Text and date of one node's JSON; None for a heading without text."""
    blocks = data.get("slblocks") or {}
    if not blocks:
        return None
    order = [b for b in _layout_ids(data.get("slblocks_layout") or {}) if b in blocks]
    order += [b for b in blocks if b not in order]
    parts: list[str] = []
    stamps = [data.get("modified") or ""]
    for bid in order:
        b = blocks[bid]
        stamps.append(b.get("modified") or "")
        if b.get("show_title") and clean(b.get("title")):
            parts.append(clean(b["title"]))
        if b.get("@type") == "TableBlock":
            if not b.get("show_title") and clean(b.get("title")):
                parts.append(clean(b["title"]))
            table = _html_field(b.get("table"))
            if table:
                parts.append(_table_text(table))
            note = _html_field(b.get("footnote"))
            if note:
                parts.append(rich_text(note))
            continue
        for key in ("text", "footnote"):
            html = _html_field(b.get(key))
            if html:
                parts.append(rich_text(html))
    body = "\n".join(p for p in parts if p).strip()
    if not body:
        return None
    date = max(s for s in stamps if s)[:10] if any(stamps) else ""
    return {"body": body, "date": date, "number": str(data.get("number") or ""),
            "title": clean(data.get("title"))}


class ZgSteuerbuchScraper(SteuerKantonScraper):
    CANTON = "ZG"
    ISSUER = "Steuerverwaltung des Kantons Zug"
    HANDBOOK = "Zuger Steuerbuch"
    DEFAULT_DOC_TYPE = "weisung"

    def get_json(self, path: str) -> dict:
        return json.loads(self.get_ok(api_url(path), headers={"Accept": "application/json"}).content)

    def discover(self) -> Iterator[dict]:
        nodes = toc_nodes(self.get_json(TOC_PATH))
        logger.info("[%s] %d nodes in the table of contents", self.SOURCE_KEY, len(nodes))
        for node in nodes:
            try:
                parsed = parse_node(self.get_json(node_api_path(node["id"])))
            except Exception as e:
                logger.warning("[%s] %s: %s", self.SOURCE_KEY, node["id"], e)
                continue
            if parsed is None:
                continue
            yield self.stub_for(node, parsed)

    def stub_for(self, node: dict, parsed: dict) -> dict:
        number = parsed["number"] or node["number"]
        title = parsed["title"] or node["title"]
        topics = []
        if node["chapter_title"] and node["chapter_title"] != title:
            topics.append(node["chapter_title"])
        topics += chapter_paragraph(node["chapter_title"])
        return self.make_stub(
            title=title, doc_number=f"ZG StB {number}" if number else f"ZG StB {title}",
            url=public_url(node["id"]), date=parsed["date"],
            body_text=parsed["body"], topics=topics)
