# WS4 — Literature: source census (2 Dec 2026)

Target: more works than BGEx's LiterEx (71,185 "Werke aus freien
Bibliothekskatalogen und Publikationsservern", oldest from 1507), counted
like-for-like: one work per DOI / ISBN / normalised title + year across
sources, with full text, open-access link and catalogue-only reported apart.
Counts: `ws4_counts.json` (script `scripts/scholarship_ws4_counts.py`).

Every number below was probed live on 2 Dec 2026 (OAI `completeListSize`,
SRU `numberOfRecords`, or a full walk).

## Added in this branch

| Key | Source | Endpoint | Law selection | Records | Access |
|---|---|---|---|---|---|
| `helveticat_law` | Helveticat, Swiss National Library | Alma SRU `nb-helveticat.alma.exlibrisgroup.com/view/sru/41SNL_51_INST` | Dewey 340 (the NB/DNB subject group "Recht"), full Dewey 341–349, UDC 34 | 37,346 (37,345 harvested; one record Alma cannot serve) | catalogue only (an 856 online copy, e.g. e-Helvetica, counts as OA link) |
| `swisscovery_law` | swisscovery, SLSP network catalogue | Alma SRU `swisscovery.slsp.ch/view/sru/41SLSP_NETWORK` | same classes, country of publication Switzerland | 103,221 (103,219 harvested) | catalogue only |
| `erara_law` | e-rara, Swiss prints set `ch` | OAI `www.e-rara.ch/oai`, set `ch` (47,956 records, 1470s–20th c.) | two-tier vocabulary (`law_vocab.py`): Latin faculty terms anywhere, the broad vocabulary in main titles only | 5,577 | free facsimile (PDM 1.0) |
| `lory_unilu_law` | LORY, University of Lucerne, Faculty of Law | OAI `zenodo.org/oai2d`, set `user-lory_unilu_rf` | the faculty's own community | 305 | per record |
| `fernuni_law` | UniDistance Suisse via SONAR | OAI `sonar.rero.ch/oai2d`, set `fernuni` | UDC 34 | 39 | per record |

Licences: Helveticat metadata may be used without restriction under the NB
open-data policy (attribution recommended, not required). **SLSP states no
licence for swisscovery catalogue metadata** (checked 2 Dec 2026): the
records carry `catalogue-metadata-no-stated-licence`; ask SLSP before they
are served publicly. e-rara early prints are public domain (`PDM 1.0` in
`dc:rights`, kept per record).

## Checked and not added

| Candidate | Finding (2 Dec 2026) | Next step |
|---|---|---|
| SERVAL (UNIL) | `serval.unil.ch` answers 410 Gone: replaced by IRIS (`iris.unil.ch`). IRIS's `/server/oai/request` sits behind an F5 bot challenge (TSPD JavaScript page) for every client we tried | Ask UNIL library to open OAI-PMH for harvesters. UNIL law books are already in swisscovery |
| RERO DOC | Retired ("RERO DOC passe le relais"); content moved to SONAR. SONAR set `rero` holds 0 records; `unifr` and `usi` were already harvested | none |
| BFH ARBOR | EPrints; `/cgi/oai2` and `/server/oai/request` return the web-firewall page | Ask BFH library |
| SUPSI (ARIS) | DSpace-CRIS; `/server/oai/request` and `/oai/request` return the Angular app, no OAI | Ask SUPSI |
| HSLU | In LORY (`user-lory_hslu`, 3,749 records): business, social work, engineering; no law classification | Law-vocabulary filter gave mostly social-work titles; not added |
| HES-SO ArODES | `arodes.hes-so.ch/oai2d` works, 17,749 records; no law classification; vocabulary hits 593/14,029 with low precision (nursing, information science) | Title-only filter could recover the business-law titles (HEG); follow-up |
| SONAR `hesso`, `csal`, `hegge` | 5,923 / 861 / 0 records; law-vocabulary hits mostly nursing and information science (hesso), mixed (csal) | not added |
| OST (ORIX) | `orix.ost.ch/server/oai/request` works, 10,217 records (DSpace-CRIS); a few dozen law titles among engineering and computing | follow-up with a title-only filter |
| e-Helvetica OAI | `www.e-helvetica.nb.admin.ch/oai/edoc` now serves the React app | e-Helvetica copies reach us as 856 links in Helveticat records |
| e-periodica, further law journals | ddc:340 is complete (3,041 records = what we serve). See the next section | — |

## e-periodica

The OAI set `ddc:340` returned 3,041 records on a full walk, the same as
the served `e_periodica_law` shard: twelve journals (ZSR 1,127; stv-001
505; sak-001/002/003 739; kbu-001/002 435; stm-001/002/003 172; sta-001 61;
bsk-001 2). The political-science and public-administration sets add
3,098 + 857 law-filtered records.

The website's journal list (`/journals`, 1,103 journals, each with its DDC
classes) puts 18 journals in class 340. Twelve are in OAI and harvested; ZSR
(Halbband II only) is the one law review on e-periodica — no SJZ, ZBJV, ZBl,
AJP. Six 340 journals have **no OAI records** (`noRecordsMatch` for the
journal set and absent from ddc:340; `GetRecord` answers `idDoesNotExist`):

| Code | Title | Years | Volumes |
|---|---|---|---|
| gdv-001 / gdv-002 | Gesetze, Dekrete und Verordnungen des Kantons Bern / Bernische amtliche Gesetzessammlung | 1805–2004 | 174 + 11 |
| gdf-001 / gdf-002 | Bulletin des lois … du canton de Berne / Recueil officiel des lois bernoises | 1831–2004 | 163 + 11 |
| bsk-002 / bsk-003 | Bernischer Staatskalender | 1838–2017 | 120 + 44 |

`bsk-001` (Regimentsbuch, 106 volumes) exports 1708 only. The gazettes are
primary legislation, not literature: they belong to the historical-statute
work (WS2/WS3), reachable per volume at
`/download/<code>:<year>:<vol>/ocr-fulltext` (Fraktur OCR, noisy).

Not law-classed but with legal content and an OAI set each (follow-up
candidates for this corpus): `zes-001..004` Der Armenpfleger / Zeitschrift für
öffentliche Fürsorge / ZESO (1903–2026, 4,822 records, includes welfare
decisions); `skb-001..008` Bernese administration and court reports
(1814–2004, 2,923); `fri-001` Der Friede (arbitration movement, 2,114). The
320 and 350 classes hold no journal outside our two filtered harvests.

## Precision of the vocabulary filters

e-rara, final rule (two tiers; the broad vocabulary only in main titles,
i.e. before the first " : "; bare *iudicium* dropped, it means "opinion" as
often as "court"): 5,577 of the 47,956 Swiss prints. A random sample of 50 from the final shard (seed 100): 50 legal
works — law-faculty disputations, Corpus iuris and Alciato editions, Bernese
and Zurich mandates and ordinances (Weinordnung, Zehnd-Ordnung,
Widertäuffer-Ordnung), cantonal codes (Solothurn Civilgesetzbuch 1891,
Aargau Prozess-Ordnung 1852), Erb-Recht of the Rhine valley 1698.

How it got there, all on the same walk: a single-tier vocabulary ran at
~70% (names such as Albrecht and Loys, the Jura mountains, "ex decreto" in
every Basel disputation); two tiers with the broad vocabulary over full
titles ran at 72% on the whole set (36/50, seed 99): subtitles of funeral
sermons name the deceased's court office, the Topographischer Atlas sheets
are drawn "nach dem Bundesgesetze vom 18. Dezember 1868", "Bildungsgesetze
der französischen Sprache". Restricting the broad tier to main titles
removed 7 of those 14 and 2 of the 36 legal works (an 1861 dissertation
on obligations, the 1888 customs tariff); the 50 then drawn afresh were all
legal. The spot check then turned up one more (Melanchthon's *iudicium* in an
Oecolampadius print), hence the *iudicium* rule. Tests:
`tests/test_scholarship_law_vocab.py`.
