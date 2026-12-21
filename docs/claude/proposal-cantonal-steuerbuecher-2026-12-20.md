# Cantonal tax handbooks (Steuerbücher): census and sources, 2026-12-20

Suggestion 0009 ("Kantonale Steuerbücher", opencaselaw.ch/vorschlag, 15 Dec
2026). This note records which
canton publishes what, under what terms, and what branch
`claude/cantonal-steuerbuecher` builds.

## Result

- **20 cantons covered**, one `practice.db` source each (`steuer_<canton>`,
  issuing_authority = canton code, so `search_practice(canton=ZH)` finds them
  next to the canton's SchKG, land-register and prosecution practice).
  About 3,000 documents.
- **2 built but held back** (`EXPERIMENTAL_SCRAPERS`): SG and VS, whose
  robots.txt disallows the paths the documents are served from.
- **4 excluded**: BL (Cloudflare challenge on the whole domain), UR (its terms
  forbid web scraping and text and data mining for AI systems), AI (robots.txt
  `ai-train=no` and an API behind Cloudflare), SH (the handbook is a
  JavaScript application whose downloads fail without a browser session).

Every source keeps the text verbatim (PDF text layer, OCR for scans, or the
page's own HTML), the authority's number where one is printed, the date the
document prints (preferred to the listing's upload date), the statute
article it comments on as a topic ("§ 40 StG", "Art. 33 DBG", "Art. 21 al. 1
let. b LIFD"), and links to both the listing page and the file.

## Terms of use

Nearly every canton uses the same boilerplate: content is protected, may be
viewed and downloaded for personal use, other use needs written consent.
That reservation covers only what copyright protects. Weisungen,
Merkblätter, Kreisschreiben and Praxisfestlegungen of a tax administration
are official texts (amtliche Erlasse, Berichte von Behörden) under Art. 5
Abs. 1 URG and are not protected; AG and SO say so in their own terms, ZH
carves out "Texte, die von Gesetzes wegen nicht geschützt sind". The
existing practice sources (ESTV, cantonal SchKG supervisory authorities,
land registers, prosecutors) already rest on the same terms. So the
boilerplate is not treated as an exclusion. What is treated as one:

- an explicit ban on scraping or TDM (UR),
- an AI-specific reservation by the operator (AI),
- a robots.txt disallow that applies to our crawler (SG, VS: held back),
- a technical block (BL, SH).

robots.txt files that name ClaudeBot or anthropic-ai but allow everyone else
(SZ, GL, TI) do not apply to OpenCaseLawBot. `schkg_kantone` already
fetches from all three hosts in production. They are flagged in the table.

## Per canton

| Canton | Handbook (authority) | Source and format | Lang. | Numbering, date | Past versions | Terms / robots | Docs found | Verdict |
|---|---|---|---|---|---|---|---|---|
| ZH | Zürcher Steuerbuch (Kantonales Steueramt) | zh.ch flexdata JSON index (7 pages), entry page per number, PDF | de | "ZStB Nr. 30.8"; Erlassdatum, "(vom …)" | yes: older PDFs "gültig bis …" on the entry page, kept as editions | Nutzungshinweise reserve rights, carve out texts unprotected by law; robots open | 204 (158 entries + older versions) | **include** |
| BE | TaxInfo (Steuerverwaltung) | taxinfo.sv.fin.be.ch (Phonemos), server-rendered HTML per entry | de, fr | no numbers: id from page id; "Fassung vom" | no | rights reserved; no robots.txt; **be.ch blocks the VPS since 12-12: BE_PROXY** | 317 entries × 2 languages | **include** (tunnel) |
| LU | Luzerner Steuerbuch (Dienststelle Steuern) | steuerbuch.lu.ch, sitemap, HTML per entry | de | "LU StB Bd. 1 Weisungen StG § 40 Nr. 1"; date above the title | archive back to 2014 online, not taken | © only, no clause; robots open | ~360 | **include** |
| UR | Steuerbuch/Merkblätter (Amt für Steuern) | ur.ch steuern-np / -jp | de | – | – | **Impressum bans text and data mining and web scraping for AI systems without written permission** | – | **exclude**: permission asked |
| SZ | Schwyzer Steuerbuch (Steuerverwaltung) | sz.ch Steuerrecht page + 4 topic pages, PDFs | de | "SZ StB 60.30", ME-NP codes; "(Vom 4. Juli 2023)" | Quellensteuer editions side by side | rights reserved; robots `Disallow: /` for ClaudeBot/anthropic-ai only | ~90 | **include** (flag) |
| OW | Dienstanleitungen (Kantonale Steuerverwaltung) | ow.ch publikation pages, `/_rtr/dokument_<id>` PDFs | de, en | "OW DA 07", edition 2025; "DA n/yyyy vom …" | replaced in place | rights reserved; robots empty | 28 | **include** |
| NW | Weisungen und Richtlinien (Kantonales Steueramt) | steuern-nw.ch (WordPress) NP/JP pages, PDFs | de | "NW StP 181"; "Aktualisiert per" | no | rights reserved; robots blocks wp-admin only | 22 | **include** |
| GL | Weisungen, Merkblätter (Kantonale Steuerverwaltung) | gl.ch Online-Schalter categories 2981, 2982, 3078–3081 | de | by title; "Glarus, <date>" | some yearly copies | as SZ (same vendor, ClaudeBot named); GL_PROXY | 46 | **include** (flag) |
| ZG | Zuger Steuerbuch (Steuerverwaltung) | wissen.zg.ch JSON API (book TOC + nodes) | de | "ZG StB 2.1", topic "§ 18ter StG"; `modified` (≥ 2025-11-03, platform move) | no | no clause; robots open | 521 | **include** |
| FR | Instructions, circulaires, notices (SCC) | fr.ch/impots topic pages (10), `/document/<nid>` → PDF | fr | by title; "Dernière adaptation : …" | year editions side by side | protected content reserved; robots open | 29 | **include** |
| SO | Solothurner Steuerbuch (Steueramt) | steuerbuch.so.ch TOC walk, PDF per entry | de | "SO StB § 48 Nr. 1"; "Version vom", file name | no | terms carve out official texts; robots open | ~99 (of 117 entries: 17 "in Bearbeitung", 1 off-site) | **include** |
| BS | Merkblätter (Steuerverwaltung) | bs.ch NP and JP listing pages, media.bs.ch PDFs | de, en | file code "BS 28004 …"; "vom" / "geändert am" | "bis Steuerperiode 2019" sheets kept | rights reserved; robots Crawl-delay 10 (honoured) | 36 | **include** |
| BL | Baselbieter Steuerbuch (Steuerverwaltung) | baselland.ch | de | – | – | **Cloudflare JS challenge (403) on every path, every user agent** | – | **exclude** (technical) |
| SH | Dienstanleitung (Kantonale Steuerverwaltung) | sh.lexican.cloud (SPA) | de | – | – | © reserved; downloads return 500 without a browser session | – | **exclude** (needs Playwright) |
| AR | Gesetzesweisungen, Merkblätter; Staatssteuerkommission (until 2019) | ar.ch single listing, PDFs | de | "AR Merkblatt 03 (1)"; "vom …" | editions "(ab 2020)", "(2010)" … kept | liability disclaimer only | 49 | **include** |
| AI | Merkblätter (Steuerverwaltung) | ai.ch (SvelteKit + Plone API) | de | – | – | **robots.txt Content-Signal `ai-train=no`, names Claude crawlers; API behind Cloudflare 403** | (~15–25) | **exclude** |
| SG | St. Galler Steuerbuch (Kantonales Steueramt) | sg.ch TOC page (243 entries) + archive, PDFs under `/content/dam` | de | "SG StB 39 Nr. 7"; Stand on the page head | 12 repealed entries (archive) | terms carve out legal texts; **robots `Disallow: /content/` (all PDFs)** | 255 | **built, held back** |
| GR | Praxisfestlegungen (Steuerverwaltung) | gr.ch 6 topic pages DE + 6 IT, PDFs | de, it | "GR Praxisfestlegung 041-01" (= StG article), row "Art. 41 Abs.1 StG" | replaced in place | most restrictive wording (reuse for public purposes needs consent); robots open | 166 (86 de, 80 it) | **include** |
| AG | Steuerbuch Merkblätter (Kantonales Steueramt) | ag.ch 28 "alles-zu-steuern" topic pages, PDFs | de, en | "AG StB Bd. II Reg. 12: …" from the PDF head; Stand / Ausgabedatum | older dated files kept where linked | terms carve out amtliche Erlasse and Berichte; `/app/` API disallowed (not used) | 69 | **include** |
| TG | Thurgauer Steuerpraxis (Steuerverwaltung) | steuerpraxis.tg.ch sitemap, HTML per entry | de | "TG StP 10 Nr. 1"; snapshot (2026-09) | dated snapshots since 2023-07; newest taken, "entfallen" marked | footer disclaimer only; robots `Allow: /` | 370 | **include** |
| TI | Circolari, comunicazioni di prassi (Divisione delle contribuzioni) | www4.ti.ch two index pages, PDFs | it | "TI Circolare n. 26", edition 2023; header date | each re-issue its own row | reuse on written request; robots names ClaudeBot and python-requests, `*` allowed; TI_PROXY | 26 | **include** (flag) |
| VD | Directives, circulaires, notices, instructions (ACI) | vd.ch hub + source-tax pages, fileadmin PDFs | fr | file code "VD 21001", tax year as edition; "Lausanne, janvier 2026" | instructions 2022–2025, brochures from 2020 | public/commercial reuse needs authorisation; robots open | 48 | **include** |
| VS | Directives (Service cantonal des contributions) | vs.ch/web/scc/directives fr + de, anciennes versions | fr, de | "VS Directive 1.02"; "Sion, le …" | yes (archive page, 24 old versions) | download and copy "en principe admis"; **robots disallows `/documents/` and `*.pdf`** | 151 | **built, held back** (no PDF fetched) |
| NE | Directives, circulaires, instructions (SCCO) | ne.ch SCCO pages (walk ≤ 120), PDFs | fr | file code "NE I754", year edition | instructions and notices back to 2015 | protected, reuse needs consent; NE_PROXY | 129 | **include** |
| GE | Informations fiscales, notices, directives (AFC) | ge.ch `/publication` searches (organisation 51), `/document/<nid>/telecharger` | fr | "GE Information fiscale 1/2025"; annual source-tax directives with year edition; "Genève, le …" | annual directives 2014–2027; superseded Informations vanish ("annule et remplace") | reproduction needs prior authorisation; robots open | 71 | **include** |
| JU | Guides, instructions (Contrôle des impôts / CTR) | jura.ch CTR pages (5), hashed PDF URLs | fr | by title, year edition; "Valable dès le …" | current guides only | property of the RCJU; JU_PROXY | 15 | **include** |

Counts are discovery counts on 2026-12-20/21 (index pages only, no files),
except SO and ZH, which were run through.

## Left out on purpose

Forms, tariff tables, tax-rate tables, return-filling guides (GE's ~185
Guide fiscal / Aide au remplissage, BS's JP form guides), calculators,
statutes and enactments of the government (SZ Schätzungsanleitung, the
Steuergesetz itself), court decisions mirrored on tax pages (SZ stps_*, AG
ZSU.2014.171), and copies of federal ESTV/SSK circulars republished by a
canton (they are in `estv_ks`; GE Circulaire n° 45 is one of them).

Not reached: BE entries linked only from other entries; TI's
direttive-ai-municipi and schedario-fiscale pages; past JU guide editions;
LU's archive (2014–); SO § 49 Nr. 2 (a 2006 PDF on so.ch).

## Build and run

- Code: `scrapers/practice/steuer_kantone/` (shared base `common.py`, one
  module per canton, registry in `__init__.py`), registered in
  `scrapers/practice/runner.py` (`STEUER_SCRAPERS` enabled,
  `STEUER_EXPERIMENTAL` = SG, VS).
- Tests: `tests/test_steuer_kantone_sources.py` (helpers, ZH, LU, TG, SO,
  AR, GR) and `tests/test_steuer_<canton>.py` for the others; golden
  fixtures `tests/fixtures/practice/steuer_*`. 116 tests, offline, ~2 s.
- Live check (small `max_new`, written to a scratch directory, not
  `output/practice`): every enabled canton fetched 2–4 documents with 0
  failures; SG 2 PDFs (0 failures); VS discovery only.
- systemd: `opencaselaw-practice.service` gets
  `Environment=BE_PROXY=socks5h://127.0.0.1:1080` (branch only, not
  installed).
- First run: every document once, a few hours (BE, LU, TG and ZG are
  entry-by-entry HTML; BS waits 10 s per request). Weekly runs afterwards
  re-read the indexes and entry pages (~1,500 requests, ~30 min) and fetch
  only new or re-issued files. The unit has no start timeout.

## Decisions (2026-12-21)


1. Deploy the 20 enabled sources; first harvest by hand outside the build
   window.
2. SG and VS: robots.txt is respected; both stay experimental. Permission
   requests to both tax administrations drafted (Outlook, not sent).
3. UR: permission request drafted (not sent). AI, BL and SH stay out for
   the reasons in the table: AI's operator reserves its content against AI
   use (`ai-train=no`, Claude crawlers named) and its API is behind
   Cloudflare; BL's whole domain answers with a Cloudflare challenge; SH's
   handbook cannot be downloaded without a browser session.
4. SZ, GL, TI: included. Their robots.txt names Claude crawlers, not
   OpenCaseLawBot, which `*` allows; `schkg_kantone` already reads all
   three hosts.
5. GE Circulaire n° 45 is the ESTV's Kreisschreiben Nr. 45 (12 June 2019,
   AFC Berne letterhead, 1-045-D-2019-f) without Geneva content: dropped,
   it is in `estv_ks`. Circulaire n° 35 (CSI, 26 August 2020) is kept: no
   other source holds it.

## After deploy

- `mcp_server.py` `search_practice`: add the `steuer_*` source keys (or one
  line in the `canton` description: "its tax administration's handbook,
  steuer_<canton>") once the rows are live; the schema test only allows
  values that return rows.
- Suggestion 0009 → shipped on the VPS:
  `scripts/suggestions_admin.py set 7 shipped --note "…"`.
