#!/usr/bin/env python3
"""Library-catalogue harvester: Ex Libris Alma SRU (MARCXML) → JSONL shard.

Two catalogues speak the same Alma SRU dialect:

* Helveticat, the Swiss National Library's catalogue of Swiss publications
  (``nb-helveticat.alma.exlibrisgroup.com/view/sru/41SNL_51_INST``);
* swisscovery, the network catalogue of ~490 Swiss academic libraries (SLSP,
  ``swisscovery.slsp.ch/view/sru/41SLSP_NETWORK``).

Both are harvested as CATALOGUE-ONLY records: bibliographic metadata, no text.
Every record says so in its ``access`` field, and the count script reports
these records apart from full-text and open-access-link records.

Law filter (verified live 2026-12-02): the records' own classification —
Dewey 340 (the DNB/Swiss subject group "Recht"), the full Dewey numbers
341–349, and UDC 34 — combined with ``country_of_publication=sz`` where the
catalogue is not Swiss by definition (swisscovery). No keyword guessing.

Alma SRU returns at most the first 10,000 hits of a query, so the query is cut
into publication-year slices, bisected until each slice is under the cap, plus
one slice for records without a publication year. Each completed slice is
written to ``.sru_slices/<source>/<slice>.jsonl`` (atomic), and the shard is
assembled from the slice files. A run killed by the weekly budget therefore
loses only the slice in flight; the next run resumes with the slices that are
missing or oldest. Slices for the current and previous year are refreshed
every ``RECENT_EVERY_DAYS`` (new publications); older slices every
``FULL_EVERY_DAYS``. On other weeks the source costs seconds.

Usage:
    python -m scrapers.scholarship.sru_alma --source helveticat_law
    python -m scrapers.scholarship.sru_alma --source swisscovery_law --budget-seconds 600
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

log = logging.getLogger("scholarship.sru_alma")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "output" / "legal_scholarship"
SLICE_DIRNAME = ".sru_slices"

SRU_NS = "http://www.loc.gov/zing/srw/"
MARC_NS = "http://www.loc.gov/MARC21/slim"
DIAG_NS = "http://www.loc.gov/zing/srw/diagnostic/"

RESULT_CAP = 10_000          # Alma: "results are limited to the first 10000"
SLICE_TARGET = 9_500         # bisect until a slice is safely under the cap
PAGE_SIZE = 50               # Alma SRU maximumRecords ceiling
# A catalogue changes slowly and a re-walk is expensive (swisscovery's two
# most recent years are ~11k records, ~7 minutes of the weekly budget), so
# recent years refresh monthly and older years twice a year.
RECENT_EVERY_DAYS = int(os.environ.get("OCL_SCHOLARSHIP_CATALOGUE_RECENT_DAYS", "28"))
FULL_EVERY_DAYS = int(os.environ.get("OCL_SCHOLARSHIP_CATALOGUE_FULL_DAYS", "180"))
YEAR_FLOOR = 1000
USER_AGENT = "OpenCaseLaw-scholarship/0.1 (+https://opencaselaw.ch)"

# Dewey 340 = subject group "Recht" (DNB/NB Sachgruppe, 082 $2 23sdnb);
# 341*–349* = full Dewey numbers; UDC 34 = law (older NB cataloguing).
LAW_CLASS_CQL = "(" + " or ".join(
    ["alma.dewey_decimal_class_number=340"]
    + [f"alma.dewey_decimal_class_number=34{d}*" for d in range(1, 10)]
    + ["alma.universal_decimal_class_number=34*"]
) + ")"


@dataclass(frozen=True)
class AlmaCatalogue:
    key: str
    base_url: str
    query: str                   # CQL without the year restriction
    permalink: str               # format string with {mms}
    catalogue_name: str
    license: str
    license_url: str | None


CATALOGUES: dict[str, AlmaCatalogue] = {
    "helveticat_law": AlmaCatalogue(
        key="helveticat_law",
        base_url="https://nb-helveticat.alma.exlibrisgroup.com/view/sru/41SNL_51_INST",
        query=LAW_CLASS_CQL,
        permalink="https://permalink.snl.ch/bib/sz{mms}",
        catalogue_name="Helveticat (Swiss National Library)",
        # NB open-data policy: Helveticat metadata may be used without
        # restriction; attribution recommended, not required.
        license="NB-open-data",
        license_url="https://www.nb.admin.ch/snl/en/home/information-professionals/mediation/opendata.html",
    ),
    "swisscovery_law": AlmaCatalogue(
        key="swisscovery_law",
        base_url="https://swisscovery.slsp.ch/view/sru/41SLSP_NETWORK",
        query=f"{LAW_CLASS_CQL} and alma.country_of_publication=sz",
        permalink="https://swisscovery.slsp.ch/discovery/fulldisplay?docid=alma{mms}&vid=41SLSP_NETWORK:VU1_UNION",
        catalogue_name="swisscovery (SLSP network catalogue)",
        # SLSP publishes no licence for its catalogue metadata (checked
        # 2026-12-02). Bibliographic facts only; recorded as such.
        license="catalogue-metadata-no-stated-licence",
        license_url=None,
    ),
}


# ── HTTP ────────────────────────────────────────────────────────────────

def _get(url: str, *, timeout: int = 120, retries: int = 3,
         backoff: tuple[int, ...] = (5, 20, 60)) -> bytes:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": "application/xml"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            if attempt + 1 < retries:
                time.sleep(backoff[min(attempt, len(backoff) - 1)])
    raise RuntimeError(f"SRU fetch failed after {retries} attempts: {url}: {last}")


def _sru_url(base: str, query: str, *, start: int = 1, maximum: int = 0) -> str:
    params = {
        "version": "1.2", "operation": "searchRetrieve",
        "recordSchema": "marcxml", "query": query,
        "startRecord": str(start), "maximumRecords": str(maximum),
    }
    return base + "?" + urllib.parse.urlencode(params)


def _parse_response(body: bytes) -> tuple[int, list[ET.Element]]:
    root = ET.fromstring(body)
    diag = root.find(f".//{{{DIAG_NS}}}message")
    n_el = root.find(f"{{{SRU_NS}}}numberOfRecords")
    if n_el is None:
        raise RuntimeError(f"SRU error: {diag.text if diag is not None else 'no numberOfRecords'}")
    records = root.findall(f".//{{{MARC_NS}}}record")
    return int(n_el.text or 0), records


def count(base: str, query: str, fetch=_get) -> int:
    n, _ = _parse_response(fetch(_sru_url(base, query)))
    return n


# ── slicing ─────────────────────────────────────────────────────────────

def year_query(query: str, lo: int, hi: int) -> str:
    if lo == hi:
        return f"{query} and alma.main_pub_date={lo}"
    return f"{query} and alma.main_pub_date>={lo} and alma.main_pub_date<={hi}"


def undated_query(query: str, hi: int) -> str:
    return f"{query} not (alma.main_pub_date>={YEAR_FLOOR} and alma.main_pub_date<={hi})"


def plan_slices(base: str, query: str, *, hi: int, fetch=_get,
                target: int | None = None,
                recent_from: int | None = None) -> list[dict]:
    """Year slices covering [YEAR_FLOOR, hi], each under `target` hits, plus
    the undated slice. Years from `recent_from` on form their own slice(s),
    so the weekly refresh of new publications re-walks only them. A single
    year over the cap is kept (and harvested to the cap) with `truncated`
    set — never silently."""
    target = target or SLICE_TARGET
    out: list[dict] = []

    def rec(lo: int, h: int) -> None:
        n = count(base, year_query(query, lo, h), fetch)
        if n == 0:
            return
        if n <= target or lo == h:
            out.append({"lo": lo, "hi": h, "expected": n,
                        "truncated": n > RESULT_CAP})
            return
        mid = (lo + h) // 2
        rec(lo, mid)
        rec(mid + 1, h)

    if recent_from is not None and YEAR_FLOOR < recent_from <= hi:
        rec(YEAR_FLOOR, recent_from - 1)
        rec(recent_from, hi)
    else:
        rec(YEAR_FLOOR, hi)
    out.sort(key=lambda s: s["lo"])
    n_undated = count(base, undated_query(query, hi), fetch)
    if n_undated:
        out.append({"lo": None, "hi": None, "expected": n_undated,
                    "truncated": n_undated > RESULT_CAP})
    return out


def slice_name(s: dict) -> str:
    return "undated" if s["lo"] is None else f"{s['lo']}-{s['hi']}"


# ── MARC → publication dict ─────────────────────────────────────────────

_LANG3 = {"ger": "de", "deu": "de", "fre": "fr", "fra": "fr", "ita": "it",
          "eng": "en", "roh": "rm", "lat": "la", "spa": "es"}
_ISBN_RE = re.compile(r"^[0-9Xx\-]{10,17}")
_YEAR_RE = re.compile(r"(\d{4})")


def _sub(df: ET.Element, code: str) -> list[str]:
    return [(s.text or "").strip() for s in df.findall(f"{{{MARC_NS}}}subfield")
            if s.get("code") == code and (s.text or "").strip()]


def _fields(rec: ET.Element, tag: str) -> list[ET.Element]:
    return [d for d in rec.findall(f"{{{MARC_NS}}}datafield") if d.get("tag") == tag]


def _control(rec: ET.Element, tag: str) -> str:
    for c in rec.findall(f"{{{MARC_NS}}}controlfield"):
        if c.get("tag") == tag:
            return c.text or ""
    return ""


def _clean(s: str) -> str:
    # MARC non-sorting markers: C1 controls (NB) or "<<…>>" (swisscovery)
    s = re.sub(r"[\u0098\u009c]|<<|>>", "", s)
    return re.sub(r"\s*[/:;,.=]\s*$", "", s).strip()


def normalize_isbn(raw: str) -> str | None:
    m = _ISBN_RE.match(raw.strip())
    if not m:
        return None
    digits = re.sub(r"[^0-9Xx]", "", m.group(0)).upper()
    if len(digits) == 10:
        core = "978" + digits[:9]
        check = (10 - sum((3 if i % 2 else 1) * int(c)
                          for i, c in enumerate(core)) % 10) % 10
        return core + str(check)
    return digits if len(digits) == 13 else None


def marc_to_dict(rec: ET.Element, cat: AlmaCatalogue) -> dict | None:
    mms = _control(rec, "001").strip()
    if not mms:
        return None
    leader = ""
    ld = rec.find(f"{{{MARC_NS}}}leader")
    if ld is not None and ld.text:
        leader = ld.text
    f008 = _control(rec, "008")

    t = _fields(rec, "245")
    if not t:
        return None
    title = _clean(" ".join(_sub(t[0], "a")))
    subtitle = _clean(" ".join(_sub(t[0], "b")))
    if not title:
        return None
    # volume number / name of a multi-volume work (245 $n, $p): without them
    # every volume of a commentary carries the same title
    part = ", ".join(_clean(x) for x in _sub(t[0], "n") + _sub(t[0], "p") if _clean(x))
    if part:
        title = f"{title}. {part}"
    full_title = f"{title} : {subtitle}" if subtitle else title

    # Persons and bodies responsible for the work — not the publisher or
    # distributor that some records add as a 710 ($4 pbl / isb / dst).
    authors = [_clean(a) for tag in ("100", "110", "111", "700", "710")
               for df in _fields(rec, tag)
               if not {"pbl", "isb", "dst"} & set(_sub(df, "4"))
               for a in _sub(df, "a")]
    authors = list(dict.fromkeys(a for a in authors if a))

    isbns = []
    for df in _fields(rec, "020"):
        for a in _sub(df, "a"):
            n = normalize_isbn(a)
            if n and n not in isbns:
                isbns.append(n)
    issn = next((a for df in _fields(rec, "022") for a in _sub(df, "a")), None)
    doi = None
    for df in _fields(rec, "024"):
        if any(v.lower() == "doi" for v in _sub(df, "2")):
            doi = next(iter(_sub(df, "a")), None)
            break

    publisher, place, date_raw = None, None, None
    for tag in ("264", "260"):
        for df in _fields(rec, tag):
            if tag == "264" and df.get("ind2") not in ("1", " ", None):
                continue
            publisher = publisher or next(iter(_sub(df, "b")), None)
            place = place or next(iter(_sub(df, "a")), None)
            date_raw = date_raw or next(iter(_sub(df, "c")), None)
    year = None
    if len(f008) >= 11 and f008[7:11].isdigit():
        year = int(f008[7:11])
    elif date_raw:
        m = _YEAR_RE.search(date_raw)
        year = int(m.group(1)) if m else None

    lang3 = f008[35:38] if len(f008) >= 38 else ""
    language = _LANG3.get(lang3, lang3[:2] if lang3.strip() else None)

    ddc = [a for df in _fields(rec, "082") for a in _sub(df, "a")]
    udc = [a for df in _fields(rec, "080") for a in _sub(df, "a")]
    subjects = []
    for tag in ("650", "651", "600", "610", "689"):
        for df in _fields(rec, tag):
            subjects.extend(_sub(df, "a"))
    subjects = list(dict.fromkeys(_clean(s) for s in subjects if s))
    series = [_clean(a) for tag in ("490", "830") for df in _fields(rec, tag)
              for a in _sub(df, "a")]
    abstract = next((a for df in _fields(rec, "520") for a in _sub(df, "a")), None)
    extent = next((a for df in _fields(rec, "300") for a in _sub(df, "a")), None)

    # 856 links: only links the catalogue marks as the resource itself
    # (ind2 0/1) count as an online copy; a cover image or a table of
    # contents (ind2 2, or $3 naming it) does not.
    online = []
    for df in _fields(rec, "856"):
        note = " ".join(_sub(df, "3") + _sub(df, "z")).lower()
        if df.get("ind2") not in ("0", "1"):
            continue
        if any(w in note for w in ("inhaltsverzeichnis", "table of contents",
                                    "cover", "umschlag", "klappentext",
                                    "rezension", "review")):
            continue
        online.extend(u for u in _sub(df, "u") if u.startswith("http"))

    bib_level = leader[7] if len(leader) > 7 else ""
    rec_type = leader[6] if len(leader) > 6 else ""
    if bib_level == "s":
        pub_type = "serial"
    elif bib_level in ("a", "b"):
        pub_type = "article"
    elif _fields(rec, "502"):                      # dissertation note
        pub_type = "dissertation"
    else:
        pub_type = "book"

    return {
        "source": cat.key,
        "source_record_id": f"{cat.key}:{mms}",
        "pub_type": pub_type,
        "title": full_title,
        "authors": authors,
        "abstract": abstract,
        "publisher": publisher,
        "place": place,
        "publication_date": date_raw or (str(year) if year else None),
        "year": year,
        "doi": doi,
        "isbn": isbns[0] if isbns else None,
        "isbns": isbns,
        "issn": issn,
        "url": cat.permalink.format(mms=mms),
        "online_urls": online,
        "language": language,
        "license": cat.license,
        "license_url": cat.license_url,
        "access": "oa_link" if online else "catalogue_only",
        "catalogue": cat.catalogue_name,
        "subjects": subjects,
        "classification_ddc": ddc,
        "classification_udc": udc,
        "series": series,
        "extent": extent,
        "marc_record_type": rec_type,
        "marc_bib_level": bib_level,
        "sources_raw": series[:1],
    }


# ── harvest ─────────────────────────────────────────────────────────────

def _state_path(out_dir: Path, key: str) -> Path:
    return out_dir / SLICE_DIRNAME / key / "_state.json"


def _load_state(out_dir: Path, key: str) -> dict:
    p = _state_path(out_dir, key)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _save_state(out_dir: Path, key: str, st: dict) -> None:
    p = _state_path(out_dir, key)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    os.replace(tmp, p)


PAGE_RETRY_BACKOFF_S = (10, 60, 180)


def _page(fetch, url: str,
          backoff: tuple[int, ...] = PAGE_RETRY_BACKOFF_S) -> tuple[int, list[ET.Element]]:
    """One SRU page, retried on Alma's diagnostic "Catalog search has
    encountered an error" (seen on 2026-12-02)."""
    for wait in tuple(backoff) + (None,):
        try:
            return _parse_response(fetch(url))
        except (RuntimeError, ET.ParseError) as e:
            if wait is None:
                raise RuntimeError(f"SRU page failed after retries: {e}") from e
            log.warning("SRU page error (%s); retrying in %d s", e, wait)
            time.sleep(wait)
    raise AssertionError("unreachable")


def harvest_slice(cat: AlmaCatalogue, s: dict, *, hi_year: int, out_file: Path,
                  rate_limit: float, fetch=_get,
                  deadline: float | None = None) -> int:
    """Walk one slice to `out_file` (atomic). Returns records written.
    Raises TimeoutError at the deadline without touching `out_file`."""
    q = (undated_query(cat.query, hi_year) if s["lo"] is None
         else year_query(cat.query, s["lo"], s["hi"]))
    tmp = out_file.with_name(out_file.name + ".tmp")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    try:
        n = _walk_slice(cat, q, tmp, seen, rate_limit=rate_limit, fetch=fetch,
                        deadline=deadline, name=slice_name(s))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    expected = s.get("expected") or 0
    if expected and n < min(expected, RESULT_CAP) * 0.9:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{cat.key} slice {slice_name(s)}: {n} records, "
                           f"catalogue announced {expected}")
    os.replace(tmp, out_file)
    return n


def _narrow(fetch, cat: AlmaCatalogue, q: str, start: int,
            name: str) -> tuple[int, list[ET.Element]]:
    """A page that keeps failing holds a record Alma cannot serve (2026-12-02:
    Helveticat 2020-2027, records 2301-2350, failed on every attempt while
    every other page answered). Re-read the page in tens, then ones, and skip
    only the record(s) that still fail."""
    total, out = 0, []
    for sub in range(start, start + PAGE_SIZE, 10):
        try:
            t, recs = _page(fetch, _sru_url(cat.base_url, q, start=sub, maximum=10),
                            backoff=(5,))
            total, out = max(total, t), out + recs
            continue
        except RuntimeError:
            pass
        for one in range(sub, sub + 10):
            try:
                t, recs = _page(fetch, _sru_url(cat.base_url, q, start=one, maximum=1),
                                backoff=(5,))
                total, out = max(total, t), out + recs
            except RuntimeError:
                log.error("%s slice %s: record #%d cannot be retrieved from the "
                          "catalogue — skipped", cat.key, name, one)
    return total, out


def _walk_slice(cat: AlmaCatalogue, q: str, tmp: Path, seen: set[str], *,
                rate_limit: float, fetch, deadline: float | None, name: str) -> int:
    n = 0
    start = 1
    with tmp.open("w", encoding="utf-8") as fh:
        while True:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError(name)
            try:
                total, recs = _page(fetch, _sru_url(
                    cat.base_url, q, start=start, maximum=PAGE_SIZE))
            except RuntimeError:
                total, recs = _narrow(fetch, cat, q, start, name)
            for r in recs:
                d = marc_to_dict(r, cat)
                if d is None or d["source_record_id"] in seen:
                    continue
                seen.add(d["source_record_id"])
                fh.write(json.dumps(d, ensure_ascii=False) + "\n")
                n += 1
            start += PAGE_SIZE
            if not recs or start > min(total, RESULT_CAP):
                break
            time.sleep(rate_limit)
    return n


def assemble(out_dir: Path, key: str, slices: list[dict]) -> int:
    """Write <key>.jsonl from the slice files (atomic). Records appearing in
    two slices (a re-dated record) are kept once.

    Slice files left from an earlier plan (the plan is redrawn each January,
    so the year ranges move) still fill in records until every slice of the
    current plan has been walked; then they are deleted."""
    from ._atomic import atomic_jsonl
    sdir = out_dir / SLICE_DIRNAME / key
    current = [sdir / f"{slice_name(s)}.jsonl" for s in slices]
    stale = sorted(set(sdir.glob("*.jsonl")) - set(current)) if sdir.exists() else []
    seen: set[str] = set()
    n = 0
    with atomic_jsonl(out_dir / f"{key}.jsonl") as fh:
        for p in current + stale:
            if not p.exists():
                continue
            with p.open(encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    rid = json.loads(line)["source_record_id"]
                    if rid in seen:
                        continue
                    seen.add(rid)
                    fh.write(line if line.endswith("\n") else line + "\n")
                    n += 1
    if stale and all(p.exists() for p in current):
        for p in stale:
            p.unlink()
    return n


def harvest(key: str = "helveticat_law", *, output_dir: Path = DEFAULT_OUT,
            budget_seconds: float | None = None, rate_limit: float = 1.0,
            max_records: int | None = None, now: datetime | None = None,
            fetch=_get) -> dict:
    """Refresh what is due within the budget, then assemble the shard."""
    cat = CATALOGUES[key]
    now = now or datetime.now(timezone.utc)
    started = time.monotonic()
    if budget_seconds is None:
        env = os.environ.get("OCL_SCHOLARSHIP_CHILD_DEADLINE")
        budget_seconds = (float(env) - time.time()) if env else None
    deadline = started + budget_seconds if budget_seconds else None
    hi_year = now.year + 1
    st = _load_state(output_dir, key)

    if not st.get("slices") or st.get("plan_year") != now.year:
        st["slices"] = plan_slices(cat.base_url, cat.query, hi=hi_year,
                                   fetch=fetch, recent_from=now.year - 1)
        st["plan_year"] = now.year
        st["planned_at"] = now.isoformat()
    slices = st["slices"]
    done: dict = st.setdefault("done", {})
    sdir = output_dir / SLICE_DIRNAME / key

    def due(s: dict) -> tuple[int, str]:
        name = slice_name(s)
        last = done.get(name)
        if not last or not (sdir / f"{name}.jsonl").exists():
            return (0, "")
        age = (now - datetime.fromisoformat(last)).days
        if s["lo"] is not None and s["lo"] >= now.year - 1:
            return (1, last) if age >= RECENT_EVERY_DAYS else (9, last)
        return (2, last) if age >= FULL_EVERY_DAYS else (9, last)

    queue = sorted((s for s in slices if due(s)[0] < 9), key=due)
    walked, written, timed_out = 0, 0, False
    for s in queue:
        if max_records is not None and written >= max_records:
            break
        try:
            n = harvest_slice(cat, s, hi_year=hi_year,
                              out_file=sdir / f"{slice_name(s)}.jsonl",
                              rate_limit=rate_limit, fetch=fetch,
                              deadline=deadline)
        except TimeoutError:
            timed_out = True
            break
        except RuntimeError as e:
            log.error("%s", e)
            continue
        done[slice_name(s)] = now.isoformat()
        walked += 1
        written += n
        _save_state(output_dir, key, st)
        log.info("%s slice %s: %d records", key, slice_name(s), n)
    _save_state(output_dir, key, st)
    total = assemble(output_dir, key, slices)
    missing = [slice_name(s) for s in slices
               if not (sdir / f"{slice_name(s)}.jsonl").exists()]
    summary = {
        "source": key, "slices": len(slices), "slices_walked": walked,
        "slices_missing": missing, "records_walked": written,
        "shard_records": total, "pending": bool(timed_out or missing),
        "truncated_slices": [slice_name(s) for s in slices if s.get("truncated")],
        "elapsed_seconds": round(time.monotonic() - started, 1),
    }
    log.info("Done %s: %s", key, summary)
    return summary


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--source", choices=sorted(CATALOGUES), required=True)
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    p.add_argument("--budget-seconds", type=float, default=None)
    p.add_argument("--rate-limit", type=float, default=1.0)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    print(json.dumps(harvest(args.source, output_dir=args.output_dir,
                             budget_seconds=args.budget_seconds,
                             rate_limit=args.rate_limit), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
