"""Working official links for courts whose stored links died (2026-12-20).

FR and ZG publish on Tribuna VTPlus. The link we stored there is a download
address carrying an ENCRYPTED document path. Both portals changed the
encryption (FR ~August/September 2026, ZG ~1 December 2026), and since then
every older address answers HTTP 500, ours and the entscheidsuche copies
alike. The portals' own "copy link" button yields an address that names the
document by its id instead, and that one carries no key:

    https://publicationtc.fr.ch/?dec=<doc_id>&index=TC&locale=fr

27 of 27 sampled addresses (FR 2015-2026, ZG 2023-2026) opened the ruling we
hold. The page answers HTTP 200 whatever the id is, so a status check proves
nothing: render it.

The ZG Verwaltungsgericht (same key change as the Obergericht) and GR (the
2026-10-21/22 upgrade changed the key; every stored address answers the
Tribuna error page) went the same way: 10 of 10 sampled hex addresses dead at
each. Their permalinks were checked the same way: ZG VG 16 of 16, GR 16 of 16
opened the ruling we hold (2026-12-20). BE and SZ still accept their hex
addresses and are not listed here.

The ids come from one full listing of each portal, stored in
scrapers/cantonal/seeds/<court>.permalinks.tsv (docket, decision date, doc_id).
A fourth column is the date WE hold where the portal states none or another;
it is set only where the document's text was compared with ours and matched.
Rulings scraped later carry the permalink already (base_tribuna, PERMALINK).

JU still accepts the old addresses; its entscheidsuche copies only need the
court's own host back.
"""
from __future__ import annotations

import functools
import logging
import re
from pathlib import Path

logger = logging.getLogger("official_links")

SEEDS = Path(__file__).resolve().parent / "scrapers" / "cantonal" / "seeds"

# court -> (portal, index code the permalink needs, interface language)
PERMALINK_PORTALS = {
    "fr_gerichte": ("https://publicationtc.fr.ch", "TC", "fr"),
    "zg_obergericht": ("https://obergericht.zg.ch", "TRI", "de"),
    "zg_verwaltungsgericht": ("https://verwaltungsgericht.zg.ch", "TRI", "de"),
    # one portal, one index for every GR court (all 17,923 rows on 2026-12-20)
    "gr_gerichte": ("https://entscheidsuche.gr.ch", "OG", "de"),
}
JU_PORTAL = "https://jurisprudence.jura.ch"

_RE_DOC_ID = re.compile(r"[0-9a-f]{32}")
# entscheidsuche put its own downloader in front of the portal's path:
# .../fr_helper/download.php?pfad=/tribunavtplus/ServletDownload/X&path=...
_RE_HELPER = re.compile(
    r"https?://(?:www\.)?entscheidsuche\.ch/(?:fr|ju|zg)_helper/download\.php")
_RE_HELPER_PATH = re.compile(
    _RE_HELPER.pattern + r"\?pfad=(/tribunavtplus/ServletDownload/[^?&]+)[?&](.+)")
# Download tokens of the encryption in use today are base64; the dead ones are hex.
_RE_LIVE_TOKEN = re.compile(r"[?&]path=AAAA")


def permalink(court: str, doc_id: str | None) -> str | None:
    """The portal's own link to one document, or None without a valid id."""
    portal = PERMALINK_PORTALS.get(court)
    if not portal or not doc_id or not _RE_DOC_ID.fullmatch(doc_id):
        return None
    base, index, locale = portal
    return f"{base}/?dec={doc_id}&index={index}&locale={locale}"


def docket_key(docket: str | None) -> str:
    """'601_2025_145' and '601 2025 145' name the same docket."""
    return re.sub(r"[\s_]+", " ", docket or "").strip().upper()


@functools.cache
def _seed(court: str) -> dict[str, tuple[tuple[str, str, bool], ...]]:
    """docket -> ((date, doc_id, text-verified), ...) from the stored listing."""
    out: dict[str, list[tuple[str, str, bool]]] = {}
    path = SEEDS / f"{court}.permalinks.tsv"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        logger.warning("%s missing: %s links fall back to the portal page", path.name, court)
        return {}
    for line in lines:
        if not line or line.startswith("#"):
            continue
        docket, date, doc_id, *held = line.split("\t")
        docs = out.setdefault(docket_key(docket), [])
        docs.append((date, doc_id, False))
        docs.extend((d, doc_id, True) for d in held)
    return {k: tuple(v) for k, v in out.items()}


def lookup(court: str, docket: str | None, decision_date) -> str | None:
    """doc_id of a held ruling, or None when the listing does not settle it.

    Docket and date must both agree. A row without a date may take the
    docket's document when the portal lists exactly one; two documents with
    the same docket and date stay unresolved rather than guessed, unless the
    text comparison (fourth column) settled which one we hold.
    """
    docs = _seed(court).get(docket_key(docket), ())
    date = str(decision_date)[:10] if decision_date else ""
    if not date:
        hits = {doc for _, doc, _ in docs}
        return hits.pop() if len(hits) == 1 else None
    for verified in (True, False):
        hits = {doc for d, doc, v in docs if d == date and v is verified}
        if len(hits) == 1:
            return hits.pop()
        if hits:
            return None
    return None


def official_links(
    court: str, docket: str | None, decision_date,
    source_url: str | None, pdf_url: str | None,
) -> tuple[str | None, str | None]:
    """(source_url, pdf_url) with every dead link replaced.

    Only links into the portals above are touched; a ZG Obergericht ruling
    from the GVP collection (bgs.zg.ch) keeps its own. pdf_url goes to None
    where it was an encrypted download address: the page the permalink opens
    has the PDF button, and that address is the part that dies.
    Idempotent.
    """
    if court == "ju_gerichte":
        return _ju_direct(source_url), _ju_direct(pdf_url)
    if court not in PERMALINK_PORTALS:
        return source_url, pdf_url
    base = PERMALINK_PORTALS[court][0]

    def ours(url: str | None) -> bool:
        return bool(url) and (url.startswith(base) or bool(_RE_HELPER.match(url)))

    new_pdf = None if ours(pdf_url) else pdf_url
    if not ours(source_url) or "/?dec=" in source_url:
        return source_url, new_pdf
    link = permalink(court, lookup(court, docket, decision_date))
    if link:
        return link, new_pdf
    if source_url.startswith(base) and _RE_LIVE_TOKEN.search(source_url):
        return source_url, new_pdf      # works today, and nothing better is known
    return f"{base}/", new_pdf


def _ju_direct(url: str | None) -> str | None:
    if not url or not _RE_HELPER.match(url):
        return url
    m = _RE_HELPER_PATH.fullmatch(url)
    return f"{JU_PORTAL}{m[1]}?{m[2]}" if m else f"{JU_PORTAL}/"
