---
license: cc0-1.0
language:
  - de
  - fr
  - it
tags:
  - legal
  - swiss-law
  - case-law
  - court-decisions
  - nlp
  - full-text
  - citation-graph
  - mcp
  - multilingual
pretty_name: Swiss Case Law
authors:
  - Jonas Hertner
size_categories:
  - 1M<n<10M
task_categories:
  - text-classification
  - summarization
  - question-answering
configs:
  - config_name: default
    data_files:
      - split: train
        # Court files only: data/delta-YYYY-MM-DD.parquet (ends in a digit) has
        # other columns, and load_dataset fails on a split whose files differ.
        # scripts/check_hf_unmanaged_parquet.py checks that this reads every court.
        path: "data/*[!0-9].parquet"
---

# Swiss Case Law Dataset

**1,040,000+ published decision records (900,000+ unique decisions) from Swiss federal, cantonal, and regulatory bodies.**

*Figures as of 2026-12-03 — refreshed daily; live counts at [opencaselaw.ch](https://opencaselaw.ch).*

Full text, structured metadata, extracted case-citation references, and daily updates. The dataset contains German, French, and Italian decisions; the export schema also reserves `rm` for Romansh.

[![Dashboard](https://img.shields.io/badge/Dashboard-live-d1242f)](https://opencaselaw.ch)
[![GitHub](https://img.shields.io/badge/GitHub-source-black)](https://github.com/jonashertner/opencaselaw)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-opencaselaw--ch-0A66C2)](https://www.linkedin.com/company/opencaselaw-ch/)
[![MCP Server](https://img.shields.io/badge/MCP-live-blue)](https://mcp.opencaselaw.ch/health)
[![Data License: CC0--1.0](https://img.shields.io/badge/Data_License-CC0--1.0-blue.svg)](https://creativecommons.org/publicdomain/zero/1.0/)
[![Code License: MIT](https://img.shields.io/badge/Code_License-MIT-green.svg)](https://github.com/jonashertner/opencaselaw/blob/main/LICENSE)

## Dataset Summary

The largest open collection of Swiss court decisions: 1,040,000+ decision records from 137 federal, cantonal, regulatory, and international courts, scraped from official publication channels. These records represent 900,000+ unique decisions: the Romandie portals (GE, VD) and a few others publish one ruling under two identifiers (procedure number + decision number), so 129,654 rows are cross-identifier duplicate representations, which we retain and link rather than delete. New decisions are added every night.

- **20+ federal courts and bodies**: BGer, BVGer, BStGer, BPatGer, BGE, FINMA, WEKO, EDÖB, MKG (Militärkassationsgericht), VPB/JAAC series (1987–2017), Sports Tribunal, and more
- **15,836 archived official rows under `ch_vb`**: 2,502 VPB/JAAC rulings (1987–2017) plus 13,334 restored Bundesblatt and Amtliche Sammlung pages, counted in the record totals above. The pages are not rulings; their dates are unreliable, all are tagged `language=de` though many are French or Italian, and they cite as "Bundesverwaltung &lt;docket&gt;". The Amtliches Bulletin pages were removed from `ch_vb` on 2026-12-02 — those verbatim debates are now served live via `search_debates` / `get_debate`, not as bulk Parquet.
- **104 cantonal courts** across all 26 cantons
- **ECHR/EGMR**: 9,699 ECtHR judgments in total — every Chamber and Grand Chamber judgment of importance 1–3 against any respondent state, French or English — of which 1,540 have Switzerland as respondent (BGE-published EGMR translations plus HUDOC Switzerland-tagged judgments). Not part of this CC0 dedication — see the note below.
- **Current decision languages**: French (487,228; 46.7%), German (471,496; 45.2%), Italian (83,694; 8.0%); the export schema also reserves `rm`, and `en` for the ECtHR judgments whose only authoritative text is English (those rows are excluded from this export)
- **Temporal range**: 1875–present (BGE historical vol. 1 from 1875)
- **10 million extracted case-citation references** (~9.9 million resolved, with confidence scores)
- **~12.5 million statute-decision links** in `graph/statute_references.parquet` (e.g., which decisions cite Art. 41 OR)
- **34 structured fields** per decision in Parquet; 27 in the FTS5 search index

**What this Parquet dataset contains:** the decisions corpus (`data/`), the citation and statute-reference graph (`graph/`), and structured decision sections (`structure/`). `structure/` is refreshed only when its export fits the nightly build's time budget, so it can lag `data/` by days; the live sidecar behind the MCP tools is always current.

**Not included as bulk Parquet — served live via the [MCP API](https://mcp.opencaselaw.ch) and [dashboard](https://opencaselaw.ch):** the full **law texts** and **legislative materials**. These are queried in real time (`get_law`, `search_laws`, `get_legislation`, `get_materialien`) and sourced from Fedlex SPARQL (5,548 federal laws / 134,223 articles in each of DE/FR/IT), direct cantonal-portal scraping with LexFind fallback (18,806 cantonal laws / 469,707 articles), and verbatim federal Materialien: the Bundesblatt documents (Federal Council Botschaften, Berichte and Stellungnahmen, parliamentary committee reports, Erlassentwürfe; complete against Fedlex since 1999, 1850–1999 being added from the Federal Archives scans) and the federal Vernehmlassungen (every Fedlex consultation since 1993 with its Erläuternde Berichte, Vorlagen, Ergebnisberichte and Stellungnahmen, plus the FOJ legislative projects), alongside references for ~33,000 statute articles, digests for BV and BGFA, and Amtliches-Bulletin debate transcripts for the BV. The statute-decision *links* above are included in the download; the article *texts* are not.

## Quick Start

### Load with HuggingFace datasets

```python
from datasets import load_dataset

# Load all courts
ds = load_dataset("voilaj/swiss-caselaw")

# Load a single court
bger = load_dataset("voilaj/swiss-caselaw", data_files="data/bger.parquet")
```

### Load with pandas

```python
import pandas as pd

df = pd.read_parquet("hf://datasets/voilaj/swiss-caselaw/data/bger.parquet")
df_recent = df[df["decision_date"] >= "2024-01-01"]
print(f"{len(df_recent)} decisions since 2024")

# Filter by language
df_french = df[df["language"] == "fr"]

# Group by legal area
df.groupby("legal_area").size().sort_values(ascending=False).head(10)
```

### Direct download

Every court is a single Parquet file:

```
https://huggingface.co/datasets/voilaj/swiss-caselaw/resolve/main/data/bger.parquet
https://huggingface.co/datasets/voilaj/swiss-caselaw/resolve/main/data/bvger.parquet
https://huggingface.co/datasets/voilaj/swiss-caselaw/resolve/main/data/zh_gerichte.parquet
```

Full list: [huggingface.co/datasets/voilaj/swiss-caselaw/tree/main/data](https://huggingface.co/datasets/voilaj/swiss-caselaw/tree/main/data)

### REST API (no setup)

Query via the HuggingFace Datasets Server — no installation required:

```bash
# Get rows
curl "https://datasets-server.huggingface.co/rows?dataset=voilaj/swiss-caselaw&config=default&split=train&offset=0&length=5"

# Dataset info
curl "https://datasets-server.huggingface.co/info?dataset=voilaj/swiss-caselaw"
```

### Command-line client (scripts and agents)

`ocl` is a dependency-free Python client over the same public API, made for two jobs: checking the citations in a draft (each reference comes back resolved, missing or ambiguous, with pinpoints verified against the structure index) and saving the evidence behind a memo into a folder with the full texts, the requested Erwägungen, statute articles, a plain-language `INDEX.md` and a hashed `manifest.json`. Install with `pipx install opencaselaw-cli` (or `uv tool install opencaselaw-cli`); guide: [docs/research-cli.md](https://github.com/jonashertner/opencaselaw/blob/main/docs/research-cli.md).

### Full-text search via MCP

Connect the dataset to Claude, ChatGPT, Cursor, Gemini, Grok, or any MCP client for natural-language search over all 1,040,000+ decisions, statute lookup, citation graph traversal, legislative history, and more. The MCP server exposes **47 tools total — 45 in remote (public) mode**; the 2 local-only `update_database` / `check_update_status` tools are hidden when REMOTE_MODE=True. Tools include verbatim head-note retrieval (`get_regeste`), structured Erwägung-paragraph access (`get_erwaegung`), full decision-structure decomposition (`get_decision_structure`), and a closed-corpus citation-integrity toolkit (`cite`, `check_claim_support`, `attest_response`) that audits every reference, statute, quotation, decision date, and — opt-in — proposition-grounding before an answer ships. The architecture defends against the two empirically-measured legal-LLM failure classes: **hallucination** (Dahl, Magesh, Suzgun & Ho, *Large Legal Fictions*, Journal of Legal Analysis 16(1) 2024 — 58–88 % of legal queries to general-purpose LLMs produced fabricated authority, range across ChatGPT-4 to Llama-2; the follow-up Magesh et al. *Hallucination-Free?* study, Journal of Empirical Legal Studies 22 (2025), measured 17–33 % on commercial legal-RAG tools) and **reasoning error** (Butler & Butler, *Legal RAG Bench*, arXiv:2603.01710, 2026 — citation real, source retrieved, proposition unsupported).

**Remote (no download needed):**

```bash
# Claude Code
claude mcp add --transport http swiss-caselaw https://mcp.opencaselaw.ch

# Claude (web/desktop/mobile): Customize → Connectors → Add custom connector → https://mcp.opencaselaw.ch

# ChatGPT: Plugins → + → Add custom MCP server → https://mcp.opencaselaw.ch (auth: None)

# Gemini CLI
gemini mcp add -s user --transport http swiss-caselaw https://mcp.opencaselaw.ch
# or manually, in ~/.gemini/settings.json:
# { "mcpServers": { "swiss-caselaw": { "httpUrl": "https://mcp.opencaselaw.ch" } } }
```

Search results include enriched metadata: court name (human-readable), court level, legal area, statute articles cited, citation count, and leading-case flag.

**Local (offline access, ~65 GB disk):**

```bash
git clone https://github.com/jonashertner/opencaselaw.git
cd caselaw-repo-1
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install mcp pydantic huggingface-hub pyarrow
claude mcp add swiss-caselaw -- /path/to/.venv/bin/python3 /path/to/mcp_server.py
# Windows: use .venv\Scripts\python.exe instead
```

On first search, the server downloads the Parquet files (~7 GB) from this dataset and builds a local SQLite FTS5 index (~58 GB). This takes 30–60 minutes and only happens once. After that, searches are instant.

### Artifact manifest and SQLite snapshot

The dataset may include machine-readable artifact metadata at `artifacts/manifest.json`. The manifest lists daily delta artifacts and may point to an optional full compressed SQLite base snapshot under `snapshot.sqlite_zst`, for example `artifacts/sqlite/snapshots/<date>.decisions.sqlite.zst`.

This snapshot is intended for local MCP/server bootstrap tools that want to avoid rebuilding the SQLite FTS5 database from Parquet. Consumers should verify the advertised SHA-256, decompress to a temporary database path, run a quick SQLite row/schema check, then atomically move it into place. If `snapshot` is `null`, use the Parquet rebuild path.

## Dataset Statistics

| Metric | Value |
|--------|-------|
| Total decision records | 1,040,000+ (live count, updated daily) |
| Unique decisions | 900,000+ (after cross-identifier linkage; 129,654 records are duplicate representations, retained and linked) |
| Courts | 137 |
| Temporal range | 1875–present |
| Average decision length | 22,775 characters |
| Full text coverage | 100% |
| Regeste (headnote) coverage | 37.5% |
| Case-citation references | ~9.9 million resolved (10 million extracted) |
| Statute-decision links | ~12.5 million |
| Federal laws indexed | 5,548 (134,223 articles per DE/FR/IT) |
| Cantonal laws indexed | 18,806 (469,707 articles, direct-scraped + LexFind) |
| Laws with Botschaft refs | 2,615 (33,465 articles) |
| Verbatim Bundesblatt Materialien | 43,000+ documents (DE/FR/IT) / ~5.5M paragraphs; Botschaften plus Berichte, Stellungnahmen, committee reports, Erlassentwürfe; 33,423 article links |
| Vernehmlassungen | 2,702 procedures since 1993 / 10,610 documents verbatim (Erläuternde Berichte, Vorlagen, Ergebnisberichte, Stellungnahmen — the latter on Fedlex systematically since 2016) |
| Legislation texts searchable | 33,000+ (federal + cantonal + intercantonal) |
| Scholarly commentaries | 1,700+ (OnlineKommentar.ch + OpenLegalCommentary.ch) |
| MCP tools | 47 total (45 remote in public mode + 2 local-only) |

> Rows from *Federal laws indexed* downward (laws, Bundesblatt Materialien, Vernehmlassungen, legislation texts, commentaries) are **platform figures served live via the MCP API**, not contents of this Parquet download. The Parquet dataset comprises `data/` (decisions), `graph/` (citations + statute-decision links), and `structure/`.

**Language distribution:**

| Language | Count | Share |
|----------|-------|-------|
| French (fr) | 487,228 | 46.7% |
| German (de) | 471,496 | 45.2% |
| Italian (it) | 83,694 | 8.0% |

**Reference graph:** ~9.9 million resolved citation edges (10 million extracted) and ~12.5 million statute-to-decision links. The most-cited decision is BGE 125 V 351 with 109,072 incoming citations.

**Search benchmark (frozen offline baseline):** `benchmarks/search_benchmark_2026-03-19_offline_full.json` records a 100-query run against a 1,078,177-row local `decisions.db`, with MRR@10 = 0.4697, Recall@10 = 0.4958, nDCG@10 = 0.5250, and Hit@1 = 0.33. This is a reproducible offline baseline, not a fully provisioned hosted-system score.

## Intended Uses

- **Legal research and case law analysis**: full-text search and citation network analysis across the Swiss court system
- **NLP research on multilingual legal text**: classification, summarization, named entity recognition, and cross-lingual tasks on German/French/Italian legal corpora
- **Legal tech development**: building search engines, citation analysis tools, and document drafting assistants grounded in Swiss jurisprudence
- **Academic study of Swiss jurisprudence**: tracking doctrinal evolution, identifying leading cases, analyzing court output over time

**Not intended for**: automated legal advice or replacing professional legal counsel. This dataset is a research and analysis resource, not a substitute for qualified legal representation.

## Limitations

- **Temporal coverage varies by court**: federal courts from 1996, some cantonal courts from 2000+; historical BGE volumes from 1875
- **Historical OCR artifacts**: BGE decisions from volumes 1–79 (1875–1953) were digitized from print and may contain OCR errors
- **Publication delays**: some cantonal courts have irregular publication schedules; decisions may appear weeks after being rendered
- **Language distribution is unbalanced by design**: it reflects actual court output (German and French cantons are larger), not balanced sampling
- **Anonymization varies by court**: most federal decisions are anonymized; some cantonal decisions may contain personal names or details
- **~1.9% short-text decisions**: some decisions are PDF-only publications where text extraction produced fewer than 500 characters; full text may be available at the source URL

## Dataset Creation

**Collection**: 59 automated scrapers target official court websites, APIs, and publication portals (Weblaw, Tribuna, FindInfo, Omnis, and direct court APIs). Each scraper is rate-limited and resumable — it tracks already-seen decisions and fetches only new ones.

**Deduplication**: `decision_id` is a deterministic hash of court code + normalized docket number. Decisions appearing across multiple sources are grouped and the version with the longest full text is kept. Cross-court overlap groups cover courts whose decisions are published on multiple portals (ZH: 17 sub-courts, AG: 18, VD: 3, BS: 3, BE: 2).

**Quality control**: content hashing (MD5 of full text) detects duplicate text; stub removal discards entries with fewer than 10 characters in both full text and regeste; text length validation flags suspicious entries.

**Pipeline**: scrapers run daily at 01:00 UTC; the publish pipeline starts at 03:30 UTC and rebuilds the FTS5 index, the reference graph, the Parquet export, and uploads to HuggingFace. Every run is a full rebuild with atomic swap (zero-downtime); a typical run takes 15–22 h (median ~18 h); the live index keeps serving the previous build until the swap. The "Notable" landing-page factoids refresh weekly on Sunday at 04:30 UTC; tunnel-dependent cantonal scrapers (JU, NE) retry at 10:00 UTC after the local SOCKS reverse-tunnel comes back up.

## Schema

The Parquet files use a 34-field schema. The 24 columns available in the FTS5 search index are listed below.

| # | Field | Type | Description |
|---|-------|------|-------------|
| 1 | `decision_id` | string | Unique ID: `{court}_{docket_normalized}` |
| 2 | `court` | string | Court code (e.g., `bger`, `zh_obergericht`) |
| 3 | `canton` | string | `CH` for federal, two-letter canton code otherwise |
| 4 | `chamber` | string | Chamber / Abteilung |
| 5 | `docket_number` | string | Original docket number (e.g., `6B_1234/2025`) |
| 6 | `decision_date` | string | ISO date of decision |
| 7 | `publication_date` | string | Date published online |
| 8 | `language` | string | Language code: `de`, `fr`, `it`, `rm` |
| 9 | `title` | string | Subject / Gegenstand |
| 10 | `legal_area` | string | Rechtsgebiet / Domaine juridique |
| 11 | `regeste` | string | Headnote / Regeste (present in 54.3% of decisions) |
| 12 | `full_text` | string | Complete decision text |
| 13 | `decision_type` | string | Urteil, Beschluss, Verfügung, etc. |
| 14 | `outcome` | string | Decision outcome (Gutheissung, Abweisung, ...) |
| 15 | `source_url` | string | Permanent URL to the original |
| 16 | `pdf_url` | string | Direct PDF link |
| 17 | `cited_decisions` | string | JSON array of cited decision references |
| 18 | `scraped_at` | string | Scrape timestamp |
| 19 | `source` | string | Data source identifier |
| 20 | `source_id` | string | Source-specific ID (e.g., Signatur) |
| 21 | `source_spider` | string | Name of the scraper that collected this decision |
| 22 | `content_hash` | string | MD5 hash of full_text for deduplication |
| 23 | `json_data` | string | Complete 34-field record as JSON |
| 24 | `canonical_key` | string | Normalized key for cross-source deduplication |

Full 34-field Parquet export schema: [`export_parquet.py`](https://github.com/jonashertner/opencaselaw/blob/main/export_parquet.py)

### `structure/` files

- `structure/structure.parquet`: one row per decision whose sections were extracted, ordered by `decision_id`. It carries `court` and `language`; the flags `has_sachverhalt`, `has_erwaegungen` and `has_dispositiv`; the extraction method of each section; and `erwaegungen_paragraph_count`, which is the number of rows `erwaegungen_paragraphs.parquet` holds for that decision.
- `structure/erwaegungen_paragraphs.parquet` (refreshed weekly): one row per Erwägung, with `decision_id`, `e_number` (`1`, `1.1`, `2a`, `3c/aa`, …), `depth`, `parent` and the verbatim `text`. If a decision's Erwägungen carry no numbers, its reasoning appears as a single row with `e_number` `"0"` and `depth` 0. That number is not in the decision, so it cannot be cited as a pinpoint; filter on `depth >= 1` to keep only numbered Erwägungen.

### Graph files: read before counting

- **`citations.parquet` `confidence_score` is a ranking heuristic, not a probability of correctness.** It starts at 0.55 and rewards a target court that matches the docket pattern, the same canton, the same court, a target older than the citing decision, and a target within one to three years of it; it is lowered when several decisions match one reference. Filtering on it therefore removes old and cross-jurisdiction citations first, whether they are right or not.
- **`statute_references.parquet` `mention_count` counts occurrences.** It is the number of times the decision (title, regeste and full text together) cites this article and paragraph, so a regeste that repeats a provision from the reasons counts it twice. Snapshots before late October 2026 carry 1 on every row: the extractor de-duplicated references within a decision before counting them. To count decisions citing a provision, count rows, not the sum of `mention_count`.
- **`law_code` is the code as written, upper-cased, in the language of the decision.** Two-word short titles are joined (`AsylV 1` is `ASYLV1`, `GebV SchKG` is `GEBVSCHKG`), and a lower-case edition prefix is kept (`aZG`, the Zollgesetz 1925, not `AZG`, the Arbeitszeitgesetz). Snapshots before late October 2026 dropped both: there `ASYLV` stands for any of the three asylum ordinances and `AZG` mixes both acts. `OR` and `CO` are one act; so are most codes that name a federal act. Resolve them with [`law_codes.json`](https://github.com/jonashertner/opencaselaw/blob/main/docs/data/law_codes.json): `alias_to_sr` for acts in force, `alias_to_repealed` (with validity dates) for repealed acts, and `alias_notes` for the codes a plain lookup gets wrong (cantonal homonyms such as `StG` or `PBG` in cantonal decisions, case collisions such as `KLV`/`KlV`, and `OPC`, which in decisions means the OPC-AVS/AI).
- **A BGE and its BGer judgment are two records.** For thousands of judgments both the `bge_*` record and the `bger_*` docket record carry statute references, and citations go mostly to the BGE side. Counting "decisions that cite article X" over both double-counts these judgments.

## Court Coverage

### Federal Courts

| Court | Code | Decisions | Period |
|-------|------|-----------|--------|
| Federal Supreme Court (BGer) | `bger` | 195,053 | 1996–present |
| Federal Administrative Court (BVGer) | `bvger` | 95,536 | 2007–present |
| BGE Leading Cases (incl. historical vol. 1–79) | `bge` | 35,882 | 1875–present |
| Federal Admin. Practice (VPB/JAAC) | `ch_vb` | 2,502 | 1987–2017 |
| Bundesblatt and Amtliche Sammlung pages (not rulings, see Dataset Summary) | `ch_vb` | 13,334 | mixed |
| Federal Criminal Court (BStGer) | `bstger` | 11,954 | 2004–present |
| EDÖB (Data Protection) | `edoeb` | 1,836 | 1992–present |
| FINMA | `finma` | ~405 | 2008–present |
| Militärkassationsgericht (MKG) | `mkg` | 1,247 | 1915–2025 |
| Federal Patent Court (BPatGer) | `bpatger` | 204 | 2012–present |
| Competition Commission (WEKO) | `weko` | 299 | 2009–present |
| Sports Tribunal | `ta_sst` | 121 | 2024–present |

> **Not included: European Court of Human Rights decisions.** The corpus behind
> `mcp.opencaselaw.ch` also carries 9,699 ECtHR decisions in total (`ecthr_chamber`,
> `ecthr_committee`, `ecthr_grand_chamber`, `hudoc_ch`, `bge_egmr`), of which 1,540
> have Switzerland as respondent. That text is
> © ECHR-CEDH, reproduced from HUDOC under the Court's own reuse terms
> (<https://www.echr.coe.int/copyright-and-disclaimer>), and is therefore **not
> part of this CC0 dedication** — CC0 is a rights waiver, and these are not our
> rights to waive. The material remains freely searchable and retrievable through
> the public API and MCP server, with attribution.

### Cantonal Courts (26 cantons, 104 courts)

| Canton | Courts | Decisions | Period |
|--------|--------|-----------|--------|
| Vaud (VD) | 3 | 180,014 | 1969–present |
| Genève (GE) | 2 | 172,184 | 1908–present |
| Zürich (ZH) | 23 | 87,225 | 1935–present |
| Ticino (TI) | 1 | 60,796 | 1922–present |
| Bern (BE) | 8 | 22,190 | 1962–present |
| Basel-Landschaft (BL) | 1 | 17,766 | 1980–present |
| Graubünden (GR) | 1 | 15,301 | 1992–present |
| St. Gallen (SG) | 8 | 15,100 | 1951–present |
| Fribourg (FR) | 2 | 14,926 | 2009–present |
| Aargau (AG) | 18 | 13,624 | 1923–present |

All 26 cantons covered: AG, AI, AR, BE, BL, BS, FR, GE, GL, GR, JU, LU, NE, NW, OW, SG, SH, SO, SZ, TG, TI, UR, VD, VS, ZG, ZH.

Live per-court statistics: **[Dashboard](https://opencaselaw.ch)**

## Data Sources

**Court decisions** — source-specific scrapers targeting official court platforms directly (federal court APIs, Weblaw, Tribuna, FindInfo, Omnis, plus custom portals for the smaller cantons). Federation includes federal courts (BGer, BVGer, BStGer, BPatGer), every Swiss cantonal court system, the Swiss-relevant European Court of Human Rights subset, and the federal regulators (FINMA, WEKO, EDÖB, UBI, ELCom, PostCom, ComCom). New decisions come only from these official sources. About a third of the records (`source` = `entscheidsuche`) were originally taken from [entscheidsuche.ch](https://entscheidsuche.ch), an independent collection of Swiss court decisions. Since March 2026, no new decisions have been taken from it.

**Federal legislation** — Fedlex SPARQL endpoint (Bundeskanzlei). Mirrored monthly into `statutes.db`; covers every consolidated federal act in DE/FR/IT.

**Cantonal legislation** — dual-source pipeline. **24 cantons** are scraped directly from their official Gesetzessammlungen (LexWork, SIL, ZH OpenData, TI Raccolta delle Leggi and the Vaud BLV — the same publishing systems the cantons themselves operate), parsed natively for clean article-level data. **JU and SZ**, and the ZH acts its portal does not publish, come from PDF extraction via [LexFind.ch](https://www.lexfind.ch). Combined into `cantonal_laws.db` (18,806 laws / 469,707 articles) and federated with `statutes.db` via SQLite FTS5. The live LexFind API also serves as a real-time fallback for SR numbers not yet in the local mirror, and as the discovery catalog for the broader `search_legislation` tool which spans 33,000+ legislation texts including ordinances and intercantonal agreements.

Decisions appearing in multiple sources are deduplicated by `decision_id` (a deterministic hash of court code + normalized docket number). The version with the longest full text is kept.

## Update Frequency

The dataset is updated daily via automated pipeline. New decisions are scraped, deduplicated, exported to Parquet, and uploaded to HuggingFace.

## Changelog

- 2026-10-12: Removed 99 parquet files from the repository root, left over from manual uploads on 2026-03-03 and 2026-03-14. They were never part of the `load_dataset` configuration, but direct downloads of them returned the March 2026 corpus. Current files are under `data/`; the old ones remain available at revision `b4746827`.
- 2026-10-11: The structure data was rebuilt on 10–11 October. `erwaegungen_paragraphs.parquet` of 2026-10-11 is the first built from it, and `structure/structure.parquet` is written every night again since 2026-10-12; it had not been updated since 2026-09-10. Its historical BGE rows now use the same `bge_*` ids as `erwaegungen_paragraphs.parquet`, where the old file had `bge_historical_*`. `erwaegungen_paragraph_count` now equals the rows of the paragraph file, and unnumbered Erwägungen are exported as `e_number` `"0"` (see "`structure/` files" under Schema). Details: [docs/MIGRATIONS.md](https://github.com/jonashertner/opencaselaw/blob/main/docs/MIGRATIONS.md).
- 2026-10-08: The default configuration now reads the court files only (`data/*[!0-9].parquet`). Before, `data/*.parquet` also matched the daily `data/delta-YYYY-MM-DD.parquet`, whose columns differ from the court files, so `load_dataset("voilaj/swiss-caselaw")` failed with a cast error ("column names don't match"). The daily deltas remain available under `artifacts/parquet/deltas/`, listed in `artifacts/manifest.json`.

## Legal Basis

This dataset contains only publicly available, officially published decisions. Under Swiss law, published judicial decisions are official works; OpenCaseLaw republishes those source texts and links every record back to the originating court or public body.

## License

The **code** for OpenCaseLaw is released under the MIT license.

The **dataset packaging and added metadata** are dedicated under **CC0-1.0**, to the extent any copyright or database rights exist in those additions. The underlying decision texts remain official published court decisions sourced from the originating courts or public bodies.

See the governance policy for source withdrawals, re-anonymization, and verified correction/removal requests: [`docs/governance-and-removal-policy.md`](https://github.com/jonashertner/opencaselaw/blob/main/docs/governance-and-removal-policy.md).

## Citation

```bibtex
@dataset{swiss_caselaw_2026,
  title={Swiss Case Law Dataset: 1,040,000+ Court Decision Records (900,000+ Unique) with Reference Graph and ECtHR Coverage},
  author={Jonas Hertner},
  year={2026},
  url={https://huggingface.co/datasets/voilaj/swiss-caselaw},
  note={1,040,000+ Swiss federal, cantonal, and regulatory decision records (900,000+ unique) with full text,
        structured metadata, ~9.9M resolved citation edges, ~12.5M statute links,
        5,548 federal laws, 18,806 cantonal laws,
        and legislative history (43,000+ verbatim Bundesblatt documents,
        2,702 Vernehmlassungen with 10,610 documents).
        Searchable via 47 MCP tools (45 remote in public mode + 2 local-only) from Claude, ChatGPT, Cursor, Gemini, Grok, or any MCP/function-calling client. Updated daily.}
}
```

## Links

- **Website**: [opencaselaw.ch](https://opencaselaw.ch) — live coverage statistics and dashboard
- **GitHub**: [github.com/jonashertner/opencaselaw](https://github.com/jonashertner/opencaselaw) — source code, scrapers, pipeline
- **MCP Server**: [setup guide](https://github.com/jonashertner/opencaselaw#1-search-with-ai) — full-text search for Claude Code, Claude Desktop, ChatGPT, and Gemini
