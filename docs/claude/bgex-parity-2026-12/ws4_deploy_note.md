# WS4 — Literature: deploy note (for Jonas)

Branch `claude/jolly-volhard-bffd40`, not pushed. Counts in
`ws4_counts.json`, census in `ws4_sources.md`, spot check in
`ws4_spotcheck.md`.

## Result (2 Dec 2026, `ws4_counts.json`)

| | Works (deduplicated) | Oldest |
|---|---|---|
| BGEx LiterEx | 71,185 | 1507 |
| Ours, everything harvested | **162,184** (full text 953 in shards*, OA link 32,570, catalogue only 128,661) | **1471** (Bartolus, *Super prima parte Codicis*, Basel; e-rara) — 80 works before 1507 |
| Ours, catalogues not counted | 58,309 + 999 commentaries ≈ 59,300 | 1471 |

\* the served DB adds ~9k full texts from its cache at build time.

The oldest-work lead holds with or without the catalogues; the lead in works
rests on the Helveticat and swisscovery records, which are therefore served
(decision 1, taken 2 Dec). Of the 162,184 works,
89,044 exist only in a catalogue (swisscovery 73,019, Helveticat 16,025).

## What the branch changes

| File | Change | Gate |
|---|---|---|
| `scrapers/scholarship/sru_alma.py` (new) | Alma SRU harvester for Helveticat and swisscovery: year slices under the 10,000-hit cap, each slice saved on completion, resumable, catalogue-only records | — |
| `scrapers/scholarship/{helveticat_law,swisscovery_law}.py` (new) | adapters for `harvest_all` | — |
| `scrapers/scholarship/law_vocab.py` (new) | word-bounded law vocabularies for e-rara (two tiers) and unclassified repositories | — |
| `scrapers/scholarship/works.py` (new) | work identity (DOI / ISBN / title + year) and access class | — |
| `scrapers/scholarship/sources.py` | five sources: `erara_law`, `lory_unilu_law`, `fernuni_law`, `helveticat_law`, `swisscovery_law`; new fields `match_regex`, `title_regex`, `catalogue_only` | material scraper addition |
| `scrapers/scholarship/oai_pmh.py` | regex filters (`match_regex` anywhere, `title_regex` in titles); link choice: SONAR landing page instead of the dead n2t.net ARK, DOI link when a record has no URL | material scraper change; also fixes 8 served USI links |
| `scrapers/scholarship/{incremental,harvest_all}.py` | pass the regexes through; give custom adapters a wall-clock deadline (`OCL_SCHOLARSHIP_CHILD_DEADLINE`) so the SRU adapter stops a minute before the kill | — |
| `search_stack/build_legal_scholarship.py` | writes `isbn` (the column existed, nothing filled it); serves catalogue-only shards while `SERVE_CATALOGUE_SOURCES` is on (**on**, per your decision of 2 Dec) | build behaviour, no schema change |
| `mcp_server.py` | catalogue records ranked after records with text or an online copy, and labelled "Catalogue record only … no text held here" in `search_scholarship` / `get_scholarship`; the `list_scholarship_sources` notice no longer says "all open-access" once catalogue sources are served | serving text and the tool descriptions (also `docs/openai-tools.json`) |
| `scripts/scholarship_ws4_counts.py`, `scripts/scholarship_ws4_spotcheck.py` (new) | the like-for-like count; the live spot check | — |

**`publish.py` is not changed.** Step 2h already runs every active source
through `harvest_all` under its budget, so no step-2h edit is needed. If you
want the backfill inside the pipeline instead of by hand (below), that is a
step-2h change and comes to you first.

## Decisions for you

1. **Serve the catalogue records — decided 2 Dec: serve, labelled, ranked
   after records with text.** The switch is on. After the first Sunday
   build with the backfilled shards, `search_scholarship` returns catalogue
   records after every record with text or an online copy (relevance order,
   year order and author browse alike; a `source=` filter on a catalogue
   returns its records as before), each marked "Catalogue record only … no
   text held here" with its library link. Measured on a local build from
   production's shards plus the new ones (201,052 rows): the DB grows by
   ~0.4 GB (262 → 676 MB without the full-text cache). Without the demotion
   the first 7–8 hits for "Mietrecht Kündigung" were all catalogue records;
   with it, the ZHAW/BORIS articles come first and the catalogue books
   follow. Cost (warm): "Recht" 34 ms instead of 17 ms, an author-only
   browse 76 ms instead of 1 ms.
2. **swisscovery licence.** SLSP publishes no licence for its catalogue
   metadata. Helveticat's is clear (NB open-data policy). Bibliographic facts
   are not protected by Swiss copyright and Switzerland has no database
   right, but SLSP should still be asked; the swisscovery records can be
   held back by deactivating the source if they object.
3. **UNIL / BFH / SUPSI.** Their repositories refuse harvesters (bot
   challenge, firewall, no OAI). A short request to each library would open
   them; drafts on request.

## Deploy (when you OK it)

Code path as usual: push, then `git merge --ff-only` on the VPS.
Then the first harvests, by hand, outside the publish window (all polite,
1 request/s; times measured locally on 2 Dec):

```bash
cd /opt/caselaw/repo && python3 -m scrapers.scholarship.harvest_all --only helveticat_law --budget-seconds 0
```

```bash
cd /opt/caselaw/repo && python3 -m scrapers.scholarship.harvest_all --only swisscovery_law --budget-seconds 0
```

```bash
cd /opt/caselaw/repo && python3 -m scrapers.scholarship.harvest_all --only erara_law --budget-seconds 0
```

```bash
cd /opt/caselaw/repo && python3 -m scrapers.scholarship.harvest_all --only lory_unilu_law --budget-seconds 0 && python3 -m scrapers.scholarship.harvest_all --only fernuni_law --budget-seconds 0
```

Approximate times: Helveticat ~40 min, swisscovery ~2 h, e-rara ~1 h
(10 records per OAI page), LORY + UniDistance 1 min. Without the hand
backfill the weekly step 2h gets there on its own, over several Sundays:
the SRU sources keep each finished slice, e-rara resumes from its window
stack.

Weekly cost afterwards: the catalogues refresh their two most recent years
monthly and older years twice a year, so on most Sundays they cost seconds;
e-rara and the two repositories run incrementally like the other OAI
sources.

Afterwards, on the VPS, once the Sunday build has run:

```bash
cd /opt/caselaw/repo && python3 scripts/scholarship_ws4_counts.py --db output/legal_scholarship.db --jsonl-dir output/legal_scholarship --out docs/claude/bgex-parity-2026-12/ws4_counts.json
```

(`--jsonl-dir` is harmless with the catalogues served: a record in both the
DB and a shard is counted once.)

## Checks done here

- `make test` green (see the commit message for the count); new offline
  tests: `test_scholarship_sru_alma.py`, `test_scholarship_works_count.py`,
  `test_scholarship_law_vocab.py`, `test_scholarship_catalogue_serving.py`,
  `test_oai_identifier_links.py`.
- Live harvests of every new source into a scratch directory, the count
  over production's 54,567 shard records plus the new shards, and a spot
  check of random records against their sources.

## Follow-ups (not in this branch)

- `oai_pmh` maps DSpace "bookPart"/"Book Section" to `pub_type='book'`
  (the `book` test runs before `bookpart`), so the served type counts mix
  chapters into books. Affects existing sources.
- ArODES (HES-SO) and OST: business-law titles worth a title-only filter.
- e-rara's descriptions name the Basel law faculty for most disputations;
  the 17th–19th c. sets hold more legal prints than the title vocabulary
  finds. A second pass on mods `relatedItem` or GND subjects could raise
  recall.

## e-rara: harvested from the Mac (2–3 Dec 2026)

e-rara refuses the VPS: timeouts, then 403 even on `Identify`. On 2 Dec the
backfill there was stopped. Since 588fb185 the harvester stops a source on
its first 401/403/429 instead of bisecting. The same harvest therefore ran
from the Mac
(`harvest_all --only erara_law --budget-seconds 0`, 23:16–01:22 UTC,
4,807 pages, 17 windows after the 504 on the full range, outcome clean, no
gaps): 5,577 records, the same `source_record_id`s and titles as the WS4
scratch harvest; 5,574 Public Domain Mark, 3 CC BY-SA 4.0; oldest 1471, 86
records dated before 1507.

Installed 3 Dec 01:24 UTC into `output/legal_scholarship/` on the VPS
(root, 644, SHA-256 checked: shard `8051525b…`, state `69ed4b93…`). The
pending state with the bisected stack, together with the empty `.partial`,
is kept in `/mnt/HC_Volume_104655575/ws4_erara_vps_state_20261202/`. The
records are served after the next Sunday build.

From the VPS, the weekly incremental of `erara_law` will be refused and stop
after one request. The shard stays as it is. New e-rara prints and the
quarterly full (`next_full_after` 2027-03-02) need the Mac run again, or
an allowlisting by e-rara.
