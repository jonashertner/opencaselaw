# Runbook: statute_versions.db (WS2 phase 2), December 2026

Deploy is Jonas's: every step that changes VPS state (files under `output/`,
the symlink, a unit or timer) is his to run. Nothing here touches
`statutes.db`, `decisions.db`, `publish.py` or an existing unit.

## What ships

* `search_stack/build_statute_versions_db.py`: builds the sidecar
  `statute_versions.db` from
  - every Fedlex consolidation with an Akoma Ntoso XML file, de/fr/it
    (tier `fedlex_xml`, verbatim), and
  - the Bereinigte Sammlung 1848–1947 (law as of 1 Jan 1948) from the
    Federal Archives' open data, de/fr/it (tier `bs_1948`, OCR, flagged).
* `mcp_server.py` (read side, optional DB; absent DB = old behaviour):
  - `get_law(as_of=)`: when the Fedlex consolidation that applied on the
    date has no file, the BS text tied to exactly that consolidation is
    served with `text_source: bar_bs_1948_ocr`, `ocr: true`,
    `verbatim_quotation: not_guaranteed` and the BAR file, volume and pages.
    Before, these requests returned "no machine-readable text".
  - `get_article_history`: new `versions` key (every text the article had,
    per Fedlex work, change dated to an interval) and `statute_version`
    timeline entries.
* `scripts/ws2_counts.py`, `scripts/ws2_spot_check_versions.py`.

## Sizing (measured on the Mac, full build of 2 Dec 2026)

| item | measured |
|---|---|
| XML download (36,927 files, 4 workers) | about 10 min |
| XML cache (gzip) + listing.json | 754 MB + 27 MB |
| BAR BS 7z / extracted | 88 MB / 214 MB |
| build from cache | 3 min, 580 MB peak memory |
| statute_versions.db | 909 MB (about 1.8 GB during a swap: .tmp + .prev) |

Everything goes on the data volume (192 GB free on 2 Dec): about 2.7 GB at
peak. Root (18 GB free) gets nothing but the symlink. Details:
`docs/claude/bgex-parity-2026-12/ws2_phase2_versions.md`.

## Inputs on the VPS

1. BAR open data, BS part only (88 MB of 7z, three files):
   `FedLex_de_BS_1848-1947.7z`, `FedLex_fr_RS_1848-1947.7z`,
   `FedLex_it_CS_1848-1947.7z` from the opendata.swiss dataset
   `official-compilation-of-federal-legislation-bs-as-1947-2018`
   (`https://sfa-laboratory.ch/bar-ogd/bar-08/FedLex_{de_BS,fr_RS,it_CS}_1848-1947.7z`).
   BAR publishes no SHA256SUMS (that URL is 404); the hashes of the files
   used on 2 Dec 2026 are:
   `d155a4fa5594cf70720a1533fdb5644519b7e9761181467b05d5ad8196445f77` de_BS,
   `ccafc5865777809c6787c677341f78bdeb0632061657ff6db33a8bdd429c7fea` fr_RS,
   `3fbe173bf4ef11c1a66b60c52bf2e62cb266fd92735628f11b08b521ffdeecba` it_CS.
   The VPS has no 7z; on 2 Dec the three extracted directories were copied
   from the Mac instead (the archives sit in `ws2/bar_ogd_raw/`). Extract into
   `/mnt/HC_Volume_104655575/ws2/bar_ogd/` (the builder finds files by name,
   any depth).
2. XML cache: `/mnt/HC_Volume_104655575/ws2/statute_versions_cache/`
   (listing.json + gzip XML; never re-fetched, a dated consolidation does
   not change). It can be seeded from the Mac's cache with rsync to save the
   first download.

## Build (not during `opencaselaw-publish`)

```bash
systemctl is-active opencaselaw-publish.service   # must not be active/activating
cd /opt/caselaw/repo
/usr/bin/python3 -m search_stack.build_statute_versions_db \
  --output /mnt/HC_Volume_104655575/output/statute_versions.db \
  --cache-dir /mnt/HC_Volume_104655575/ws2/statute_versions_cache \
  --bs-dir /mnt/HC_Volume_104655575/ws2/bar_ogd --workers 4
```

Write to the volume path, never to `output/statute_versions.db`: `output/`
is on root and its DBs are symlinks, and `os.replace` onto a symlink would
put the file on root. The build writes `<output>.tmp`, keeps `<output>.prev`
and refuses to shrink by more than 2 % (pass `--allow-shrink` only when the
drop is understood).

One-time (Jonas):

```bash
ln -s /mnt/HC_Volume_104655575/output/statute_versions.db /opt/caselaw/repo/output/statute_versions.db
```

The workers open it `mode=ro&immutable=1` per request, so a swap is
picked up by the next request; no restart is needed for the DB. The code
change needs the usual ff-merge + worker restart.

## Refresh

Fedlex adds new XML editions continuously. A monthly run after
`opencaselaw-fedlex.timer` (first Saturday 04:05) fetches only the new files.
Adding a timer is a unit change: proposed here, not installed.

## Checks after deploy

```bash
export SWISS_CASELAW_DIR=/opt/caselaw/repo/output
/usr/bin/python3 scripts/ws2_counts.py --versions-db output/statute_versions.db --out /tmp/ws2_counts.json
curl -s 'https://mcp.opencaselaw.ch/api/laws/ZGB?article=41&as_of=1950-06-01' | jq '.text_source, .ocr, .bs_source.file'
# expect "bar_bs_1948_ocr", true, "BS_1947_06_1.xml"
curl -s 'https://mcp.opencaselaw.ch/api/laws/ZGB?article=41&as_of=2015-06-01' | jq '.text_source'
# expect "fedlex_pdf" or "fedlex_xml" (unchanged path)
```

Then `make smoke` and `scripts/tool_surface_check.py`.

## Rollback

Remove the symlink (the read side then behaves exactly as before), or
`os.replace` the `.prev` file back.

## Deployed 2 Dec 2026 (20:15–20:21 UTC)

Built on the VPS with `/usr/bin/python3` (no `.venv` there) as transient
unit `ocl-ws2-build` (6 min, 909 MB): 43,985 editions, 1,609,914 articles,
same counts as the Mac build. Symlink created. Live: ZGB 41 as of
1950-06-01 → `bar_bs_1948_ocr`, `ocr: true`, `BS_1947_06_1.xml`; as of
2015-06-01 → `fedlex_pdf` (unchanged). `ws2_counts_vps.json` holds the VPS
count. A query of that build found Art. 1 of 1,593 French BS acts stored
as "icle premier" (parse_root strips "Art" from "Article premier") and 47
Italian ones as "l"; fixed in f9c1e91e and the DB rebuilt with it (see
below).
