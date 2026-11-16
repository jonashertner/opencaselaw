#!/usr/bin/env python3
"""One-off (and resumable) snapshot of the parlament.ch OData service.

Writes one gzip'd NDJSON file per (entity, language) under ``--out`` plus a
``manifest.json`` with row counts, the server's ``$count`` at fetch time,
sha256 of every file and the UTC download timestamps (the Parlamentsdienste
terms require the download date to stay visible wherever the data is shown).

Politeness: one request at a time, ``--delay`` seconds between requests
(default 1.0), an identifying User-Agent, exponential backoff on errors.
``$top`` is capped at 1,000 by the server and deep ``$skip`` errors, so
every entity is keyset-paged on its key, ordered by the same key.

The data is NOT CC0: all rights remain with the Parlamentsdienste der
Bundesversammlung. Never copy the snapshot into the Parquet export, the
HuggingFace mirror or any pack.

    python scripts/curia_vista_snapshot.py --out /data/curia_vista/snapshot-2026-11-16
    python scripts/curia_vista_snapshot.py --out DIR --only Transcript  # resume / subset
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = "https://ws.parlament.ch/odata.svc"
USER_AGENT = "OpenCaseLaw-research/1.0 (+https://opencaselaw.ch; open legal research corpus)"
PAGE = 1000

log = logging.getLogger("curia_vista_snapshot")

# (entity, languages, key spec, $select or None)
# Key spec: list of (field, kind) with kind in {"int64", "int", "guid"}.
# Transcript text is identical in every language row (the speaker's own
# language, see LanguageOfText), so only the DE rows are fetched; labels
# (council, canton, group names) in FR/IT come from Meeting/Session rows.
# Business.Proceedings is Parlamentsdienste/Keystone-SDA narrative and is
# never fetched.
_BUSINESS_FIELDS = (
    "ID,Language,BusinessShortNumber,BusinessType,BusinessTypeName,"
    "BusinessTypeAbbreviation,Title,Description,InitialSituation,DraftText,"
    "SubmittedText,ReasonText,DocumentationText,MotionText,"
    "FederalCouncilResponseText,FederalCouncilProposal,FederalCouncilProposalText,"
    "FederalCouncilProposalDate,SubmittedBy,BusinessStatus,BusinessStatusText,"
    "BusinessStatusDate,ResponsibleDepartment,ResponsibleDepartmentName,"
    "ResponsibleDepartmentAbbreviation,IsLeadingDepartment,Tags,Category,Modified,"
    "SubmissionDate,SubmissionCouncil,SubmissionCouncilName,"
    "SubmissionCouncilAbbreviation,SubmissionSession,SubmissionLegislativePeriod,"
    "FirstCouncil1,FirstCouncil1Name,FirstCouncil1Abbreviation,FirstCouncil2,"
    "FirstCouncil2Name,FirstCouncil2Abbreviation,TagNames"
)
_TRANSCRIPT_FIELDS = (
    "ID,Language,IdSubject,VoteId,PersonNumber,Type,Text,MeetingCouncilAbbreviation,"
    "MeetingDate,MeetingVerbalixOid,IdSession,SpeakerFirstName,SpeakerLastName,"
    "SpeakerFullName,SpeakerFunction,CouncilId,CouncilName,CantonId,CantonName,"
    "CantonAbbreviation,ParlGroupName,ParlGroupAbbreviation,SortOrder,Start,End,"
    "Function,DisplaySpeaker,LanguageOfText,Modified,VoteBusinessNumber,"
    "VoteBusinessShortNumber,VoteBusinessTitle"
)

ENTITIES = [
    ("Session", ("DE", "FR", "IT"), [("ID", "int")], None),
    ("Meeting", ("DE", "FR", "IT"), [("ID", "int64")], None),
    ("BusinessType", ("DE", "FR", "IT"), [("ID", "int")], None),
    ("Subject", ("DE",), [("ID", "int64")], None),
    ("SubjectBusiness", ("DE",), [("IdSubject", "int64"), ("BusinessNumber", "int")], None),
    ("Publication", ("DE", "FR", "IT"), [("ID", "guid")], None),
    ("Objective", ("DE", "FR", "IT"), [("ID", "guid")], None),
    ("RelatedBusiness", ("DE",), [("ID", "guid")], None),
    ("Business", ("DE", "FR", "IT"), [("ID", "int")], _BUSINESS_FIELDS),
    ("Transcript", ("DE",), [("ID", "int64")], _TRANSCRIPT_FIELDS),
]


def _literal(value, kind: str) -> str:
    if kind == "int64":
        return f"{int(value)}L"
    if kind == "int":
        return str(int(value))
    if kind == "guid":
        return f"guid'{value}'"
    raise ValueError(kind)


def _keyset_filter(lang: str, keys, last, extra: str | None = None) -> str:
    base = f"Language eq '{lang}'" + (f" and {extra}" if extra else "")
    if last is None:
        return base
    if len(keys) == 1:
        (field, kind), = keys
        return f"{base} and {field} gt {_literal(last[0], kind)}"
    (f1, k1), (f2, k2) = keys
    a, b = last
    return (f"{base} and ({f1} gt {_literal(a, k1)} or "
            f"({f1} eq {_literal(a, k1)} and {f2} gt {_literal(b, k2)}))")


def _get(url: str, *, retries: int = 6, accept_json: bool = True) -> bytes:
    # The F5 in front of the service rejects "Accept: application/json" on
    # $count (text/plain) with an HTML "Request Rejected" page and HTTP 200,
    # so the header is sent only for entity reads and every body is checked.
    delay = 5.0
    headers = {"User-Agent": USER_AGENT}
    if accept_json:
        headers["Accept"] = "application/json"
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                body = r.read()
            if body.lstrip().startswith(b"<html"):
                raise ConnectionError("WAF rejected request: " + body[:200].decode("utf-8", "replace"))
            return body
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            code = getattr(e, "code", None)
            if code is not None and 400 <= code < 500 and code not in (408, 429):
                raise
            log.warning("GET failed (%s), retry %d in %.0fs", e, attempt + 1, delay)
            time.sleep(delay)
            delay = min(delay * 2, 300)
    raise RuntimeError(f"giving up on {url}")


def _rows(payload: bytes) -> list[dict]:
    d = json.loads(payload)["d"]
    rows = d if isinstance(d, list) else d.get("results", [])
    for r in rows:
        r.pop("__metadata", None)
        for k in [k for k, v in r.items() if isinstance(v, dict) and "__deferred" in v]:
            r.pop(k)
    return rows


def count(entity: str, lang: str, extra: str | None = None) -> int:
    flt = f"Language eq '{lang}'" + (f" and {extra}" if extra else "")
    q = urllib.parse.urlencode({"$filter": flt}, quote_via=urllib.parse.quote)
    return int(_get(f"{BASE}/{entity}/$count?{q}", accept_json=False).decode().strip())


def fetch_entity(out: Path, entity: str, lang: str, keys, select, delay: float) -> dict:
    data_path = out / f"{entity}.{lang}.ndjson.gz"
    state_path = out / f"{entity}.{lang}.state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if state.get("done"):
        log.info("%s %s already complete (%d rows)", entity, lang, state["rows"])
        return state
    expected = count(entity, lang)
    last = state.get("last")
    n = state.get("rows", 0)
    started = state.get("started") or datetime.now(timezone.utc).isoformat(timespec="seconds")
    if last is None and data_path.exists():
        data_path.unlink()  # never append to a file whose cursor was lost
    orderby = ",".join(f for f, _ in keys)
    with gzip.open(data_path, "at", encoding="utf-8") as fh:
        while True:
            params = {"$filter": _keyset_filter(lang, keys, last), "$orderby": orderby,
                      "$top": str(PAGE), "$format": "json"}
            if select:
                params["$select"] = select
            url = f"{BASE}/{entity}?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
            rows = _rows(_get(url))
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
            n += len(rows)
            if rows:
                last = [rows[-1][f] for f, _ in keys]
            fh.flush()
            state = {"rows": n, "last": last, "expected": expected, "started": started}
            state_path.write_text(json.dumps(state))
            log.info("%s %s %d/%d", entity, lang, n, expected)
            if len(rows) < PAGE:
                break
            time.sleep(delay)
    state.update(done=True, finished=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    state_path.write_text(json.dumps(state))
    if n != expected:
        log.warning("%s %s: fetched %d rows, server $count said %d", entity, lang, n, expected)
    return state


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# Delta: rows Modified since the previous snapshot, merged by key and
# hash-checked (Modified is mass-retouched: a 1999 row can be re-stamped
# without any change, so "changed" counts only rows whose content differs).
# --------------------------------------------------------------------------

def _key(row: dict, keys) -> tuple:
    return tuple(str(row[f]) for f, _ in keys)


def _content(row: dict) -> str:
    return json.dumps({k: v for k, v in row.items() if k != "Modified"},
                      ensure_ascii=False, sort_keys=True)


def _iter_query(entity, lang, keys, select, extra, delay):
    last = None
    orderby = ",".join(f for f, _ in keys)
    while True:
        params = {"$filter": _keyset_filter(lang, keys, last, extra), "$orderby": orderby,
                  "$top": str(PAGE), "$format": "json"}
        if select:
            params["$select"] = select
        url = f"{BASE}/{entity}?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        rows = _rows(_get(url))
        yield from rows
        if len(rows) < PAGE:
            return
        last = [rows[-1][f] for f, _ in keys]
        time.sleep(delay)


def delta(prev: Path, out: Path, since: str, delay: float, only=None) -> dict:
    """Write a full merged snapshot to ``out`` = ``prev`` + rows Modified > since."""
    out.mkdir(parents=True, exist_ok=True)
    pm = json.loads((prev / "manifest.json").read_text())
    manifest = {"source": pm.get("source", BASE), "licence": pm.get("licence"),
                "previous": str(prev), "since": since, "files": {}, "delta": {}}
    extra = f"Modified gt datetime'{since}'"
    for entity, langs, keys, select in ENTITIES:
        if only and entity not in only:
            continue
        for lang in langs:
            started = datetime.now(timezone.utc).isoformat(timespec="seconds")
            fresh = {_key(r, keys): r for r in _iter_query(entity, lang, keys, select, extra, delay)}
            expected = count(entity, lang)
            name = f"{entity}.{lang}.ndjson.gz"
            stats = {"modified_rows": len(fresh), "changed": 0, "retouched_only": 0, "new": 0}
            n = 0
            with gzip.open(prev / name, "rt", encoding="utf-8") as src, \
                    gzip.open(out / name, "wt", encoding="utf-8") as dst:
                for line in src:
                    row = json.loads(line)
                    k = _key(row, keys)
                    if k in fresh:
                        new = fresh.pop(k)
                        stats["changed" if _content(new) != _content(row) else "retouched_only"] += 1
                        row = new
                    dst.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                    n += 1
                for row in fresh.values():
                    stats["new"] += 1
                    dst.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                    n += 1
            if n != expected:
                # rows deleted upstream never show up as Modified: reconcile keys
                live = {_key(r, keys) for r in _iter_query(
                    entity, lang, keys, ",".join(f for f, _ in keys) + ",Language", None, delay)}
                tmp = out / (name + ".tmp")
                kept = 0
                with gzip.open(out / name, "rt", encoding="utf-8") as src, \
                        gzip.open(tmp, "wt", encoding="utf-8") as dst:
                    for line in src:
                        if _key(json.loads(line), keys) in live:
                            dst.write(line); kept += 1
                os.replace(tmp, out / name)
                stats["deleted"] = n - kept
                n = kept
            p = out / name
            manifest["files"][name] = {
                "entity": entity, "language": lang, "rows": n, "server_count": expected,
                "started": started,
                "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "sha256": sha256(p), "bytes": p.stat().st_size}
            manifest["delta"][name] = stats
            log.info("%s %s delta %s", entity, lang, stats)
            (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
            time.sleep(delay)
    return manifest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", nargs="*", help="entity names to fetch (default: all)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    ap.add_argument("--delta-from", type=Path,
                    help="previous snapshot dir: fetch only rows Modified since it and merge")
    ap.add_argument("--since", help="override the delta cut-off (ISO, default: previous "
                                    "snapshot's earliest start minus 2 days)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.delta_from:
        since = args.since
        if not since:
            pm = json.loads((args.delta_from / "manifest.json").read_text())
            starts = [v["started"] for v in pm["files"].values() if v.get("started")]
            since = (datetime.fromisoformat(min(starts)) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
        man = delta(args.delta_from, args.out, since, args.delay, args.only)
        changed = sum(v.get("changed", 0) + v.get("new", 0) + v.get("deleted", 0)
                      for v in man["delta"].values())
        print(json.dumps({"since": since, "changed_rows": changed}))
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {
        "source": BASE, "licence": (
            "All rights remain with the Parlamentsdienste der Bundesversammlung, Bern "
            "(or the lawful authors). Attribution required; not CC0; never redistribute "
            "in the OpenCaseLaw Parquet/HuggingFace exports or packs."),
        "files": {}}
    for entity, langs, keys, select in ENTITIES:
        if args.only and entity not in args.only:
            continue
        for lang in langs:
            st = fetch_entity(args.out, entity, lang, keys, select, args.delay)
            p = args.out / f"{entity}.{lang}.ndjson.gz"
            manifest["files"][p.name] = {
                "entity": entity, "language": lang, "rows": st["rows"],
                "server_count": st["expected"], "started": st["started"],
                "finished": st["finished"], "sha256": sha256(p), "bytes": p.stat().st_size}
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
            time.sleep(args.delay)
    short = [k for k, v in manifest["files"].items() if v["rows"] != v["server_count"]]
    if short:
        log.warning("row count differs from $count for: %s", ", ".join(short))
    return 0


if __name__ == "__main__":
    sys.exit(main())
