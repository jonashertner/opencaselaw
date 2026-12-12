# Source: Canton Uri (`ur_gerichte`)

How the Uri court decisions are published and how `scrapers/cantonal/ur_gerichte.py` reads them.
Checked against the live portal on 2026-12-08 (one listing request and a few single-PDF requests, no rate limit or block seen).

## At a glance

| | |
|---|---|
| Publisher | Canton Uri, Obergericht and Verwaltungsgericht, on the cantonal site `www.ur.ch` |
| Platform | i-web.ch CMS (custom, no JSON API) |
| Listing | `https://www.ur.ch/rechtsprechung` |
| Content | PDF only. The listing carries a title and a date, no full text |
| Login / key | None |
| Language | German |
| Scraper | `scrapers/cantonal/ur_gerichte.py`, class `URGerichteScraper`, court code `ur_gerichte`, canton `UR` |
| Registry | `scrapers/cantonal/registry.py`, entry `UR` (platform `CUSTOM`) |

## Where decisions live

**Listing page.** `GET https://www.ur.ch/rechtsprechung?search_publikation_filter[searchText]=` (empty search text) returns every
entry in one HTML page (about 750 KB). There is no pagination and no cursor.

The entries are not in the visible HTML rows. They are a JSON string in the `data-entities` attribute of a `<table>`:

```json
{"emptyColumns": [...], "data": [ {entry}, {entry}, ... ]}
```

On 2026-12-08 `data` held 467 entries, all with `kategorieId` = `urteil`. (The scraper's module docstring still says about 1,100; the live count is lower.)

Fields of one entry (all strings):

| Field | Meaning |
|---|---|
| `name` | Title, usually `YEAR_COURT DOCKET Topic. Statute refs.` |
| `datum` | Decision date as `DD.MM.YYYY` |
| `datum-sort` | The same date as ISO `YYYY-MM-DD` (can be missing) |
| `herausgeber`, `autor`, `privatKategorie`, `kategorieId` | Publisher, author, category. `herausgeber` was empty on every entry |
| `_downloadBtn` | An HTML `<a>` snippet. Its `href` is the document link |
| `name-sort`, `*-sort`, `_datum`, `_thumbnail` | Sort keys and UI helpers, not used |

**Document link.** `_downloadBtn` holds `href="/_rte/publikation/{id}"`, for example `/_rte/publikation/7641`. The scraper prefixes
`https://www.ur.ch`. That URL is not the PDF. It redirects (HTTP 302) in three hops:

```
/_rte/publikation/7641 -> /rechtsprechung/7641 -> /_doc/61629 -> /_docn/61629/V_13_19_OG.pdf   (200, application/pdf)
```

The `requests` session follows these redirects. The stored `source_url` and `pdf_url` are both the first `/_rte/publikation/{id}` URL.

## Docket format

The docket is taken from `name` with this pattern (`RE_DOCKET`):

```
OG\s+[A-Z]\s+\d{2}\s+\d+      Obergericht: chamber letter, 2-digit year, running number
VGE?\s+\d+[/-]\d+             Verwaltungsgericht: VG or VGE, number/year or number-year
```

Examples of valid dockets: `OG V 13 19`, `OG Z 21 4`, `OG S 22 15`. The letter after `OG` is the chamber:
`V` Verwaltungsrechtliche Abteilung, `Z` Zivilrechtliche Abteilung, `S` Strafrechtliche Abteilung (the scraper passes the letter to
`chamber_rules.chamber_or`, which also reads the chamber from the PDF head).

On 2026-12-08, 403 of 467 titles matched the pattern. The mix of shapes: `OG V 99 99` (231), `OG V 99 9` (55), `OG S 99 9` (37), `OG Z 99 99` (31), `OG Z 99 9` (26),
`OG S 99 99` (22), and one with a double space (`OG  V 99 9`). Whitespace inside the docket is kept as in the title.

Titles that do not match (64 of 467) are other series such as `2015_OG SP 15 1. Haftentlassung`, `2014_OG SK 14 2 ...` and `2014_BI 14 2. ...`.
For those the scraper falls back to the text before the first `.` of `name`, cut at 60 characters, so the docket then
includes the year prefix (`2015_OG SP 15 1`). Such a docket has no neat format; check `name` itself when debugging.

`decision_id` is `ur_gerichte_` plus the docket with `/` and `\` replaced by `_` (`make_decision_id`). The id is therefore the docket as
written, so two rows with the same docket collapse into one.

## Dates

- The listing date is `datum` (`DD.MM.YYYY`), with `datum-sort` (ISO) as the fallback.
- Missing or placeholder dates exist. The portal has served `1905-01-01` for entries without a date; the scraper treats that
  date and any year before 1950 as no date (`DATE_SENTINEL`, `DATE_FLOOR_YEAR`). On 2026-12-08 the `datum-sort` values included two
  `0000-...` values, one missing value and no `1905` entry.
- When the listing has no usable date, `fetch_decision` tries, in order: the line `Obergericht, 11. Februar 2020, OG V 19 63`
  in the PDF text (`source_dates.ur_citation_line`, which only accepts a line naming the row's own docket), then `vom <date>` in the first 2,500
  characters of the PDF (German month names or `DD.MM.YYYY`). It never derives a date from the year in the docket.
- Decision years on 2026-12-08 ran from 2012 to 2026 (a few earlier or undated), about 20 to 50 per year.

## Text

PDF only. `fetch_decision` downloads the PDF and extracts text with PyMuPDF (`fitz`), falling back to `pdfplumber`.
A response of 1,000 bytes or less is not treated as a PDF. If extraction gives fewer than 50 characters (for example a scanned PDF),
the title is stored as the text, so such a row has a title and no body.

## Requests and rate limits

- No authentication, no cookies needed.
- The scraper sets `REQUEST_DELAY = 1.5` s between requests (base class default is 2.0 s), `TIMEOUT = 30` s and `MAX_ERRORS = 50`.
  The base class retries on 429, 500, 502, 503 and 504.
- No rate limit, block or captcha was seen in the light checking above. The scraper's delay is a politeness choice, not a limit published by the portal.

## Incremental runs

`discover_new` loads the whole listing every time, skips ids the state already knows (`state.is_known`), and drops entries older than `since_date`.
There is no server-side date filter, so each run costs one listing request (about 750 KB) plus one PDF request per new decision.

## What breaks it

| Symptom | Likely cause |
|---|---|
| Log line `UR: no data-entities table found` | The CMS page layout changed, or the request got an error page |
| `UR: failed to parse data-entities JSON` | The attribute is no longer plain JSON |
| Many rows with the title as text | PDFs changed to scans, or the redirect chain stopped returning a PDF |
| Many `No date for ...` warnings | `datum` and `datum-sort` are empty or placeholders and the PDF header format changed |
| Entries missing `_downloadBtn` | These are skipped silently (the entry has no document) |
