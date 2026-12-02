"""
LexWork scraper — covers 17 cantons via identical REST API.

LexWork (by Ronorp AG) is an Angular SPA with a structured JSON API.
Each canton gets its own hostname but the API is identical.

API:
  /api/{lang}/texts_of_law/lightweight_index  → list all laws
  /api/{lang}/texts_of_law/{sr}/show_as_json  → full structured law

The JSON content is a nested tree:
  document → content (title) → children → articles → paragraphs → enumerations
"""
from __future__ import annotations

import html
import logging
import re
import time
from typing import Iterator
from urllib.parse import urlparse

import requests

from scrapers.cantonal_laws import CANTON_LANG, LEXWORK_HOSTS, mount_retries

logger = logging.getLogger(__name__)

# French / Italian / Romansh title words -> the German category label.
# Checked in this order, like the German words: an "Ordonnance d'exécution
# de la loi ..." is an ordinance, not a law.
_ROMANCE_CATEGORIES = [
    ("Verordnung", re.compile(r"\b(ordonnance|ordinanza|ordinaziun)\b")),
    ("Gesetz", re.compile(r"\b(loi|legge|lescha)\b")),
    ("Dekret", re.compile(r"\b(décret|decreto|decret)\b")),
    ("Konkordat", re.compile(r"\b(concordat|concordato|convention|convenzione|accord|accordo|cunvegna)\b")),
    ("Reglement", re.compile(r"\b(règlement|regolamento|reglament)\b")),
    ("Verfassung", re.compile(r"\b(constitution|costituzione|constituziun)\b")),
]

# A LexWork version PDF, whatever domain the canton links it under.
_LEXWORK_PDF_PATH = re.compile(r"^/api/[a-z]{2}/versions/\d+/pdf_file$")


def pdf_to_text_and_articles(pdf_bytes: bytes) -> tuple[str, list[dict]]:
    """Text of a PDF act and its articles, split as the LexFind PDFs are."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        logger.error("PyMuPDF (fitz) not installed, cannot read PDF acts")
        return "", []
    from scrapers.lexfind_cantonal import _segment_articles

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        full_text = "\n".join(page.get_text() for page in doc)
        doc.close()
    except Exception as e:  # a damaged PDF is one act lost, not the run
        logger.warning(f"PDF parse failed: {e}")
        return "", []
    return full_text.strip(), _segment_articles(full_text)


USER_AGENT = (
    "SwissCaselawBot/1.0 (https://github.com/jonashertner/caselaw-repo; "
    "legal research; respects rate limits)"
)


class LexWorkScraper:
    """Scrape cantonal laws from a LexWork portal."""

    REQUEST_DELAY: float = 0.5

    def __init__(self, canton: str):
        if canton not in LEXWORK_HOSTS:
            raise ValueError(f"No LexWork host for canton {canton}")
        self.canton = canton
        self.host = LEXWORK_HOSTS[canton]
        self.lang = CANTON_LANG[canton]
        self.base_url = f"https://{self.host}"
        self.session = requests.Session()
        mount_retries(self.session)
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        })
        self._last_request: float = 0
        self.portal_count: int | None = None
        # The language of the document being parsed; _walk_tree and
        # _extract_paragraph read it (fetch_law sets it per language).
        self._cur_lang = self.lang

    def _get(self, path: str, accept: str | None = None) -> requests.Response:
        """Rate-limited GET request."""
        elapsed = time.time() - self._last_request
        if elapsed < self.REQUEST_DELAY:
            time.sleep(self.REQUEST_DELAY - elapsed)
        url = f"{self.base_url}{path}"
        headers = {"Accept": accept} if accept else None
        r = self.session.get(url, timeout=60 if accept else 30, headers=headers)
        self._last_request = time.time()
        r.raise_for_status()
        return r

    def enumerate_laws(self) -> Iterator[dict]:
        """Yield law stubs from the lightweight_index endpoint."""
        r = self._get(f"/api/{self.lang}/texts_of_law/lightweight_index")
        data = r.json()

        total = 0
        stubs = []
        for _cat_id, laws in data.items():
            for law in laws:
                total += 1
                stubs.append({
                    "id": law["id"],
                    "sr_number": law["systematic_number"],
                    "title": law["title"],
                    "abrogated": law.get("abrogated", False),
                    "structured_document_id": law.get("structured_document_id"),
                })

        self.portal_count = total
        logger.info(f"{self.canton}: {total} laws in lightweight_index")

        # Sort by SR number for deterministic ordering
        stubs.sort(key=lambda s: s["sr_number"])
        yield from stubs

    def fetch_law(self, stub: dict) -> list[dict] | None:
        """Every language version the portal publishes of one law.

        The canton's main language comes first. A bilingual or trilingual
        canton (BE de/fr, FR fr/de, VS de/fr, GR de/rm/it) publishes the
        same act in each of its languages; each one is its own row, as the
        DB keys laws by (id, language). Before 2026-12-02 only the main
        language was fetched, so the French text of a Bernese act and the
        German text of a Fribourg act were missing.
        """
        primary = self._fetch_language(stub, self.lang)
        if primary is None:
            return None
        others = primary.pop("_other_languages", [])
        rows = [primary]
        for lang in others:
            try:
                row = self._fetch_language(stub, lang)
            except requests.HTTPError as e:
                logger.warning(f"{self.canton} {stub['sr_number']} [{lang}]: {e}")
                continue
            if row is not None:
                row.pop("_other_languages", None)
                rows.append(row)
        return rows

    def _fetch_language(self, stub: dict, lang: str) -> dict | None:
        """One language version: structured text, or the portal's PDF.

        Acts the portal holds without a structured document (intercantonal
        agreements, treaties, annexes, older resolutions) still carry the
        official PDF (`pdf_link_tol`). Those were skipped until 2026-12-02,
        which left several hundred acts in force out of the mirror; they
        are now read from that PDF and marked `text_source: lexwork_pdf`.
        """
        sr = stub["sr_number"]
        try:
            r = self._get(f"/api/{lang}/texts_of_law/{sr}/show_as_json")
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                logger.warning(f"{self.canton} {sr} [{lang}]: 404")
                return None
            raise

        data = r.json()
        tol = data["text_of_law"]
        sv = tol.get("selected_version") or tol.get("current_version") or {}

        self._cur_lang = lang
        try:
            jc = sv.get("json_content")
            if jc:
                content_node = jc["document"].get("content", {})
                articles: list[dict] = []
                full_text_parts: list[str] = []
                self._walk_tree(content_node, articles, full_text_parts)
                full_text = "\n\n".join(full_text_parts)
                text_source = "lexwork"
                if not full_text.strip():
                    # Acts without articles (BS: 194 Grossrats- and
                    # Regierungsratsbeschlüsse, notices, old concordats) keep
                    # their whole text in the header's ingress; the content
                    # tree is empty. Until 2026-12-02 they came out blank and
                    # were dropped.
                    full_text = self._header_text(jc["document"], lang)
            if not jc or not full_text.strip():
                pdf_url = sv.get("pdf_link_tol") or tol.get("pdf_link")
                if not pdf_url:
                    logger.debug(f"{self.canton} {sr} [{lang}]: no text and no PDF")
                    return None
                full_text, articles = self._pdf_text(pdf_url, sr)
                if not full_text:
                    return None
                text_source = "lexwork_pdf"
        finally:
            self._cur_lang = self.lang

        others = []
        for entry in sv.get("available_languages") or []:
            code = ((entry or {}).get("language") or {}).get("iso639_1_code")
            if code and code != lang and code not in others:
                others.append(code)

        return {
            "canton": self.canton,
            "sr_number": tol["systematic_number"],
            "title": tol["title"],
            "abbreviation": tol.get("abbreviation") or "",
            "language": lang,
            "is_active": not tol.get("abrogated", False),
            "category": self._infer_category(tol),
            "original_url": f"{self.base_url}/app/{lang}/texts_of_law/{sr}",
            "version_active_since": sv.get("publication_enactment") or tol.get("publication_enactment") or "",
            "date_of_decision": tol.get("date_of_decision") or "",
            "text_source": text_source,
            "full_text": full_text,
            "articles": articles,
            "_other_languages": others,
        }

    def _pdf_text(self, url: str, sr: str) -> tuple[str, list[dict]]:
        """Text and articles of the portal's PDF of an act.

        Some cantons link the PDF under their own domain (bdlf.fr.ch,
        gdb.ow.ch, gesetze.gl.ch, gesetze.nw.ch), which serves the same
        LexWork instance; the clex.ch host answers the same path with a
        redirect there. Such a link is fetched by its path on our own host.
        Any other off-host link is refused.
        """
        parsed = urlparse(url)
        if parsed.netloc == self.host:
            path = parsed.path
        elif _LEXWORK_PDF_PATH.match(parsed.path or ""):
            path = parsed.path
        else:
            logger.warning(f"{self.canton} {sr}: PDF off-host, not fetched: {url}")
            return "", []
        if parsed.query:
            path = f"{path}?{parsed.query}"
        r = self._get(path, accept="application/pdf, */*")
        if not r.content.startswith(b"%PDF"):
            logger.warning(f"{self.canton} {sr}: PDF link did not return a PDF")
            return "", []
        return pdf_to_text_and_articles(r.content)

    def _walk_tree(
        self,
        node: dict,
        articles: list[dict],
        full_text_parts: list[str],
        *,
        current_heading: str = "",
    ) -> None:
        """Recursively walk the LexWork document tree, extracting articles."""
        node_type = node.get("type", "")
        text_dict = node.get("text", {})
        title_text = text_dict.get(self._cur_lang, "")
        html_content = node.get("html_content", {}).get(self._cur_lang, "")

        if node_type == "title":
            # Section heading — remember for subsequent articles
            heading = title_text or self._html_to_text(html_content)
            if heading:
                number = node.get("number", {}).get(self._cur_lang, "")
                if number:
                    heading = f"{number} {heading}"
                full_text_parts.append(heading)
                current_heading = heading

        elif node_type == "article":
            # Extract article number
            number_raw = node.get("number", {}).get(self._cur_lang, "")
            art_num = self._clean_article_number(number_raw)

            # Article title/heading
            art_heading = title_text or ""

            # Collect paragraph texts from children
            para_parts = []
            for child in node.get("children", []):
                para_text = self._extract_paragraph(child)
                if para_text:
                    para_parts.append(para_text)

            art_text = "\n".join(para_parts)

            if art_text or art_heading:
                articles.append({
                    "article_num": art_num,
                    "heading": art_heading,
                    "text": art_text,
                })

                # Build full-text representation
                header = f"Art. {art_num}" if art_num else ""
                if art_heading:
                    header = f"{header} {art_heading}".strip()
                full_text_parts.append(header)
                if art_text:
                    full_text_parts.append(art_text)

            return  # Don't recurse further — children already processed

        # Recurse into children
        for child in node.get("children", []):
            self._walk_tree(child, articles, full_text_parts, current_heading=current_heading)

    def _extract_paragraph(self, node: dict) -> str:
        """Extract text from a paragraph or enumeration node."""
        node_type = node.get("type", "")
        html_content = node.get("html_content", {}).get(self._cur_lang, "")

        if node_type == "paragraph":
            text = self._html_to_text(html_content)
            # Recursively get child enumerations
            child_texts = []
            for child in node.get("children", []):
                ct = self._extract_paragraph(child)
                if ct:
                    child_texts.append(ct)
            if child_texts:
                text = text + "\n" + "\n".join(child_texts)
            return text

        elif node_type == "enumeration":
            text = self._html_to_text(html_content)
            child_texts = []
            for child in node.get("children", []):
                ct = self._extract_paragraph(child)
                if ct:
                    child_texts.append(ct)
            if child_texts:
                text = text + "\n" + "\n".join(child_texts)
            return text

        elif node_type in ("footnote_reference", "footnote"):
            return ""

        else:
            # Generic: extract text from html_content
            return self._html_to_text(html_content)

    def _header_text(self, document: dict, lang: str) -> str:
        """Text of an act held only in its header (title, date, ingress).

        The navigation line (`header_text`, e.g. "Gemeindeaufsicht:
        Verordnung | Gemeinden") and the repeated SR number are dropped;
        footnote markers ("[1]") are dropped as `_extract_paragraph` drops
        them in article text.
        """
        head = document.get("header") or {}
        raw = head.get(lang) if isinstance(head, dict) else head
        if not raw:
            return ""
        raw = re.sub(r"<h2 class=['\"]header_text['\"]>.*?</h2>", "", raw, flags=re.S)
        raw = re.sub(r"<h1 class=['\"]systematic_number['\"]>.*?</h1>", "", raw, flags=re.S)
        raw = re.sub(r"<a class=['\"]footnote['\"][^>]*>.*?</a>", "", raw, flags=re.S)
        lines = [ln for ln in self._html_to_text(raw).split("\n") if ln.strip() != "\xa0"]
        return "\n".join(lines).strip()

    def _html_to_text(self, html_str: str) -> str:
        """Convert LexWork HTML snippets to clean text preserving structure."""
        if not html_str:
            return ""

        # Replace <br> and block elements with newlines
        text = re.sub(r"<br\s*/?>", "\n", html_str)
        text = re.sub(r"</(?:p|div|li|tr)>", "\n", text)

        # Extract number spans and text content
        # <span class='number'>1</span> → "1 "
        text = re.sub(r"<span\s+class=['\"]number['\"]>([^<]*)</span>", r"\1 ", text)
        # <span class='text_content'>...</span> → content
        text = re.sub(r"<span\s+class=['\"]text_content['\"]>", "", text)
        # <span class='article_symbol'>§</span> → §
        text = re.sub(r"<span\s+class=['\"]article_symbol['\"]>([^<]*)</span>", r"\1", text)

        # Strip remaining tags
        text = re.sub(r"<[^>]+>", "", text)

        # Decode HTML entities
        text = html.unescape(text)

        # Clean up whitespace (preserve newlines)
        lines = []
        for line in text.split("\n"):
            line = re.sub(r"[ \t]+", " ", line).strip()
            if line:
                lines.append(line)

        return "\n".join(lines)

    def _clean_article_number(self, raw: str) -> str:
        """Clean article number: '§&nbsp;1' → '1', 'Art.&nbsp;5a' → '5a'."""
        text = html.unescape(raw)
        text = re.sub(r"^[§Art.\s]+", "", text).strip()
        return text

    def _infer_category(self, tol: dict) -> str:
        """Infer law category from title patterns.

        German titles match on substrings (Steuergesetz, Vollziehungs-
        verordnung). French, Italian and Romansh titles (FR, BE fr, VS fr,
        GR it/rm) match on whole words and get the same German label, so a
        category filter finds an act in each of its languages. Before
        2026-12-02 every non-German row had no category.
        """
        title = (tol.get("title") or "").lower()
        if "verordnung" in title:
            return "Verordnung"
        if "gesetz" in title:
            return "Gesetz"
        if "dekret" in title:
            return "Dekret"
        if "konkordat" in title or "vereinbarung" in title:
            return "Konkordat"
        if "reglement" in title:
            return "Reglement"
        if "verfassung" in title:
            return "Verfassung"
        for label, pattern in _ROMANCE_CATEGORIES:
            if pattern.search(title):
                return label
        return ""
