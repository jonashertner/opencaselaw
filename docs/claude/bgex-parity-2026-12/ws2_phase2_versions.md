# WS2 Phase 2: statute_versions.db (2 Dec 2026)

Builder: `search_stack/build_statute_versions_db.py`. Read side: `mcp_server.py`
(`get_law(as_of=)` fallback, `get_article_history.versions`). Counts:
`ws2_counts.json` (from `scripts/ws2_counts.py`). Spot check:
`ws2_spot_check_versions.json` (from `scripts/ws2_spot_check_versions.py`,
seed 20261202). Runbook: `runbooks/statute_versions_2026-12.md`.

## What is in it (full build on the Mac, 2 Dec 2026)

| tier | source | de | fr | it | text |
|---|---|---|---|---|---|
| `fedlex_xml` | every Fedlex consolidation with an Akoma Ntoso XML file | 12,307 | 12,316 | 12,304 | verbatim |
| `bs_1948` | Bereinigte Sammlung 1848–1947 (law as of 1 Jan 1948), BAR open data | 2,352 | 2,353 | 2,353 | OCR, flagged |

* 7,939 acts have at least one dated German text; 2,155 of them have two or more.
* Fedlex lists 56,634 dated consolidations; those with no file are kept as dates
  (`consolidation_dates`) so the read side knows how long each text applied,
  but they are not counted as texts.
* Every one of the 36,927 XML editions is tied to its Fedlex work. 2,027 of
  the 2,352 German BS acts are tied to a Fedlex work (date of the act plus
  title, see below); the rest are stored under their BAR file name. A tied BS
  text stands for the Fedlex consolidation that applied on 1 Jan 1948 and is
  served only for dates inside that consolidation's window.
* 2,130 of 7,058 BS files have no article structure (single-clause
  Bundesbeschlüsse, treaties printed as running text); their whole OCR text
  is kept (`editions.body_text_id`) and served as `edition_text`.

### Big four

| act | earliest dated text | earliest verbatim (XML) | XML editions | Fedlex dated consolidations |
|---|---|---|---|---|
| ZGB | 1 Jan 1948 (BS, OCR) | 2011-01-01 | 12 | 71 |
| OR | 1 Jan 1948 (BS, OCR) | 2021-01-01 | 15 | 102 |
| SchKG | 1 Jan 1948 (BS, OCR) | 2019-01-01 | 7 | 76 |
| StGB | 1 Jan 1948 (BS, OCR) | 2020-02-01 | 20 | 121 |

BGEx claims these four "since 1947". The Bereinigte Sammlung puts us at
1 Jan 1948 for all four. The editions between 1948 and the first XML edition,
and anything before 1948, are Phase 5 (reconstruction from the AS chain).

### Not ingested (on purpose)

Fedlex editions 2000–2020 that exist only as PDF or Word (about 17,000 German).
`get_law(as_of=)` already serves them live per request (PDF excerpt by
font-verified header, flagged `not_guaranteed`; Word best effort). Storing
them would add a third, non-verbatim tier; it is left for a decision on
whether a PDF-split text belongs in the counted versions.

## Join of BS acts to Fedlex works

A BS act is tied to a Fedlex work only when the work's `dateDocument` equals
the act's date, the work was in force on 1 Jan 1948, and at least half of the
BS title's words occur in the Fedlex title (spaces removed, because the OCR
splits words: "BUNDE SVERFAS SUNG"); with several candidates the best must
lead by 0.2. Treaties printed twice in the BS (full text in one volume, a
title-only reference in another) give one work two files: the longer body
keeps the tie if it is at least twice the other, otherwise neither does.
25 random ties were read title against title: 25 correct.

Many tied works carry no SR number on Fedlex (repealed before the SR
existed); they are reachable by work, not by `get_law(sr)`.

## OCR defects handled

* **Numbering restarts** (ZGB Schlusstitel, OR Schluss- und
  Übergangsbestimmungen) would let Schlusstitel Art. 1 shadow Art. 1: articles
  after a restart get section `restart_<k>`; the main body keeps `''`. A
  restart is a drop to Art. 1–3 after Art. 10 or later that the next article
  continues (or that ends the file). The first version, without the
  continuation test, cut the OR main body at "Art. 2l8ter" (OCR for 218ter)
  and filed Art. 219–1157 as a restart block; found by reading OR Art. 336.
* **Misread digits in article numbers:** a letter l/I/O touching a digit is
  read as 1/0 ("2l8ter" -> "218ter"); numbers only, never text.
* **A misread that duplicates a neighbour** ("Art. 64, 66, 66, 67" in the OR,
  where the first 66 is Art. 65): renumbered only when it fills exactly the
  gap and the two numbers differ in one digit (5 articles in the German BS);
  the OCR number is kept in the build. A gap without a duplicate (a repealed
  article left out) is never touched.
* **Remaining duplicates** (89 keys in the German BS: annexes and several acts
  in one file, or OCR noise such as SchKG "318, 317, 317, 317"): the history
  withholds an OCR article whose number is ambiguous in its edition
  (`withheld_ocr_ambiguous_number`), and `get_law` shows all candidates with a
  note.
* **Merged articles:** the conversion ran one article into the next in 15 of
  33,678 German BS articles ("... im Tagebuch abgegeben werden. Art. 965 1
  Grundbuchliche ..."). They are split at the inline header (sentence end,
  Art. K with K one to three above, then a paragraph number or a capital); a
  citation such as "von Art. 16 OG" is not a header.

## Spot check (`ws2_spot_check_versions.json`, seed 20261202, final build)

* **Fedlex XML, 25 random (edition, article) pairs across de/fr/it:** the stored
  text occurs letter for letter in Fedlex's HTML rendition of the same
  edition in 25 of 25. (One early run flagged one: the checker had stripped
  `2<sup>e</sup>`; fixed in the checker, not the data.)
* **BS 1948, 25 random tied articles against the same article's earliest XML
  edition:** median similarity 0.848; 12 of 25 at 0.9 or more. All 13 below
  were read: 11 are later amendments (SchKG 1994 revision, GmbH law 2008,
  lease law 1990, precious-metals ordinance, Military Criminal Code, the
  Liechtenstein customs treaty, insurance-contract law with Abs. 1 repealed),
  one is a treaty whose BS article includes the signature clause that Fedlex
  sets apart, and one a reworded SchKG article. None is a misaligned article.
  An earlier sample of 25 (before the numbering fixes) found OR "Art. 66"
  carrying Art. 65's text, which led to the duplicate repair above; OR Art. 66
  now holds its own text.
* Page numbers of the BS (`first_page`, `last_page`) are as the BAR file gives
  them and are not checked against the printed volumes yet; WS1's ADS reader
  can read them off the BS volume PDFs if needed.

## Read side

* `get_law(as_of=D)`: unchanged when Fedlex has a file for the edition that
  applied on D. When it has none and the sidecar holds the BS text tied to that
  edition, the answer is the BS text with `text_source: bar_bs_1948_ocr`,
  `ocr: true`, `verbatim_quotation: not_guaranteed`, `ocr_note`, and the BAR
  file, volume and pages (`bs_source`; no citation string is assembled).
  Example: ZGB Art. 41 as of 1950-06-01 (edition 1947-01-01, no Fedlex file)
  now returns the 1948 text instead of an error.
* `get_article_history`: `versions` lists each text the article had per Fedlex
  work; a change is dated to (`changed_after`, `first_seen_in_edition`]
  because file-less editions may lie between; `source_change` marks the step
  from OCR to verbatim, which is not an amendment; `applies_until_before` is
  the next Fedlex dated consolidation. Largest payload on the trial build:
  26 KB (ZGB Art. 89a); median 1.5 KB.

## Sizing

| item | size / time (Mac) |
|---|---|
| Fedlex listing (SPARQL, 5 queries) | 27 MB JSON, under 1 min |
| XML download, 36,927 files, 4 workers | about 10 min, 754 MB gzip cache |
| BAR BS 7z (de/fr/it) | 88 MB, 214 MB extracted |
| build from cache | 3 min, peak memory 580 MB |
| `statute_versions.db` | 909 MB |

On the VPS everything goes on the data volume: cache plus DB about 1.7 GB,
about 2.7 GB at the moment of a swap (`.tmp` beside `.prev`).
