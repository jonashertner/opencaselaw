#!/usr/bin/env python3
"""WS2 census: federal statute history and the Amtliche Sammlung (AS).

Read-only. Asks the Fedlex SPARQL endpoint and, when given, inventories the
Federal Archives' open-data AS/BS dump (opendata.swiss dataset
"official-compilation-of-federal-legislation-bs-as-1947-2018", Akoma Ntoso
2.0 XML produced from the scans). Writes one JSON document.

What it counts:

* AS publications on Fedlex: ``jolux:Act`` works of resource family ``oc``,
  per year segment of the ELI (``eli/oc/<year>/...``). Segments 1-63 are
  volumes of the AS Neue Folge (1875-1947), I-XI the first series
  (1848-1874); Fedlex holds those as metadata only.
* Which of those publications carry a file, per format (any language).
* ConsolidationAbstract works (SR acts, in force and repealed), their dated
  consolidations, and the file formats of each consolidation's German
  expression, per year of ``dateApplicability``.
* The big four (ZGB 210, OR 220, SchKG 281.1, StGB 311.0): editions,
  earliest and latest edition date, first edition with XML.
* The BAR dump: files per series / language / year, and how many German AS
  files (year + first page) match a Fedlex AS expression (memorialYear +
  memorialPage), which is where the citation string comes from.

Fedlex quirks honoured (memory: fedlex-work-identity-trap): the SR lookup
UNIONs historicalLegalId and the taxonomy notation with str(); DISTINCT
everywhere; repealed = passed dateNoLongerInForce or inForceStatus /3.

Usage:
    python scripts/ws2_fedlex_census.py --out docs/claude/bgex-parity-2026-12/ws2_census.json \
        [--bar-dir <extracted BAR dump>]
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests

SPARQL_ENDPOINT = "https://fedlex.data.admin.ch/sparqlendpoint"
UA = "OpenCaseLaw/1.0 (WS2 census; +https://opencaselaw.ch)"
JOLUX = "http://data.legilux.public.lu/resource/ontology/jolux#"
OC_FAMILY = "https://fedlex.data.admin.ch/vocabulary/resource-family/oc"
DEU = "http://publications.europa.eu/resource/authority/language/DEU"
BIG_FOUR = {"210": "ZGB", "220": "OR", "281.1": "SchKG", "311.0": "StGB"}

_session = requests.Session()
_session.headers["User-Agent"] = UA


def sparql(query: str, timeout: int = 600) -> list[dict]:
    """POST a SELECT, return rows as {var: value}. Retries twice."""
    for attempt in range(3):
        try:
            resp = _session.post(
                SPARQL_ENDPOINT, data={"query": query},
                headers={"Accept": "application/sparql-results+json"}, timeout=timeout)
            resp.raise_for_status()
            return [{k: v["value"] for k, v in b.items()}
                    for b in resp.json()["results"]["bindings"]]
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    return []


def _tail(uri: str | None) -> str:
    return (uri or "none").rstrip("/").rsplit("/", 1)[-1]


def oc_segment_era(segment: str) -> str:
    """Era of an ``eli/oc/<segment>/`` work. Pure.

    Four digits: a calendar year (1948 on). 1-3 digits: an AS Neue Folge
    volume (1875-1947). Roman: the first series (1848-1874).
    """
    if re.fullmatch(r"\d{4}", segment):
        return "year"
    if re.fullmatch(r"\d{1,3}", segment):
        return "nf_volume"
    if re.fullmatch(r"[IVXLC]+", segment):
        return "first_series"
    return "other"


# ── Fedlex: AS ──────────────────────────────────────────────────────────

def census_as() -> dict:
    rows = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT ?y (COUNT(DISTINCT ?w) AS ?n) WHERE {{
      ?w jolux:legalResourceFamilyType <{OC_FAMILY}> .
      ?w a jolux:Act .
      BIND(STRBEFORE(STRAFTER(STR(?w), "/eli/oc/"), "/") AS ?y)
    }} GROUP BY ?y""")
    per_segment = {r["y"]: int(r["n"]) for r in rows}
    fmt_rows = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT ?y ?fmt (COUNT(DISTINCT ?w) AS ?n) WHERE {{
      ?w jolux:legalResourceFamilyType <{OC_FAMILY}> .
      ?w a jolux:Act .
      ?w jolux:isRealizedBy ?e . ?e jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?fmt .
      BIND(STRBEFORE(STRAFTER(STR(?w), "/eli/oc/"), "/") AS ?y)
    }} GROUP BY ?y ?fmt""")
    formats: dict[str, dict[str, int]] = collections.defaultdict(dict)
    for r in fmt_rows:
        formats[r["y"]][_tail(r["fmt"])] = int(r["n"])
    any_file = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT ?y (COUNT(DISTINCT ?w) AS ?n) WHERE {{
      ?w jolux:legalResourceFamilyType <{OC_FAMILY}> .
      ?w a jolux:Act .
      FILTER EXISTS {{ ?w jolux:isRealizedBy ?e . ?e jolux:isEmbodiedBy ?m . }}
      BIND(STRBEFORE(STRAFTER(STR(?w), "/eli/oc/"), "/") AS ?y)
    }} GROUP BY ?y""")
    with_file = {r["y"]: int(r["n"]) for r in any_file}
    by_era = collections.Counter()
    for seg, n in per_segment.items():
        by_era[oc_segment_era(seg)] += n
    years = {s: {"acts": n, "with_file": with_file.get(s, 0), "formats": formats.get(s, {})}
             for s, n in sorted(per_segment.items()) if oc_segment_era(s) == "year"}
    return {
        "acts_by_era": dict(by_era),
        "acts_1948_on": sum(v["acts"] for v in years.values()),
        "acts_with_file_1948_on": sum(v["with_file"] for v in years.values()),
        "per_year": years,
        "pre_1948_segments": {s: n for s, n in sorted(per_segment.items())
                              if oc_segment_era(s) != "year"},
    }


def fedlex_as_page_index() -> dict[tuple[int, int], str]:
    """(year, first page) -> citation string of every German AS expression,
    taken from dct:identifier (else historicalLegalId). Fetched per decade."""
    out: dict[tuple[int, int], str] = {}
    for decade in range(1940, 2030, 10):
        rows = sparql(f"""
        PREFIX jolux: <{JOLUX}>
        PREFIX dct: <http://purl.org/dc/terms/>
        SELECT DISTINCT ?y ?p ?id ?hid WHERE {{
          ?w jolux:legalResourceFamilyType <{OC_FAMILY}> .
          ?w jolux:isRealizedBy ?e .
          ?e jolux:language <{DEU}> .
          ?e jolux:memorialYear ?y . ?e jolux:memorialPage ?p .
          FILTER(xsd:integer(?y) >= {decade} && xsd:integer(?y) < {decade + 10})
          OPTIONAL {{ ?e dct:identifier ?id }}
          OPTIONAL {{ ?e jolux:historicalLegalId ?hid }}
        }}""")
        for r in rows:
            try:
                key = (int(r["y"]), int(r["p"]))
            except (KeyError, ValueError):
                continue
            cite = r.get("id") or r.get("hid")
            if cite:
                out.setdefault(key, cite)
    return out


# ── Fedlex: consolidations ──────────────────────────────────────────────

def _is_repealed(row: dict, today: str) -> bool:
    nlif = (row.get("nlif") or "")[:10]
    if nlif and nlif <= today:
        return True
    return (row.get("status") or "").rstrip("/").endswith("/3")


def census_consolidations(today: str) -> dict:
    works = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT DISTINCT ?w ?status ?nlif WHERE {{
      ?w a jolux:ConsolidationAbstract .
      OPTIONAL {{ ?w jolux:inForceStatus ?status }}
      OPTIONAL {{ ?w jolux:dateNoLongerInForce ?nlif }}
    }}""")
    by_work: dict[str, bool] = {}
    for r in works:
        by_work[r["w"]] = by_work.get(r["w"], False) or _is_repealed(r, today)
    srs = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
    SELECT (COUNT(DISTINCT ?sr) AS ?n) WHERE {{
      ?w a jolux:ConsolidationAbstract .
      {{ ?w jolux:historicalLegalId ?sr }} UNION
      {{ ?w jolux:classifiedByTaxonomyEntry ?t . ?t skos:notation ?n0 . BIND(str(?n0) AS ?sr) }}
    }}""")
    cons = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT ?y ?fmt (COUNT(DISTINCT ?c) AS ?n) WHERE {{
      ?w a jolux:ConsolidationAbstract .
      ?c jolux:isMemberOf ?w . ?c jolux:dateApplicability ?d .
      OPTIONAL {{ ?c jolux:isRealizedBy ?e . ?e jolux:language <{DEU}> .
                 ?e jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?fmt . }}
      BIND(SUBSTR(STR(?d), 1, 4) AS ?y)
    }} GROUP BY ?y ?fmt""")
    per_year: dict[str, dict[str, int]] = collections.defaultdict(dict)
    for r in cons:
        per_year[r["y"]][_tail(r.get("fmt"))] = int(r["n"])
    totals = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT (COUNT(DISTINCT ?c) AS ?all) WHERE {{
      ?w a jolux:ConsolidationAbstract .
      ?c jolux:isMemberOf ?w . ?c jolux:dateApplicability ?d .
    }}""")
    fmt_totals = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    SELECT ?fmt (COUNT(DISTINCT ?c) AS ?n) WHERE {{
      ?w a jolux:ConsolidationAbstract .
      ?c jolux:isMemberOf ?w . ?c jolux:dateApplicability ?d .
      ?c jolux:isRealizedBy ?e . ?e jolux:language <{DEU}> .
      ?e jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?fmt .
    }} GROUP BY ?fmt""")
    return {
        "works": len(by_work),
        "works_repealed": sum(1 for v in by_work.values() if v),
        "works_not_repealed": sum(1 for v in by_work.values() if not v),
        "sr_numbers": int(srs[0]["n"]) if srs else None,
        "consolidations": int(totals[0]["all"]) if totals else None,
        "consolidations_by_de_format": {_tail(r["fmt"]): int(r["n"]) for r in fmt_totals},
        "per_year_de_format": dict(sorted(per_year.items())),
        "note": ("per_year_de_format counts a consolidation once per German format it has; "
                 "'none' = a dated consolidation with no German file at all"),
    }


def census_big_four() -> dict:
    values = " ".join(f'"{sr}"' for sr in BIG_FOUR)
    rows = sparql(f"""
    PREFIX jolux: <{JOLUX}>
    PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
    SELECT DISTINCT ?sr ?w ?d ?fmt WHERE {{
      VALUES ?sr {{ {values} }}
      {{ ?w jolux:historicalLegalId ?sr }} UNION
      {{ ?w jolux:classifiedByTaxonomyEntry ?t . ?t skos:notation ?n . FILTER(str(?n) = ?sr) }}
      ?w a jolux:ConsolidationAbstract .
      ?c jolux:isMemberOf ?w . ?c jolux:dateApplicability ?d .
      OPTIONAL {{ ?c jolux:isRealizedBy ?e . ?e jolux:language <{DEU}> .
                 ?e jolux:isEmbodiedBy ?m . ?m jolux:userFormat ?fmt }}
    }}""")
    acc: dict[str, dict[str, set]] = collections.defaultdict(lambda: collections.defaultdict(set))
    works: dict[str, set] = collections.defaultdict(set)
    for r in rows:
        acc[r["sr"]][r["d"][:10]].add(_tail(r.get("fmt")))
        works[r["sr"]].add(r["w"])
    out = {}
    for sr, by_date in acc.items():
        dates = sorted(by_date)
        with_text = [d for d in dates if by_date[d] - {"none"}]
        with_xml = [d for d in dates if "xml" in by_date[d]]
        out[BIG_FOUR[sr]] = {
            "sr": sr, "works": sorted(works[sr]),
            "editions": len(dates), "editions_with_file": len(with_text),
            "editions_with_xml": len(with_xml),
            "earliest_edition_date": dates[0], "latest_edition_date": dates[-1],
            "earliest_with_file": with_text[0] if with_text else None,
            "earliest_with_xml": with_xml[0] if with_xml else None,
        }
    return out


# ── BAR open-data dump ──────────────────────────────────────────────────

AKN2 = "{http://www.akomantoso.org/2.0}"
CH = "{http://www.admin.ch/ch/akn20}"
_BAR_FILE_RE = re.compile(r"^(?P<src>AS|RO|RU|BS|RS|CS)_(?P<a>\d+)_(?P<b>\d+)_(?P<c>\d+)\.xml$")
_LANG_OF = {"AS": "de", "BS": "de", "RO": "fr", "RS": "fr", "RU": "it", "CS": "it"}


def bar_first_page(path: Path) -> int | None:
    """actFirstPageNumber of a BAR AKN file, read from the head only."""
    try:
        for _, elem in ET.iterparse(path, events=("end",)):
            if elem.tag == CH + "actFirstPageNumber":
                return int(elem.get("value"))
            if elem.tag == AKN2 + "meta":
                return None
    except (ET.ParseError, ValueError):
        return None
    return None


def census_bar(bar_dir: Path, fedlex_pages: dict[tuple[int, int], str] | None) -> dict:
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    join = collections.Counter()
    join_by_decade: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    unparsable = 0
    for path in sorted(bar_dir.rglob("*.xml")):
        m = _BAR_FILE_RE.match(path.name)
        if not m:
            unparsable += 1
            continue
        src = m.group("src")
        series = "BS" if src in ("BS", "RS", "CS") else "AS"
        lang = _LANG_OF[src]
        key = m.group("a")  # year (AS) or 1947 (BS)
        counts[f"{series}_{lang}"][key] += 1
        if fedlex_pages is not None and src == "AS":
            year = int(key)
            page = bar_first_page(path)
            dec = f"{year // 10 * 10}s"
            if page is None:
                join["no_first_page"] += 1
                join_by_decade[dec]["no_first_page"] += 1
            elif (year, page) in fedlex_pages:
                join["matched"] += 1
                join_by_decade[dec]["matched"] += 1
            else:
                join["unmatched"] += 1
                join_by_decade[dec]["unmatched"] += 1
    out = {
        "files": {k: {"total": sum(c.values()), "per_key": dict(sorted(c.items()))}
                  for k, c in sorted(counts.items())},
        "unrecognised_xml_names": unparsable,
    }
    if fedlex_pages is not None:
        out["de_as_join_to_fedlex"] = {
            "rule": "BAR file year + actFirstPageNumber == Fedlex DE memorialYear + memorialPage",
            "fedlex_de_expressions_indexed": len(fedlex_pages),
            **dict(join),
            "by_decade": {k: dict(v) for k, v in sorted(join_by_decade.items())},
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--bar-dir", type=Path, default=None,
                    help="extracted BAR open-data dump (AS/BS AKN XML)")
    args = ap.parse_args()
    today = datetime.now(timezone.utc).date().isoformat()
    result: dict = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "sparql_endpoint": SPARQL_ENDPOINT}
    print("AS ...", file=sys.stderr)
    result["fedlex_as"] = census_as()
    print("consolidations ...", file=sys.stderr)
    result["fedlex_consolidations"] = census_consolidations(today)
    print("big four ...", file=sys.stderr)
    result["big_four"] = census_big_four()
    if args.bar_dir:
        print("BAR dump ...", file=sys.stderr)
        pages = fedlex_as_page_index()
        result["bar_open_data"] = census_bar(args.bar_dir, pages)
        result["bar_open_data"]["source"] = (
            "https://opendata.swiss/de/dataset/official-compilation-of-federal-legislation-bs-as-1947-2018")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(args.out.suffix + ".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(args.out)
    print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
