#!/usr/bin/env python3
"""Spot check of statute_versions.db against independent renditions.

    python scripts/ws2_spot_check_versions.py --db output/statute_versions.db \\
        --n 25 --seed 20261202 --out docs/claude/bgex-parity-2026-12/ws2_spot_check_versions.json

Fedlex XML tier: N random (edition, main-body article) pairs. The edition's
HTML rendition (a separate Fedlex manifestation of the same consolidation)
is fetched, and the stored article text must occur in it letter for letter
(letters only, so footnote markers and paragraph numbers do not count).

BS 1948 tier: N random main-body articles of BS acts tied to a Fedlex work,
compared with the same article in the work's earliest XML edition. The
ratio (difflib, letters only) shows OCR quality and that the article is the
same provision; an article amended between 1948 and that edition scores low
for a legitimate reason, so low scores are listed for reading, not failed.

Network: Fedlex SPARQL + filestore (live check, not part of make test).
"""
from __future__ import annotations

import argparse
import difflib
import html as _html
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

import requests

UA = {"User-Agent": "OpenCaseLaw/1.0 (+https://opencaselaw.ch)"}
SPARQL = "https://fedlex.data.admin.ch/sparqlendpoint"
LANG = {"de": "DEU", "fr": "FRA", "it": "ITA"}


def letters(s: str) -> str:
    return re.sub(r"[^a-zäöüßàâçéèêëîïôûùÿœ]", "", (s or "").lower())


def html_url(consolidation: str, lang: str) -> str | None:
    q = f"""PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#>
    SELECT ?url WHERE {{ <{consolidation}> jolux:isRealizedBy ?e .
      ?e jolux:language <http://publications.europa.eu/resource/authority/language/{LANG[lang]}> ;
         jolux:isEmbodiedBy ?m . ?m jolux:userFormat <https://fedlex.data.admin.ch/vocabulary/user-format/html> ;
         jolux:isExemplifiedBy ?url }}"""
    r = requests.post(SPARQL, data={"query": q}, headers={**UA, "Accept": "application/sparql-results+json"},
                      timeout=120)
    r.raise_for_status()
    b = r.json()["results"]["bindings"]
    return b[0]["url"]["value"] if b else None


def html_letters(url: str) -> str:
    r = requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    t = r.content.decode("utf-8", "replace")
    # Drop footnote markers (<sup><a href="#fn...">) and the footnote block;
    # keep other <sup> ("2<sup>e</sup> partie" is text).
    t = re.sub(r'(?is)<sup[^>]*>\s*<a [^>]*href="#fn[^"]*"[^>]*>.*?</a>\s*</sup>', " ", t)
    t = re.sub(r'(?is)<div class="footnotes">.*?</div>', " ", t)
    t = re.sub(r"(?is)<[^>]+>", " ", t)
    return letters(_html.unescape(t))


def check_xml(c, n: int, rng: random.Random) -> list[dict]:
    ids = [r[0] for r in c.execute("SELECT edition_id FROM editions WHERE tier='fedlex_xml'")]
    out = []
    tried = 0
    while len(out) < n and tried < n * 6:
        tried += 1
        eid = rng.choice(ids)
        e = c.execute("SELECT * FROM editions WHERE edition_id=?", (eid,)).fetchone()
        arts = c.execute(
            "SELECT a.article_num, t.body FROM edition_articles a JOIN texts t ON t.text_id=a.text_id "
            "WHERE a.edition_id=? AND a.section='' AND length(t.body) > 40", (eid,)).fetchall()
        if not arts:
            continue
        a = rng.choice(arts)
        url = html_url(e["consolidation_uri"], e["lang"])
        if not url:
            out.append({"edition": e["consolidation_uri"], "lang": e["lang"], "article": a["article_num"],
                        "result": "no_html_rendition"})
            continue
        ok = letters(a["body"]) in html_letters(url)
        out.append({"sr": e["sr"], "edition": e["consolidation_uri"], "lang": e["lang"],
                    "article": a["article_num"], "chars": len(a["body"]), "html": url,
                    "result": "match" if ok else "MISMATCH"})
        print(out[-1]["result"], e["sr"], e["date_applicability"], e["lang"], "Art.", a["article_num"],
              file=sys.stderr)
    return out


def check_bs(c, n: int, rng: random.Random) -> list[dict]:
    rows = c.execute(
        "SELECT e.edition_id, e.work_uri, e.sr, e.bar_file, a.article_num, t.body "
        "FROM editions e JOIN edition_articles a ON a.edition_id=e.edition_id "
        "JOIN texts t ON t.text_id=a.text_id "
        "WHERE e.tier='bs_1948' AND e.lang='de' AND e.work_uri IS NOT NULL AND a.section='' "
        "AND length(t.body) > 60").fetchall()
    rng.shuffle(rows)
    out = []
    for r in rows:
        if len(out) >= n:
            break
        x = c.execute(
            "SELECT e.date_applicability, e.source_url, t.body FROM editions e "
            "JOIN edition_articles a ON a.edition_id=e.edition_id JOIN texts t ON t.text_id=a.text_id "
            "WHERE e.tier='fedlex_xml' AND e.lang='de' AND e.work_uri=? AND a.article_num=? "
            "AND a.section='' ORDER BY e.date_applicability LIMIT 1",
            (r["work_uri"], r["article_num"])).fetchone()
        if not x or not x["body"].strip():
            continue
        ratio = difflib.SequenceMatcher(None, letters(r["body"]), letters(x["body"]),
                                        autojunk=False).ratio()
        out.append({"sr": r["sr"], "bar_file": r["bar_file"], "article": r["article_num"],
                    "xml_edition": x["date_applicability"], "ratio": round(ratio, 3),
                    "bs_text": r["body"][:300], "xml_text": x["body"][:300]})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    c = sqlite3.connect(f"file:{args.db}?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    rng = random.Random(args.seed)
    xml = check_xml(c, args.n, rng)
    bs = check_bs(c, args.n, rng)
    ratios = sorted(b["ratio"] for b in bs)
    out = {
        "seed": args.seed,
        "fedlex_xml": {"checked": len(xml),
                       "match": sum(1 for x in xml if x["result"] == "match"),
                       "mismatch": sum(1 for x in xml if x["result"] == "MISMATCH"),
                       "no_html": sum(1 for x in xml if x["result"] == "no_html_rendition"),
                       "items": xml},
        "bs_1948": {"checked": len(bs),
                    "ratio_median": ratios[len(ratios) // 2] if ratios else None,
                    "ratio_ge_0_9": sum(1 for r in ratios if r >= 0.9),
                    "items": bs},
    }
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "items"} if isinstance(v, dict) else v
                      for k, v in out.items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
