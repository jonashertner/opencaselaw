"""Work identity and access class for scholarship records.

Two questions the like-for-like count against BGEx's LiterEx has to answer
for every record, whatever source it came from:

* Which WORK is it? Records from different sources describe the same work
  (a thesis in ZORA and in swisscovery; a book in Helveticat and in
  swisscovery). Records are merged when they share a DOI, an ISBN, or a
  normalised title + year (title + year + first author for short or generic
  titles, so "Editorial" 2015 in two journals stays two works).
* What can a reader get? ``full_text`` (we hold the text), ``oa_link`` (a
  free online copy at the source: an OA repository file, an e-periodica or
  e-rara facsimile) or ``catalogue_only`` (bibliographic record only:
  closed-access repository entries and library-catalogue records).

Pure functions; no I/O. Used by scripts/scholarship_ws4_counts.py.
"""
from __future__ import annotations

import re
import unicodedata

ACCESS_ORDER = ("full_text", "oa_link", "catalogue_only")

# Sources whose every record links a free online facsimile at the source.
_FREE_FACSIMILE_SOURCES = ("e_periodica_", "erara_")

_CLOSED_RE = re.compile(
    r"closedaccess|restrictedaccess|embargoedaccess|metadata.?only|"
    r"\brestricted\b|\bembargo|\bclosed\b", re.I)
_OPEN_RE = re.compile(
    r"openaccess|open access|^cc[- ]|creativecommons|publicdomain|"
    r"\bpdm\b|vocab/nkc|^oa-", re.I)

_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:|info:doi/)", re.I)
_ISBN_CAND_RE = re.compile(r"(?:isbn[:\s]*)?((?:97[89][\s-]?)?(?:[0-9][\s-]?){9}[0-9Xx])", re.I)

_GENERIC_TITLES = {
    "editorial", "vorwort", "einleitung", "introduction", "preface", "avant propos",
    "inhaltsverzeichnis", "table des matieres", "sommaire", "inhalt", "index",
    "register", "bibliographie", "bibliography", "literatur", "rezensionen",
    "buchbesprechungen", "comptes rendus", "recensioni", "nachruf", "necrologie",
    "mitteilungen", "varia", "chronik", "chronique", "titelblatt", "impressum",
    "abstracts", "summary", "zusammenfassung", "resume", "conclusion", "schluss",
    "anhang", "annexe", "errata", "berichtigung", "jahresbericht", "rapport annuel",
}


def normalize_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    s = _DOI_PREFIX_RE.sub("", raw.strip()).strip().lower()
    return s if s.startswith("10.") and "/" in s else None


def _isbn13(digits: str) -> str | None:
    digits = digits.upper()
    if len(digits) == 10:
        if not digits[:9].isdigit():
            return None
        core = "978" + digits[:9]
    elif len(digits) == 13 and digits.isdigit() and digits[:3] in ("978", "979"):
        core = digits[:12]
    else:
        return None
    check = (10 - sum((3 if i % 2 else 1) * int(c)
                      for i, c in enumerate(core)) % 10) % 10
    return core + str(check)


def isbns_of(rec: dict) -> set[str]:
    """ISBN-13s named by a record (its isbn fields, or identifiers that are
    explicitly ISBNs — never a bare digit run from an arbitrary identifier)."""
    vals: list[str] = []
    for k in ("isbn", "isbns"):
        v = rec.get(k)
        if isinstance(v, str):
            vals.append(v)
        elif isinstance(v, list):
            vals.extend(x for x in v if isinstance(x, str))
    for ident in rec.get("all_identifiers") or []:
        if isinstance(ident, str) and "isbn" in ident.lower():
            vals.append(ident)
    out: set[str] = set()
    for v in vals:
        for m in _ISBN_CAND_RE.finditer(v):
            n = _isbn13(re.sub(r"[\s-]", "", m.group(1)))
            if n:
                out.add(n)
    return out


def norm_title(title: str | None) -> str:
    if not title:
        return ""
    s = unicodedata.normalize("NFKD", title)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("ß", "ss")
    s = re.sub(r"[\[\]]", " ", s)              # catalogue brackets "[Decretales]"
    s = re.sub(r"[^0-9a-z]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _first_author_token(rec: dict) -> str:
    authors = rec.get("authors")
    if isinstance(authors, str):
        authors = [a for a in authors.split(";")]
    for a in authors or []:
        t = norm_title(str(a).split(",")[0])
        if t:
            return t.split(" ")[0]
    return ""


def clean_year(y, *, max_year: int) -> int | None:
    try:
        y = int(y)
    except (TypeError, ValueError):
        return None
    return y if 1400 <= y <= max_year else None


def title_key(rec: dict, year: int | None) -> str | None:
    t = norm_title(rec.get("title"))
    if not t or year is None:
        return None
    if t in _GENERIC_TITLES or len(t) < 20 or len(t.split()) < 3:
        au = _first_author_token(rec)
        if not au:
            return None
        return f"t:{t[:200]}|{year}|{au}"
    return f"t:{t[:200]}|{year}"


# A chapter carries its host book's ISBN and often the book's DOI (ZORA
# "Book Section", ETH "bookpart" — checked on the Dec 2026 shards), so the
# identifiers of a part identify the host, not the part.
_PART_RE = re.compile(
    r"part|section|chapter|kapitel|contribution|beitrag|incollection|inbook|"
    r"inproceedings|conference|aufsatz", re.I)
# Journal articles have their own DOI but no ISBN of their own.
_ARTICLE_RE = re.compile(r"article|artikel|journal|zeitschrift|review|rezension", re.I)


def is_part(rec: dict) -> bool:
    types = " ".join(str(t) for t in rec.get("types_raw") or [])
    return rec.get("pub_type") == "chapter" or bool(_PART_RE.search(types))


def is_article(rec: dict) -> bool:
    types = " ".join(str(t) for t in rec.get("types_raw") or [])
    return (rec.get("pub_type") == "article" and bool(types) and
            bool(_ARTICLE_RE.search(types))) or rec.get("marc_bib_level") in ("a", "b")


def work_keys(rec: dict, *, max_year: int) -> list[str]:
    keys = []
    part = is_part(rec)
    doi = normalize_doi(rec.get("doi"))
    if doi and not part:
        keys.append("d:" + doi)
    if not part and not is_article(rec):
        keys.extend("i:" + i for i in sorted(isbns_of(rec)))
    tk = title_key(rec, clean_year(rec.get("year"), max_year=max_year))
    if tk:
        keys.append(tk)
    return keys


def classify_access(rec: dict, *, has_full_text: bool = False,
                    source: str | None = None) -> str:
    """full_text > oa_link > catalogue_only, from what the record shows.

    Conservative: a repository record whose rights field is empty or says
    something we cannot read as open counts as catalogue_only unless it
    names a PDF; a closed / restricted / embargoed / metadata-only record
    is catalogue_only whatever else it says."""
    if has_full_text or rec.get("full_text"):
        return "full_text"
    src = source or rec.get("source") or ""
    explicit = rec.get("access")
    if explicit in ACCESS_ORDER:
        return explicit
    if src.startswith(_FREE_FACSIMILE_SOURCES):
        return "oa_link"
    rights = " ".join(str(x) for x in (
        [rec.get("license") or ""] + list(rec.get("rights_raw") or [])))
    if _CLOSED_RE.search(rights):
        return "catalogue_only"
    if _OPEN_RE.search(rights.strip()) or any(
            _OPEN_RE.search(str(r).strip()) for r in rec.get("rights_raw") or []):
        return "oa_link"
    if rec.get("pdf_url") or "application/pdf" in (rec.get("formats") or []):
        return "oa_link"
    return "catalogue_only"


class UnionFind:
    def __init__(self) -> None:
        self.parent: list[int] = []

    def add(self) -> int:
        self.parent.append(len(self.parent))
        return len(self.parent) - 1

    def find(self, x: int) -> int:
        p = self.parent
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)
