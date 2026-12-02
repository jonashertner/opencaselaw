#!/usr/bin/env python3
"""Parliamentary materials: entries by type and date floor, like-for-like
with BGEx's MatEx (bgex.ch/info/quellen, 2 Dec 2026: "Bundesblatt,
Amtliches Bulletin, Bundesarchiv, Curia Vista, Vernehmlassungen —
221'431 Einträge; Botschaften ab 1850, Debatten ab 1891, Vernehmlassungen
ab 1995").

MatEx publishes one number and no breakdown, so every line names its unit
and three totals are reported:

* ``like_for_like``: Bundesblatt once per work (Fedlex ELI, all languages
  together; ``--bbl-distinct-works``), Vernehmlassungen per procedure,
  Curia Vista Geschäfte per Geschäft, debates per Geschäft per council per
  sitting in both eras (the Bundesarchiv's own text unit; for Curia Vista
  the agenda item x Geschäft pairs), the Bundesarchiv's Protokolle and
  Übersicht per document.
* ``strictest``: the same, but Curia Vista debates per agenda item.
* ``documents``: every Bundesblatt language version and every consultation
  document.

Never counted as entries: speeches (transcript blocks), Vorstoss texts and
Federal Council answers (features of a Geschäft), covers, title pages,
contents and speakers' lists, units the archive dates on or after Curia
Vista's first sitting, and anything not loaded with full text.

    python scripts/ws1_parliament_counts.py \\
        --curia-vista output/curia_vista/curia_vista.db \\
        --ab-index output/ab_historical \\
        --stats docs/stats.json \\
        --out docs/claude/bgex-parity-2026-12/ws1_counts.json
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from search_stack.ab_historical import CURIA_VISTA_START, read_index  # noqa: E402

MATEX = {"entries": 221431, "as_of": "2026-12-02", "source": "https://bgex.ch/info/quellen",
         "scope": "Bundesblatt, Amtliches Bulletin, Bundesarchiv, Curia Vista, Vernehmlassungen",
         "floors": {"botschaften": 1850, "debates": 1891, "vernehmlassungen": 1995}}

# Front and back matter of a Bulletin volume, by listed title (the portal
# lists titles in the session's UI language) and by text category.
FRONT_TITLES = {
    "umschlag", "titelblatt", "inhalt", "inhaltsverzeichnis", "rednerliste",
    "couverture", "frontispice", "index", "liste des orateurs", "table des matières",
    "copertina", "frontespizio", "indice", "elenco degli oratori",
}
FRONT_CATEGORIES = {
    "inhaltsverzeichnisse/rednerlisten", "jahresinhaltsverzeichnisse/jahresrednerlisten",
    "sachregister", "index/liste des orateurs", "index annuel/liste annuelle des orateurs",
    "index des thèmes",
}


def is_front(row: dict) -> bool:
    t = (row.get("title") or "").strip().rstrip(".").lower()
    c = (row.get("category") or "").strip().lower().replace("-", "")
    return t in FRONT_TITLES or c in FRONT_CATEGORIES or c.startswith("inhaltsverzeichnis") \
        or c.startswith("jahresinhalt") or c.startswith("index")


_COUNCIL_LIST = {"NR": "N", "SR": "S", "VB": "V", "BV": "V"}


def curia_vista_first_pages(db: Path) -> dict:
    """First printed page Curia Vista holds per council in its first year
    (1999): a 1999 Bundesarchiv unit starting on or after it is the same
    debate (the portal lists N/S units after 1976 without a date)."""
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        return {c: p for c, p in conn.execute(
            "SELECT d.council, MIN(p.page_start) FROM passages p JOIN debates d USING (debate_id) "
            "WHERE d.ab_year = 1999 AND p.page_certain = 1 GROUP BY d.council")}
    finally:
        conn.close()


def is_overlap(row: dict, first_pages: dict) -> bool:
    if (row.get("q_from") or "") >= CURIA_VISTA_START:
        return True
    year = row.get("year") or row.get("listed_year")
    if year != 1999:
        return False
    c = _COUNCIL_LIST.get(row.get("council") or "")
    first = first_pages.get(c)
    return bool(first and row.get("page_from") and row["page_from"] >= first)


def ab_index_counts(root: Path, first_pages: dict | None = None) -> dict:
    by_decade: collections.Counter = collections.Counter()
    by_council: collections.Counter = collections.Counter()
    by_category: collections.Counter = collections.Counter()
    years = set()
    front = overlap = undated = 0
    total = 0
    seen = set()
    for r in read_index(root):
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        if is_front(r):
            front += 1
            continue
        if is_overlap(r, first_pages or {}):
            overlap += 1
            continue
        y = r.get("year") or r.get("listed_year")
        if not y:
            undated += 1
        total += 1
        years.add(y)
        by_decade[f"{(y // 10) * 10}s" if y else "unknown"] += 1
        by_council[r.get("council") or "unknown"] += 1
        by_category[r.get("category") or "unknown"] += 1
    return {
        "unit": "text unit (one Geschäft in one council at one sitting), front matter excluded",
        "entries": total, "first_year": min((y for y in years if y), default=None),
        "last_year": max((y for y in years if y), default=None),
        "years_listed": len({y for y in years if y}),
        "front_matter_excluded": front,
        "overlap_with_curia_vista_excluded": overlap,
        "by_decade": dict(sorted(by_decade.items())),
        "by_council": dict(by_council.most_common()),
        "by_category": dict(by_category.most_common()),
    }


def _one(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


def curia_vista_counts(db: Path) -> dict:
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        geschaefte_by_type = dict(conn.execute(
            "SELECT COALESCE(type_name_de, 'unbekannt'), COUNT(*) FROM business_details "
            "GROUP BY 1 ORDER BY 2 DESC").fetchall())
        texts = dict(conn.execute(
            "SELECT kind, COUNT(DISTINCT business_number) FROM business_texts GROUP BY 1").fetchall())
        out = {
            "geschaefte": {
                "unit": "Geschäft (Curia Vista Business, all types)",
                "entries": _one(conn, "SELECT COUNT(*) FROM business_details"),
                "first_submission": _one(conn, "SELECT MIN(submission_date) FROM businesses"),
                "by_type": geschaefte_by_type,
                "with_texts_not_counted_separately": {
                    "submitted_text": texts.get("submitted_text", 0),
                    "reason": texts.get("reason", 0),
                    "federal_council_response": texts.get("federal_council_response", 0),
                    "federal_council_proposal": texts.get("federal_council_proposal", 0),
                },
            },
            "debates_curia_vista": {
                "unit": "agenda item per sitting with transcript (Curia Vista Subject)",
                "entries": _one(conn, "SELECT COUNT(DISTINCT subject_id) FROM debates "
                                      "WHERE meeting_id IS NOT NULL"),
                "geschaeft_item_pairs": _one(conn, "SELECT COUNT(*) FROM (SELECT DISTINCT d.subject_id, "
                                                   "sb.short_number FROM debates d JOIN subject_businesses "
                                                   "sb ON sb.subject_id = d.subject_id)"),
                "speeches_not_counted": _one(conn, "SELECT COUNT(*) FROM debates"),
                "first_date": _one(conn, "SELECT MIN(date) FROM debates"),
                "last_date": _one(conn, "SELECT MAX(date) FROM debates"),
            },
        }
        try:
            ab_only = "series IN ('sten', 'amtl')"
            hist = conn.execute(
                "SELECT COUNT(*), MIN(date), MAX(date), SUM(n_pages), SUM(n_pages_certain) "
                f"FROM hist_units WHERE front_matter = 0 AND after_curia_vista = 0 AND {ab_only}").fetchone()
            by_council = dict(conn.execute(
                "SELECT COALESCE(council, '?'), COUNT(*) FROM hist_units "
                f"WHERE front_matter = 0 AND after_curia_vista = 0 AND {ab_only} GROUP BY 1").fetchall())
            by_decade = dict(conn.execute(
                "SELECT (year / 10) * 10 || 's', COUNT(*) FROM hist_units "
                f"WHERE front_matter = 0 AND after_curia_vista = 0 AND {ab_only} "
                "GROUP BY 1 ORDER BY 1").fetchall())
            by_series = dict(conn.execute(
                "SELECT series, COUNT(*) FROM hist_units WHERE front_matter = 0 "
                f"AND after_curia_vista = 0 AND {ab_only} GROUP BY 1").fetchall())
            out["debates_bar_scans_loaded"] = {
                "unit": "text unit (one Geschäft in one council at one sitting) with full text "
                        "in curia_vista.db, front matter excluded",
                "entries": hist[0] or 0, "first_date": hist[1], "last_date": hist[2],
                "by_council": by_council, "by_decade": by_decade, "by_series": by_series,
                "pages": hist[3] or 0, "pages_with_certain_printed_page": hist[4] or 0,
                "pages_tesseract": _one(conn, "SELECT COUNT(*) FROM hist_pages p JOIN hist_units u "
                                              f"USING (unit_id) WHERE p.ocr_source = 'tesseract' AND u.{ab_only}"),
            }
            other = {r[0]: {"entries": r[1], "first_date": r[2], "last_date": r[3], "pages": r[4]}
                     for r in conn.execute(
                         "SELECT series, COUNT(*), MIN(date), MAX(date), SUM(n_pages) FROM hist_units "
                         "WHERE front_matter = 0 AND series NOT IN ('sten', 'amtl') GROUP BY 1")}
            if other:
                out["bundesarchiv_other_series_loaded"] = {
                    "unit": "Protokolle der Bundesversammlung: one sitting; Übersicht der "
                            "Verhandlungen: one session volume; Repertorium: one volume "
                            "(title pages and contents excluded)",
                    "entries": sum(v["entries"] for v in other.values()), "by_series": other}
        except sqlite3.OperationalError:
            pass
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        out["snapshot"] = meta.get("snapshot")
        out["downloaded"] = meta.get("downloaded")
        return out
    finally:
        conn.close()


def stats_counts(stats_path: Path, bbl_distinct_works: int | None = None) -> dict:
    s = json.loads(stats_path.read_text())["interesting_stats"]
    m, c = s["materialien_coverage"], s["consultation_coverage"]
    return {
        "bundesblatt": {
            "unit": "Bundesblatt document (Botschaft, Bericht, Erlassentwurf, …)",
            "entries_conservative": bbl_distinct_works or m["by_language"]["de"],
            "conservative_rule": ("distinct works (Fedlex ELI) over all languages"
                                  if bbl_distinct_works else "German versions only"),
            "entries_documents": m["total_documents"],
            "by_language": m["by_language"], "by_doc_type": m["by_doc_type"],
            "first_year": m["year_range"]["from"],
            "source": f"{stats_path.name} interesting_stats.materialien_coverage",
        },
        "vernehmlassungen": {
            "unit": "procedure (conservative) / document",
            "entries_conservative": c["procedures"], "entries_documents": c["documents"],
            "first_year": c["year_range"]["from"], "counted_at": c.get("counted_at"),
            "source": f"{stats_path.name} interesting_stats.consultation_coverage",
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--curia-vista", type=Path, required=True)
    ap.add_argument("--ab-index", type=Path, required=True, help="ab_historical root (index/*.jsonl)")
    ap.add_argument("--stats", type=Path, required=True, help="docs/stats.json")
    ap.add_argument("--bbl-distinct-works", type=int, default=None,
                    help="COUNT(DISTINCT eli_uri) of materialien.db botschaft_documents "
                         "(read-only on the live DB); default: the German versions")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    st = stats_counts(args.stats, args.bbl_distinct_works)
    cvc = curia_vista_counts(args.curia_vista)
    ab = ab_index_counts(args.ab_index, curia_vista_first_pages(args.curia_vista))
    loaded = cvc.get("debates_bar_scans_loaded")
    lines = {
        "bundesblatt": st["bundesblatt"],
        "vernehmlassungen": st["vernehmlassungen"],
        "curia_vista_geschaefte": cvc["geschaefte"],
        "debates_1999_curia_vista": cvc["debates_curia_vista"],
        # Counted: what is loaded with full text. The archive's listing
        # (index) is reported beside it for completeness.
        "debates_1891_1999_bundesarchiv": loaded or ab,
        "debates_1891_1999_listed_by_the_archive": ab,
    }
    other = cvc.get("bundesarchiv_other_series_loaded")
    if other:
        lines["bundesarchiv_parliamentary_series"] = other
    other_n = other["entries"] if other else 0
    hist_n = (loaded or ab)["entries"]
    # Like-for-like: the Bundesarchiv's text unit is one Geschäft in one
    # council at one sitting — jointly debated Geschäfte are separate units
    # sharing the same pages (1990s: 3,082 shared page ranges, 8,539 units,
    # each its own Geschäftsnummer) — so Curia Vista is counted at the same
    # unit (agenda item x Geschäft). 'strictest' counts Curia Vista per
    # agenda item instead.
    like_for_like = (st["bundesblatt"]["entries_conservative"]
                     + st["vernehmlassungen"]["entries_conservative"]
                     + cvc["geschaefte"]["entries"]
                     + cvc["debates_curia_vista"]["geschaeft_item_pairs"]
                     + hist_n + other_n)
    conservative = (st["bundesblatt"]["entries_conservative"]
                    + st["vernehmlassungen"]["entries_conservative"]
                    + cvc["geschaefte"]["entries"] + cvc["debates_curia_vista"]["entries"]
                    + hist_n + other_n)
    documents = (st["bundesblatt"]["entries_documents"]
                 + st["vernehmlassungen"]["entries_documents"]
                 + cvc["geschaefte"]["entries"] + cvc["debates_curia_vista"]["geschaeft_item_pairs"]
                 + hist_n + other_n)
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "matex": MATEX,
        "counting_rule": ("One entry per document / procedure / Geschäft / debate unit; "
                          "speeches, Vorstoss texts and Federal Council answers are features "
                          "of an entry, never entries; covers, title pages, contents and speakers' "
                          "lists are excluded. 'like_for_like' counts the Bundesblatt once per "
                          "work (all languages together), Vernehmlassungen per procedure and "
                          "debates per Geschäft per council per sitting in both eras (the "
                          "Bundesarchiv's own text unit); 'strictest' counts Curia Vista "
                          "debates per agenda item instead; 'documents' counts every language "
                          "version and every consultation document. Only what is loaded "
                          "with full text counts."),
        "date_floors": {
            "bundesblatt": st["bundesblatt"]["first_year"],
            "vernehmlassungen": st["vernehmlassungen"]["first_year"],
            "debates": ((loaded or {}).get("first_date") or str(ab["first_year"])),
            "geschaefte_spine": cvc["geschaefte"]["first_submission"],
        },
        "lines": lines,
        "totals": {"like_for_like": like_for_like, "strictest": conservative,
                   "documents": documents, "matex": MATEX["entries"],
                   "ahead_like_for_like": like_for_like - MATEX["entries"],
                   "ahead_strictest": conservative - MATEX["entries"],
                   "ahead_documents": documents - MATEX["entries"]},
        "inputs": {"curia_vista_snapshot": cvc.get("snapshot"),
                   "curia_vista_downloaded": cvc.get("downloaded")},
    }
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
