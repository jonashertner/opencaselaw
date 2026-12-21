"""
Preisüberwacher Scraper (Eidg. Preisüberwacher / Swiss Price Supervisor)
========================================================================
Scrapes the Price Supervisor's own decisions from preisueberwacher.admin.ch.

The site was rebuilt in autumn 2026 (the old /pue/de/home/dokumentation/publikationen/
pages answer 404 since at least 2026-11-10). The Price Supervisor's own output now sits on:

* /de/formelle-entscheide       — formal decisions (Verfügungen)
* /de/einvernehmliche-regelungen — amicable settlements
* the "Anträge" section of each topic page for municipalities and cantons (water, waste
  water, waste, district heating, gas, …): the recommendations to the authorities under
  Art. 14 PüG. The topic pages are found through /de/sie-vertreten-eine-gemeinde and
  /de/sie-vertreten-einen-kanton; the cantonal pages repeat the municipal lists, so PDFs
  are de-duplicated by URL.

Each entry is an <a class="download-item"> to a /dam/de/sd-web/<token>/<file>.pdf with
an <h4> title and meta items "PDF", size, upload date ("8. Dezember 2026").

IMPORTANT — the "formelle Entscheide" page also lists the *subsequent appellate rulings*
(BGer/BVGer/cantonal) reviewing the Preisüberwacher decision. Those courts are already in
our corpus, so ingesting them here would duplicate AND mislabel them under court=preisueberwacher.
COURT_RULING_RE filters them out; we keep only the Preisüberwacher's own output. Verified
beyond-es gap (not aggregated by entscheidsuche).

A listing page that fails, or that shows no documents at all, is reported as an ERROR and
fails the run once every other page has been read: a moved page must not look like a quiet
night (the 2026 move went unnoticed for weeks behind "+0 new, Errors: 0").
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup

from base_scraper import BaseScraper
from models import Decision, detect_language, extract_citations, make_decision_id, parse_date
from scrapers.elcom import PUB_DATE_PATTERN, _extract_pdf_text, _slugify

logger = logging.getLogger(__name__)

BASE_URL = "https://www.preisueberwacher.admin.ch"
# (page, decision type) — every download item on these pages is a candidate.
LISTING_PAGES = [
    (f"{BASE_URL}/de/formelle-entscheide", "Verfügung"),
    (f"{BASE_URL}/de/einvernehmliche-regelungen", "Einvernehmliche Regelung"),
]
# Index pages whose links lead to the topic pages for municipalities and cantons.
TOPIC_HUBS = [
    f"{BASE_URL}/de/sie-vertreten-eine-gemeinde",
    f"{BASE_URL}/de/sie-vertreten-einen-kanton",
]
# Sections of a topic page that hold the Price Supervisor's own output, by title.
TOPIC_SECTIONS = [
    (re.compile(r"^Antr[äa]ge$", re.IGNORECASE), "Empfehlung"),
    (re.compile(r"^Einvernehmliche Regelungen?$", re.IGNORECASE), "Einvernehmliche Regelung"),
    (re.compile(r"^Formelle Entscheide$", re.IGNORECASE), "Verfügung"),
]
# Navigation links on a hub that are not topic pages.
HUB_SKIP_RE = re.compile(
    r"^/de/(sie-vertreten|informationen|mitteilungen|kontakt|blog|newsletter|preisbeanstandung"
    r"|haeufige-fragen|die-preisueberwachung|offentlichkeitsarbeit|preisvergleiche)", re.IGNORECASE)
# Documents the 2026 rebuild re-filed under a new file name, so under a new docket
# slug: "<new docket>\t<decision_id already held>", matched by identical PDF text.
ALIAS_SEED = Path(__file__).resolve().parent / "seeds" / "preisueberwacher.aliases.tsv"
GERMAN_MONTHS = {m: i for i, m in enumerate(
    ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
     "september", "oktober", "november", "dezember"], 1)}
META_DATE_RE = re.compile(r"^(\d{1,2})\.\s*([A-Za-zäÄ]+)\s+(\d{4})$")
# The letterhead date of a recommendation or settlement: "Bern, 2. Dezember 2026",
# "Berne, le 3 mars 2025", "Berna, 13 marzo 2025".
LETTER_DATE_RE = re.compile(
    r"\bBern[ae]?,?\s+(?:den\s+|le\s+)?(\d{1,2}\.?\s*(?:[A-Za-zÀ-ÿ]+|\d{1,2}\.)\s*\d{4})")

TEXT_DATE_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
PDF_SIZE_SUFFIX_RE = re.compile(r"\s*\(PDF,[^)]*\)\s*$", re.IGNORECASE)
# Other authorities' decisions listed alongside the Preisüberwacher's own (appellate
# rulings reviewing a PUE decision + Federal Council decisions on regulated prices). They
# belong to their own court, so exclude them here to avoid duplication + mislabeling.
COURT_RULING_RE = re.compile(
    r"gerichtsurteil|gerichtsentscheid|bundesgericht|bundesverwaltungsgericht"
    r"|kantonsgericht|verwaltungsgericht|obergericht|\bdtf\b|\barrêt\b|\burteil\b"
    r"|\bsentenza\b|bezirksrat|tribunal"
    r"|bundesratsbeschluss|bundesratsentscheid|conseil f[ée]d[ée]ral|consiglio federale",
    re.I,
)


def _meta_date(value: str) -> date | None:
    """ "8. Dezember 2026" (the page's upload date) → date."""
    m = META_DATE_RE.match((value or "").strip())
    if not m or m.group(2).lower() not in GERMAN_MONTHS:
        return None
    try:
        return date(int(m.group(3)), GERMAN_MONTHS[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def _asset_token(pdf_url: str) -> str:
    """The asset id of a /dam/de/sd-web/<token>/<file>.pdf link, lower-cased."""
    parts = pdf_url.split("?")[0].rstrip("/").split("/")
    token = parts[-2] if len(parts) >= 2 else ""
    return re.sub(r"[^a-z0-9]+", "", token.lower()) or "x"


def _load_aliases() -> dict[str, str]:
    if not ALIAS_SEED.exists():
        return {}
    out = {}
    for line in ALIAS_SEED.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            new_docket, held_id = line.split("\t")[:2]
            out[new_docket.strip()] = held_id.strip()
    return out


def _download_item(a) -> dict:
    """Title, PDF link and upload date of one <a class="download-item">."""
    title_el = a.select_one(".download-item__title")
    title = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
    title = PDF_SIZE_SUFFIX_RE.sub("", re.sub(r"\s+", " ", title)).strip()
    metas = [m.get_text(" ", strip=True) for m in a.select(".meta-info__item")]
    published = next((m for m in reversed(metas) if META_DATE_RE.match(m)), "")
    return {"href": a.get("href") or "", "title": title, "published": published}


class PreisueberwacherScraper(BaseScraper):
    """Scraper for the Swiss Price Supervisor's own decisions/recommendations."""

    REQUEST_DELAY = 2.0
    TIMEOUT = 120

    @property
    def court_code(self) -> str:
        return "preisueberwacher"

    def _listing_items(self, url: str, sections=None) -> list[tuple[dict, str]]:
        """(item, decision type) for the download items of one page.

        ``sections`` limits a topic page to the accordion sections whose title matches,
        each with its own type; None takes every item on the page."""
        resp = self.get(url)
        soup = BeautifulSoup(resp.text, "html.parser")
        out = []
        if sections is None:
            return [(_download_item(a), None) for a in soup.select("a.download-item")]
        for li in soup.select("li.accordion__item"):
            title_el = li.select_one(".accordion__title")
            title = title_el.get_text(" ", strip=True) if title_el else ""
            for rx, dtype in sections:
                if rx.match(title):
                    out.extend((_download_item(a), dtype) for a in li.select("a.download-item"))
                    break
        return out

    def _topic_pages(self, failures: list[str]) -> list[str]:
        pages: list[str] = []
        for hub in TOPIC_HUBS:
            try:
                html = self.get(hub).text
            except Exception as e:
                logger.error(f"[preisueberwacher] listing {hub} failed: {e}")
                failures.append(hub)
                continue
            found = 0
            for href in BeautifulSoup(html, "html.parser").find_all("a", href=True):
                path = href["href"].split("#")[0].split("?")[0]
                path = path.removeprefix(BASE_URL)
                if not path.startswith("/de/") or path.count("/") != 2 or HUB_SKIP_RE.match(path):
                    continue
                full = BASE_URL + path
                found += 1
                if full not in pages:
                    pages.append(full)
            if not found:
                logger.error(f"[preisueberwacher] listing {hub} failed: no topic pages linked")
                failures.append(hub)
        return pages

    def discover_new(self, since_date=None) -> Iterator[dict]:
        seen_urls: set[str] = set()
        found = 0
        failures: list[str] = []
        aliases = _load_aliases()
        sources = [(url, dtype, None) for url, dtype in LISTING_PAGES]
        sources += [(url, None, TOPIC_SECTIONS) for url in self._topic_pages(failures)]
        candidates: list[dict] = []
        for listing_url, page_type, sections in sources:
            try:
                items = self._listing_items(listing_url, sections)
            except Exception as e:
                logger.error(f"[preisueberwacher] listing {listing_url} failed: {e}")
                failures.append(listing_url)
                continue
            if sections is None and not items:
                # The two main lists are never empty; an empty one means the page moved.
                logger.error(f"[preisueberwacher] listing {listing_url} failed: no documents listed")
                failures.append(listing_url)
                continue
            for item, section_type in items:
                href = item["href"]
                if not href or ".pdf" not in href.lower():
                    continue
                text = item["title"]
                fn = unquote(href.split("?")[0].split("/")[-1])
                # drop appellate rulings (already in corpus under their own court)
                if COURT_RULING_RE.search(text) or COURT_RULING_RE.search(fn):
                    continue

                pdf_url = href if href.startswith("http") else urljoin(BASE_URL, href)
                if pdf_url in seen_urls:
                    continue
                seen_urls.add(pdf_url)
                stem = fn.rsplit(".pdf", 1)[0]
                candidates.append({
                    "slug": _slugify(stem) or _slugify(text) or "pue-decision",
                    "fn": fn, "text": text, "stem": stem, "pdf_url": pdf_url,
                    "published": item.get("published") or "",
                    "decision_type": section_type or page_type,
                })

        # Different documents can share a file name (the settlements list has several
        # "Einvernehmliche Regelung mit der Schweizerischen Post AG.pdf" of different
        # years). The docket is the file-name slug, as before the rebuild; a slug listed
        # under several PDFs takes the asset token of each instead, so no document is
        # skipped as "known" because a namesake was fetched.
        slug_count = Counter(c["slug"] for c in candidates)
        for c in candidates:
            docket = c["slug"]
            if slug_count[docket] > 1:
                docket = f"{docket}-{_asset_token(c['pdf_url'])}"

            decision_date_str = None
            tm = TEXT_DATE_RE.search(c["text"])
            if tm:
                decision_date_str = f"{tm.group(1)}.{tm.group(2)}.{tm.group(3)}"
            else:
                pm = PUB_DATE_PATTERN.search(c["fn"])
                if pm:
                    decision_date_str = f"{pm.group(1)}. {pm.group(2)} {pm.group(3)}"

            decision_id = make_decision_id("preisueberwacher", docket)
            held_as = aliases.get(docket)
            if self.state.is_known(decision_id) or (held_as and self.state.is_known(held_as)):
                continue
            if since_date and decision_date_str:
                parsed = parse_date(decision_date_str)
                if parsed and parsed < since_date:
                    continue

            found += 1
            yield {
                "docket_number": docket,
                "decision_date": decision_date_str or "",
                "publication_date": c["published"],
                "pdf_url": c["pdf_url"],
                "title": c["text"] or c["stem"],
                "decision_type": c["decision_type"],
            }
        logger.info(f"[preisueberwacher] Found {found} new decisions ({len(seen_urls)} PDFs)")
        if failures:
            # Raised after the walk, so whatever the other pages listed is already
            # fetched; the non-zero exit marks the run FAILED in scraper_health.json.
            raise RuntimeError(
                f"[preisueberwacher] {len(failures)} listing page(s) failed: {', '.join(failures)}")

    def fetch_decision(self, stub: dict) -> Decision | None:
        pdf_url = stub["pdf_url"]
        docket = stub["docket_number"]
        try:
            resp = self.get(pdf_url)
        except Exception as e:
            logger.error(f"[preisueberwacher] Failed to download PDF for {docket}: {e}")
            return None
        full_text = _extract_pdf_text(resp.content)
        if not full_text or len(full_text.strip()) < 50:
            logger.warning(f"[preisueberwacher] No text extracted from {docket}")
            return None
        full_text = self.clean_text(full_text)
        decision_date = parse_date(stub.get("decision_date", ""))
        if not decision_date:
            lm = LETTER_DATE_RE.search(full_text[:3000])
            if lm:
                decision_date = parse_date(lm.group(1))
        return Decision(
            decision_id=make_decision_id("preisueberwacher", docket),
            court="preisueberwacher",
            canton="CH",
            docket_number=docket,
            decision_date=decision_date,
            publication_date=_meta_date(stub.get("publication_date") or ""),
            language=detect_language(full_text),
            title=stub.get("title"),
            legal_area="Preisüberwachungsrecht",
            decision_type=stub.get("decision_type") or "Verfügung",
            full_text=full_text,
            source_url=pdf_url,
            pdf_url=pdf_url,
            cited_decisions=extract_citations(full_text),
            scraped_at=datetime.now(timezone.utc),
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Scrape Preisüberwacher decisions")
    parser.add_argument("--since", type=str)
    parser.add_argument("--max", type=int, default=5)
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for noisy in ("pdfminer", "pdfplumber", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    since = date.fromisoformat(args.since) if args.since else None
    scraper = PreisueberwacherScraper()
    decisions = scraper.run(since_date=since, max_decisions=args.max)
    scraper.mark_run_complete(decisions)
    for d in decisions:
        print(f"  {d.decision_id}  {d.decision_date}  {len(d.full_text)} chars  {(d.title or '')[:50]}")
    print(f"\nScraped {len(decisions)} Preisüberwacher decisions")
