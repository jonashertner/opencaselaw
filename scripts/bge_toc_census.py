#!/usr/bin/env python3
"""Census of the BGE collection as the publishers list it, volume by volume.

Two sources, each the publisher's own listing of what a volume contains:

* Volumes 80-current (1954-): the Federal Supreme Court's own BGE collection,
  the CLIR volume listings on search.bger.ch (``index_atf.php?year=<band>&volume=<I..V>``).
  Volume I lists its Ia/Ib parts (to 1994) as IA/IB.
* Volumes 1-79 (1875-1953): the index pages of "Das Fallrecht" (DFR, Uni Bern,
  servat.unibe.ch/dfr/dfr_bge00..07.html), the source of our historical BGE and of BGEx's.

The output is one JSON file: for every volume part the sorted list of first pages.
``scripts/bgex_parity_ws5_counts.py`` compares it with the corpus.

Read-only, one request every ``--delay`` seconds. search.bger.ch answers the Mac (the
tunnel's exit) directly; from a datacenter address it may serve an Incapsula challenge,
which this script reports as an error instead of parsing it as an empty volume.

Usage:
    python scripts/bge_toc_census.py --out docs/claude/bgex-parity-2026-12/bge_toc.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
CLIR_START = "https://search.bger.ch/ext/eurospider/live/de/php/clir/http/index_atf.php?lang=de"
CLIR_VOLUME = (
    "https://search.bger.ch/ext/eurospider/live/de/php/clir/http/index_atf.php"
    "?year={band}&volume={part}&lang=de&zoom=&system=clir"
)
DFR_INDEX = "https://servat.unibe.ch/dfr/dfr_bge{i:02d}.html"

# atf://116-IA-102:de in the listing's links
CLIR_REF_RE = re.compile(r"atf%3A%2F%2F(\d+)-(IA|IB|I|II|III|IV|V)-(\d+)%3A")
# DFR codes: c{section}{volume:03d}{page}; pages from 1000 on carry a letter (A=10..J=19)
DFR_CODE_RE = re.compile(r"c([1-5])(\d{3})([A-J]\d{2}|\d{3,})\.(?:html|pdf)")
DFR_SECTION = {"1": "I", "2": "II", "3": "III", "4": "IV", "5": "V"}


def decode_dfr_page(code: str) -> int:
    if code[:1].isalpha():
        return (ord(code[0]) - ord("A") + 10) * 100 + int(code[1:])
    return int(code)


def parse_clir_listing(html: str) -> dict[str, list[int]]:
    """{part: sorted first pages} from one CLIR volume listing.

    A volume part that does not exist (part V before volume 96: social-insurance rulings
    entered the BGE in 1970) answers with the collection's start page, the year/part
    selector without a listing: that is an empty part, not an error."""
    if "<ol" not in html:
        if "index_atf.php?year=" in html or "Jahre 2020 - " in html:
            return {}
        raise ValueError("no <ol> listing in the response (challenge page?)")
    parts: dict[str, set[int]] = {}
    for _vol, part, page in CLIR_REF_RE.findall(html):
        parts.setdefault(part, set()).add(int(page))
    return {p: sorted(v) for p, v in parts.items()}


def parse_dfr_index(html: str) -> dict[tuple[int, str], list[int]]:
    """{(volume, part): sorted first pages} from one DFR index page (volumes 1-79 only)."""
    out: dict[tuple[int, str], set[int]] = {}
    for sect, vol, page in DFR_CODE_RE.findall(html):
        v = int(vol)
        if 1 <= v <= 79:
            out.setdefault((v, DFR_SECTION[sect]), set()).add(decode_dfr_page(page))
    return {k: sorted(v) for k, v in out.items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--first-band", type=int, default=80)
    ap.add_argument("--last-band", type=int, default=dt.date.today().year - 1874)
    ap.add_argument("--delay", type=float, default=3.0)
    ap.add_argument("--skip-clir", action="store_true")
    ap.add_argument("--skip-dfr", action="store_true")
    args = ap.parse_args(argv)

    s = requests.Session()
    s.headers["User-Agent"] = UA
    volumes: dict[str, dict] = {}
    errors: list[str] = []
    empty: list[str] = []

    if not args.skip_dfr:
        for i in range(8):
            url = DFR_INDEX.format(i=i)
            r = s.get(url, timeout=60)
            r.raise_for_status()
            for (v, part), pages in parse_dfr_index(r.content.decode("latin-1")).items():
                volumes.setdefault(str(v), {"source": "dfr", "parts": {}})["parts"][part] = pages
            time.sleep(args.delay)

    if not args.skip_clir:
        s.get(CLIR_START, timeout=60)
        for band in range(args.first_band, args.last_band + 1):
            entry = {"source": "clir", "parts": {}}
            for part in ("I", "II", "III", "IV", "V"):
                url = CLIR_VOLUME.format(band=band, part=part)
                for attempt in range(3):
                    try:
                        r = s.get(url, timeout=60)
                        r.raise_for_status()
                        parts = parse_clir_listing(r.text)
                        if not parts:
                            empty.append(f"{band} {part}")
                        entry["parts"].update(parts)
                        break
                    except Exception as e:  # noqa: BLE001
                        if attempt == 2:
                            errors.append(f"{band} {part}: {e}")
                        time.sleep(args.delay * 5)
                time.sleep(args.delay)
            volumes[str(band)] = entry
            n = sum(len(p) for p in entry["parts"].values())
            print(f"band {band}: {n} listed", file=sys.stderr)

    out = {
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {"clir": CLIR_VOLUME, "dfr": DFR_INDEX},
        "errors": errors,
        "empty_parts": empty,
        "volumes": dict(sorted(volumes.items(), key=lambda kv: int(kv[0]))),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    tmp.replace(args.out)
    total = sum(len(p) for v in volumes.values() for p in v["parts"].values())
    print(f"{total} rulings listed in {len(volumes)} volumes; {len(errors)} errors", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
