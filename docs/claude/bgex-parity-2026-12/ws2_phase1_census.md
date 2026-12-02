# WS2 Phase 1: census of federal statute history and the AS (2 Dec 2026)

Reproduce with `python scripts/ws2_fedlex_census.py --out docs/claude/bgex-parity-2026-12/ws2_census.json --bar-dir <extracted BAR dump>`.
The figures below are from `ws2_census.json` (Fedlex SPARQL, 2 Dec 2026).

## Amtliche Sammlung (AS)

| | count |
|---|---|
| Fedlex AS acts (`oc` family, `jolux:Act`), 1948–2026 | 46,091 |
| of these with a file on Fedlex (any format) | 23,370 (all 1998 and later) |
| Fedlex AS entries before 1948 (AS Neue Folge vols. 1–63: 3,549; first series I–XI: 193) | 3,742, metadata shells with no title and no file |
| BGEx claim | 45,490 since 1948 |

Fedlex holds no files and no BAR link for AS 1948–1997 (`eli/oc/<year>/<pDE>_<pFR>_<pIT>`, the expressions carry the citation and the title only).

**New source: the Federal Archives' open data.** opendata.swiss dataset `official-compilation-of-federal-legislation-bs-as-1947-2018` (organisation: Schweizerisches Bundesarchiv; terms: `terms_open`). The BAR had the AS 1948–2018 and the Bereinigte Sammlung 1848–1947 converted from its scans into Akoma Ntoso 2.0 XML, with each act's first and last printed page (`ch:actFirstPageNumber` / `ch:actLastPageNumber`). There are no page markers inside an act, and the text is OCR ("Aus-rüstungsgegenstände", "'" for "1"); the readme says it is "not 100 % error-free".

| BAR XML files | DE | FR | IT |
|---|---|---|---|
| AS / RO / RU 1948–2018 | 38,396 | 38,595 | 38,788 |
| BS / RS / CS (law in force on 1 Jan 1948) | 2,352 | 2,353 | 2,353 |

Per year the BAR files cover about 96–98 % of Fedlex's acts (1948: 359 DE of 370; 1990: 586 of 600; 2005: 827 of 826). **Citation join:** 37,953 of 38,396 German files (98.8 %) match a Fedlex German expression on year + first page, and the citation string comes from that expression's `dct:identifier` ("AS 1960 1009"), never assembled. 443 files do not match (most from the 1990s); they get no citation until checked.

**AS 1848–1947 (the original series):** the BAR portal digitised only the Bereinigte Sammlung for that period ("Amtliche Sammlung (1948–1998)" in its own source list). The 97 GB ADS open-data dump of the portal (read through HTTP range requests, not downloaded) has no AS series at all: Bundesblatt 57,200, AB 46,917, Bundesrat minutes 18,255, BS 65 volume PDFs and others. No official digitised source for the original AS before 1948 is known yet.

**Like-for-like estimate (to be confirmed by the Phase 3/4 count):** publications since 1948 with text in at least one language ≈ 22,000–22,400 (BAR 1948–1997, union of languages) + 23,370 (Fedlex 1998–) ≈ 45,400–45,800 against BGEx's 45,490. That margin is thin. The BS adds 2,352 acts (1848–1947 law in force on 1 Jan 1948); the original AS before 1948 would widen it if a source turns up.

## Consolidations (SR acts)

| | count |
|---|---|
| ConsolidationAbstract works | 17,331 (10,681 repealed, 6,650 not) |
| distinct SR numbers | 9,079 |
| dated consolidations | 56,633 |
| with German XML (article structure, verbatim) | 12,306 |
| with German PDF-A | 29,215 |
| with German Word (.doc) | 7,916 |
| with no German file | about 24,000, nearly all dated before 2000 |

By year: before 2000 almost every dated consolidation is a date with no file. From 2000 to 2020 the editions are PDF (with Word for some). XML becomes the rule only from about 2021, with a few hundred per year from 2011.

### Big four on Fedlex

| Act | editions | with a file | first with a file | with XML | first XML |
|---|---|---|---|---|---|
| ZGB (210) | 71 | 45 | 2000-01-01 | 12 | 2011-01-01 |
| OR (220) | 102 | 56 | 2000-01-01 | 15 | 2021-01-01 |
| SchKG (281.1) | 76 | 28 | 2001-01-01 | 7 | 2019-01-01 |
| StGB (311.0) | 121 | 87 | 1995-01-01 | 21 | 2019-01-01 |

## What this changes in the WS2 plan

1. **Versions sidecar (`statute_versions.db`)** has three tiers, and each row says which one it is:
   - Fedlex XML editions (12,306 DE, plus FR/IT): article-level and verbatim, parsed with `build_statutes_db.parse_root`.
   - Fedlex PDF / Word-only editions 2000–2020 (about 17,000 DE): article split by the font-verified header logic already in `mcp_server` (`_pdf_page_lines`), flagged `not_verbatim`; never served as a quotation.
   - BS 1948 (BAR XML, OCR): the 1948 state of every act in force then, flagged OCR.
2. **AS sidecar (`amtliche_sammlung.db`)**: Fedlex born-digital for 1998 onwards (XML/HTML where present, PDF-A text otherwise, with the printed AS page read off each PDF page); the BAR XML for 1948–1997 (OCR, publication-level cite plus the printed page range, no inner page cites, because the source has no page markers). The planned "BAR scans" phase becomes an ingest of the BAR XML; no portal crawling is needed for 1948–1997.
3. **Big four before 1948**: the BS gives the 1 Jan 1948 text with its amendment footnotes. An article with no amendment note in the BS is in its original wording, so it can be dated back to entry into force; every other pre-1948 wording needs the original AS text, which no official digitised source holds, so it is withheld. OR 1881 (repealed in 1912, so not in the BS) has no official digitised source; it is withheld unless one is found.
4. **1948–1999 versions of the big four**: reconstruct from the BS plus the chain of amending acts in the BAR AS XML. Each version cites the amending act's Fedlex identifier. Only amendments the parser can apply with certainty (a whole article replaced, inserted or repealed) are used; partial wording changes ("in Abs. 2 wird ... ersetzt") are withheld.

## Lead for BS page cites (from WS1, 2 Dec)

The ADS dump holds the BS as 65 volume PDFs with a text layer per page. The BAR XML gives only each act's first and last page, so these PDFs are the place to read an inner BS page number ("BS 2 474") off the page itself, if a later phase needs one. WS1's range reader is `search_stack/ads_zip.py` on `claude/ws1-parliament` (4ba836fc). Known defects in the dump: some rows repeat a wrong Referenznummer, 71 AB folders hold a neighbour's PDF byte for byte, and one unit is filed under the wrong year. Before using a BS PDF, check its catalogue-sheet "Ref. No" against its folder id and its volume against the readme table.
