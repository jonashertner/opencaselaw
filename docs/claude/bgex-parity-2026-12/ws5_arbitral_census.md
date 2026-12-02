# Swiss arbitral tribunals: who publishes their own awards (WS5, 2 Dec 2026)

BGEx describes KantEx as "Entscheide … der Kantone und des Bundes ohne Bundesgericht,
**dazu Schiedsgerichte**" (bgex.ch/info). It names no arbitral tribunal and gives no count,
so there is nothing specific to match. This census asks the question our rule asks: which
Swiss-seated arbitral or quasi-arbitral bodies publish their decisions themselves
(memory `court-published-only`: only what the deciding body published; never an aggregator).

## Already in the corpus

| Body | Court code | Rows | Note |
|---|---|---|---|
| Schiedsgericht der SIX Swiss Exchange | `six_ser` (chamber "Schiedsgericht") | 7 of 64 | arbitral |
| Disziplinarkammer des Schweizer Sports / Schweizer Sportgericht | `ta_sst` | 121 | sports tribunal, direct scraper |
| Eidgenössische Schiedskommission für die Verwertung von Urheberrechten (ESchK) | `eschk` | 419 (1991–2026) | tariff decisions, federal |
| Tribunal arbitral des assurances (VD; KVG/UVG Schiedsgericht) | `vd_gerichte` / `vd_findinfo` (chamber TARB) | 116 | cantonal arbitral tribunal, published by the canton |
| Tribunal arbitral (NE, chamber TARB of the Tribunal cantonal) | `ne_gerichte` | 9 | cantonal arbitral tribunal |

## Census

| Body (seat) | Publishes itself? | Where | Size | Terms | Verdict |
|---|---|---|---|---|---|
| CAS/TAS (Lausanne) | Yes | jurisprudence.tas-cas.org (Angular app) | non-confidential awards since 1986; total not stated | **"CAS decisions may not be published or reproduced by third parties, without the consent of CAS, or parties involved in a decision."** (tas-cas.org/en/jurisprudence/archive, checked 2 Dec 2026) | Not without CAS's written consent. Jonas's call whether to ask. |
| WIPO Arbitration and Mediation Center, .ch/.li domain disputes (Geneva) | Yes (WIPO is the dispute-resolution provider SWITCH appoints; nic.ch points to WIPO for the decisions) | wipo.int/amc/en/domains/decisionsx/list.jsp?prefix=DCH&year=YYYY → search/text.jsp?case=DCHYYYY-NNNN | DCH 2010–2026: **268** decisions counted on 2 Dec 2026 (2010: 20 … 2025: 11, 2026: 10); 2004–2009 and DLI (.li, 11 years) listed in a format still to read | robots.txt: `Allow: /amc/en/domains/decisions/`, `decisionsx/`, `casesx/`, `search/` | **Candidate.** Decided under the .ch/.li dispute rules, which ask whether registering the name clearly infringes an IP right **under Swiss (or Liechtenstein) law** (MSchG, UWG, Art. 29 ZGB): Swiss law, self-published. Small. |
| WIPO UDRP (generic TLDs) | Yes | same tree | > 60,000 cases | robots allow | Not Swiss law in substance; out of scope. |
| FIFA Football Tribunal (DRC, PSC, Agents Chamber), Zurich | Yes, under FIFA's procedural rules | inside.fifa.com/legal → Football Tribunal | not countable without a browser (JS-rendered) | robots permissive; anonymisation only on a party's request | Association tribunal, not arbitral; applies FIFA regulations, not Swiss law. Not proposed. |
| FIFA jurisprudence database (jurisprudence.fifa.com) | **No**: republishes CAS awards and Federal Supreme Court judgments | | | | Aggregator, excluded by rule. |
| UEFA CEDB / Appeals Body (Nyon) | Operative parts only | disciplinary.uefa.com | | | No reasons published; no value as decisions. |
| Swiss Arbitration Centre (ex SCAI) | No public award collection | swissarbitration.org | | | Nothing to collect. |
| ASA | No (ASA Bulletin is published by Kluwer) | | | | Third-party publisher; excluded. |
| Cantonal Schiedsgerichte (KVG/UVG, social insurance) | Only via the cantonal court portals | e.g. ZH Verordnung LS 212.814.60 | | | Where they publish, it is on the cantonal court portals we already scrape: VD (TARB, 116) and NE (9) are in the corpus. |
| Paritätische Kommissionen, chamber-of-commerce arbitration | No | | | | Nothing published. |

## Recommendation (needs Jonas's OK: scrapers are pipeline-gated)

1. **WIPO .ch/.li decisions (DCH/DLI)**: a small direct scraper, `wipo_ch_domains`, court code
   under canton `CH`, kind "arbitral/ADR".
   * Discovery: the year lists `decisionsx/list.jsp?prefix=DCH|DLI&year=YYYY&seq_min=1&seq_max=199`
     (one request per prefix and year, ~35 requests in all), each linking `search/text.jsp?case=…`,
     which resolves to the HTML (or PDF) decision.
   * Fields: docket = WIPO case number (DCH2025-0001), date = decision date in the text,
     language DE/FR/IT/EN, parties as published (WIPO publishes them unredacted), domain name.
   * Tests: golden HTML of one year list and two decisions (one HTML, one PDF), offline.
   * Weekly run; ~300–400 decisions in total, ~15 a year. Not tunnel-dependent.
   * Counts as one additional deciding body, arbitral.
2. **CAS**: ask CAS for consent before any collection (letter to draft for Jonas if wanted).
   Without consent, no scraper.
3. Everything else: nothing self-published to collect, or excluded by rule.
