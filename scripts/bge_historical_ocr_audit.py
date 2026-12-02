#!/usr/bin/env python3
"""OCR accuracy audit of the historical BGE (volumes 1-79, 1875-1953).

Our text of these rulings is the text layer of the DFR scans on www.fallrecht.ch
(Adobe Paper Capture OCR, 2010), cut to the ruling's own pages; 345 come from DFR's
HTML pages and about 160 image-only rulings from our own Tesseract run. This script
measures how far that text is from what is printed.

    sample    draw a stratified sample of excerpts (``--per-volume`` from every volume,
              rulings drawn in proportion to their length, so every word of a volume
              is equally likely), fetch each ruling's scan, cut the excerpt's lines
              out of the page image and write what a proofreader needs:
              ``excerpts/<eid>/crop_<n>.png`` and ``ocr.txt`` (our text, one printed
              line per line, with a planted OCR-like error in a share of them, to
              measure the proofreader's recall), plus ``manifest.jsonl``.
    score     compare our text with the proofread transcriptions
              (``excerpts/<eid>/truth.txt``) and write ``results.json`` and
              ``errors.tsv``: word error rate, character error rate, a stratified
              cluster-bootstrap confidence interval, the proofreader's recall on the
              planted errors.
    corrections
              write every excerpt with an error, ours and printed, as the input of
              scripts/apply_bge_ocr_corrections.py.
    tesscheck read every crop with Tesseract and list the words where Tesseract and
              our text agree but the proofreader differs (possible over-corrections)
              and where Tesseract and the proofreader agree against our text
              (independent confirmation), for adjudication.

Read-only towards production: the input is a JSONL shard, a parquet file of the
HuggingFace mirror or a copy of decisions.db (opened ``mode=ro&immutable=1``).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

FALLRECHT = "https://www.fallrecht.ch/{code}.pdf"
SECTION_DIGIT = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5"}
DOCKET_RE = re.compile(r"^(\d+)[_ ](I|II|III|IV|V)[_ ](\d+)$")
UA = "OpenCaseLaw OCR audit (research; contact via opencaselaw.ch)"

# OCR-like confusions for the planted errors (seen in this corpus' text layer)
CONFUSIONS = [
    ("e", "c"), ("c", "e"), ("n", "u"), ("u", "n"), ("h", "b"), ("l", "I"),
    ("i", "l"), ("a", "o"), ("rn", "m"), ("m", "rn"), ("ü", "u"), ("ä", "a"),
    ("é", "e"), ("f", "t"), ("t", "f"), ("s", "e"), ("d", "cl"),
]


# --------------------------------------------------------------------------- input

def dfr_code(volume: int, section: str, page: int) -> str:
    if page >= 1000:
        p = f"{chr(ord('A') + page // 100 - 10)}{page % 100:02d}"
    else:
        p = f"{page:03d}"
    return f"c{SECTION_DIGIT[section]}{volume:03d}{p}"


def load_historical(path: Path) -> list[dict]:
    """Rows of volumes 1-79: decision_id, volume, section, page, full_text, source_url."""
    cols = ("decision_id", "court", "docket_number", "full_text", "source_url", "language")
    rows: list[dict] = []
    if path.suffix == ".parquet":
        import pyarrow.parquet as pq
        it = pq.read_table(path, columns=list(cols)).to_pylist()
    elif path.suffix == ".db":
        con = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
        con.row_factory = sqlite3.Row
        it = (dict(r) for r in con.execute(
            "SELECT decision_id, court, docket_number, full_text, source_url, language "
            "FROM decisions WHERE court IN ('bge','bge_historical')"))
    else:
        it = (json.loads(line) for line in path.open(encoding="utf-8"))
    for r in it:
        if r.get("court") not in ("bge", "bge_historical"):
            continue
        m = DOCKET_RE.match(r.get("docket_number") or "")
        if not m or int(m[1]) > 79:
            continue
        rows.append({
            "decision_id": r["decision_id"], "volume": int(m[1]), "section": m[2],
            "page": int(m[3]), "full_text": r.get("full_text") or "",
            "source_url": r.get("source_url") or "", "language": r.get("language"),
        })
    return rows


# --------------------------------------------------------------------------- tokens

def norm_tok(t: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", t).lower() if ch.isalnum())


def pdf_lines(doc, fraktur: bool = False) -> list[dict]:
    """Printed lines in text-layer order: {page, bbox, words}. OCR when a page has no layer."""
    lines: list[dict] = []
    for pno, page in enumerate(doc):
        words = page.get_text("words")
        if len(words) >= 20:
            by_line: dict[tuple, list] = defaultdict(list)
            for w in words:
                by_line[(w[5], w[6])].append(w)
            for key in sorted(by_line):
                ws = sorted(by_line[key], key=lambda w: w[7])
                x0 = min(w[0] for w in ws); y0 = min(w[1] for w in ws)
                x1 = max(w[2] for w in ws); y1 = max(w[3] for w in ws)
                lines.append({"page": pno, "bbox": [x0, y0, x1, y1], "words": [w[4] for w in ws]})
        else:
            lines.extend(_ocr_lines(page, pno, fraktur))
    return lines


def _ocr_lines(page, pno: int, fraktur: bool) -> list[dict]:
    import fitz
    import pytesseract
    from PIL import Image
    zoom = 300 / 72
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    lang = "script/Fraktur" if fraktur else "deu+fra+ita"
    d = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
    by_line: dict[tuple, list] = defaultdict(list)
    for i, txt in enumerate(d["text"]):
        if txt.strip():
            by_line[(d["block_num"][i], d["par_num"][i], d["line_num"][i])].append(i)
    out = []
    for key in sorted(by_line):
        idx = by_line[key]
        x0 = min(d["left"][i] for i in idx) / zoom; y0 = min(d["top"][i] for i in idx) / zoom
        x1 = max(d["left"][i] + d["width"][i] for i in idx) / zoom
        y1 = max(d["top"][i] + d["height"][i] for i in idx) / zoom
        out.append({"page": pno, "bbox": [x0, y0, x1, y1], "words": [d["text"][i] for i in idx]})
    return out


def map_text_to_lines(our_tokens: list[str], lines: list[dict]) -> list[int | None]:
    """For each of our tokens the index of the printed line it aligns to (None if unmatched)."""
    pdf_norm, pdf_line = [], []
    for li, ln in enumerate(lines):
        for w in ln["words"]:
            n = norm_tok(w)
            if n:
                pdf_norm.append(n); pdf_line.append(li)
    our_norm_idx = [(i, norm_tok(t)) for i, t in enumerate(our_tokens)]
    our_norm_idx = [(i, n) for i, n in our_norm_idx if n]
    sm = SequenceMatcher(None, [n for _, n in our_norm_idx], pdf_norm, autojunk=False)
    out: list[int | None] = [None] * len(our_tokens)
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            out[our_norm_idx[a + k][0]] = pdf_line[b + k]
    return out


# --------------------------------------------------------------------------- sample

def choose_excerpt(our_tokens, tok_line, lines, rng, target) -> dict | None:
    """Whole printed lines holding >= target of our words, consecutive in print order."""
    mapped = [i for i, li in enumerate(tok_line) if li is not None]
    if len(mapped) < target * 1.2:
        return None
    for _ in range(30):
        s = rng.choice(mapped[: max(1, len(mapped) - target)])
        first_line = tok_line[s]
        # our tokens grouped by line (unmatched ones go with the preceding matched token)
        line_of = []
        cur = None
        for li in tok_line:
            cur = li if li is not None else cur
            line_of.append(cur)
        sel_lines, count = [], 0
        li = first_line
        while count < target and li < len(lines):
            toks = [i for i, x in enumerate(line_of) if x == li]
            if not toks:
                if len([w for w in lines[li]["words"] if norm_tok(w)]) > 2:
                    break  # a printed line our text does not hold: outside the ruling
                li += 1
                continue
            sel_lines.append(li); count += len(toks); li += 1
        if count < target * 0.8:
            continue
        span = [i for i, x in enumerate(line_of) if x in set(sel_lines)]
        lo, hi = min(span), max(span)
        if hi - lo + 1 > count * 1.5:  # our order departs from print order
            continue
        return {"lines": sel_lines, "tokens": list(range(lo, hi + 1)), "line_of": line_of}
    return None


def render_crops(doc, lines, sel_lines, out_dir: Path, zoom: float = 3.5) -> list[str]:
    import fitz
    # one crop per printed page: a scan page is a single printed page or a
    # double-page spread (wider than high), whose halves are cropped apart
    groups: dict[tuple, list[int]] = {}
    for li in sel_lines:
        ln = lines[li]
        rect = doc[ln["page"]].rect
        half = 0
        if rect.width > rect.height:
            half = int((ln["bbox"][0] + ln["bbox"][2]) / 2 > rect.width / 2)
        groups.setdefault((ln["page"], half), []).append(li)
    runs = list(groups.values())
    names = []
    for n, run in enumerate(runs, 1):
        page = doc[lines[run[0]]["page"]]
        x0 = min(lines[i]["bbox"][0] for i in run) - 10
        y0 = min(lines[i]["bbox"][1] for i in run) - 4
        x1 = max(lines[i]["bbox"][2] for i in run) + 10
        y1 = max(lines[i]["bbox"][3] for i in run) + 4
        clip = fitz.Rect(x0, y0, x1, y1) & page.rect
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip, colorspace=fitz.csGRAY)
        name = f"crop_{n}.png"
        pix.save(out_dir / name)
        names.append(name)
    return names


def plant(lines_text: list[list[str]], rng) -> dict | None:
    cands = [(li, wi) for li in range(1, len(lines_text) - 1)
             for wi, w in enumerate(lines_text[li]) if sum(ch.isalpha() for ch in w) >= 5]
    rng.shuffle(cands)
    for li, wi in cands:
        w = lines_text[li][wi]
        opts = [(a, b) for a, b in CONFUSIONS if a in w[1:]]
        if not opts:
            continue
        a, b = rng.choice(opts)
        pos = w.index(a, 1)
        new = w[:pos] + b + w[pos + len(a):]
        lines_text[li][wi] = new
        return {"line": li, "word": wi, "original": w, "planted": new}
    return None


def fetch_pdf(code: str, cache: Path, session) -> Path | None:
    p = cache / f"{code}.pdf"
    if p.exists() and p.stat().st_size > 1000:
        return p
    for attempt in range(3):
        try:
            r = session.get(FALLRECHT.format(code=code), timeout=90)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            p.write_bytes(r.content)
            time.sleep(1.5)
            return p
        except Exception:  # noqa: BLE001
            time.sleep(10 * (attempt + 1))
    return None


def cmd_sample(args) -> int:
    import fitz
    import requests
    rng = random.Random(args.seed)
    rows = load_historical(args.input)
    by_vol: dict[int, list[dict]] = defaultdict(list)
    for r in rows:
        if len(r["full_text"]) >= 1500:
            by_vol[r["volume"]].append(r)
    work: Path = args.workdir
    (work / "pdf").mkdir(parents=True, exist_ok=True)
    (work / "excerpts").mkdir(exist_ok=True)
    vol_words = {v: sum(len(r["full_text"].split()) for r in rows if r["volume"] == v)
                 for v in sorted({r["volume"] for r in rows})}
    session = requests.Session(); session.headers["User-Agent"] = UA
    manifest = []
    for v in sorted(by_vol):
        pool = sorted(by_vol[v], key=lambda r: r["decision_id"])
        got, tried = 0, set()
        while got < args.per_volume and len(tried) < len(pool):
            weights = [0 if r["decision_id"] in tried else len(r["full_text"]) for r in pool]
            r = rng.choices(pool, weights=weights, k=1)[0]
            tried.add(r["decision_id"])
            code = dfr_code(v, r["section"], r["page"])
            pdf = fetch_pdf(code, work / "pdf", session)
            if pdf is None:
                print(f"vol {v}: {code} no scan", file=sys.stderr); continue
            doc = fitz.open(pdf)
            lines = pdf_lines(doc, fraktur=v <= 6)
            our_tokens = r["full_text"].split()
            tok_line = map_text_to_lines(our_tokens, lines)
            ex = choose_excerpt(our_tokens, tok_line, lines, rng, args.words)
            if ex is None:
                print(f"vol {v}: {r['decision_id']} not alignable", file=sys.stderr); continue
            eid = f"v{v:02d}_{got + 1}"
            d = work / "excerpts" / eid
            d.mkdir(exist_ok=True)
            crops = render_crops(doc, lines, ex["lines"], d)
            our_lines = [[our_tokens[i] for i in ex["tokens"] if ex["line_of"][i] == li]
                         for li in ex["lines"]]
            shown = [list(x) for x in our_lines]
            planted = plant(shown, rng) if rng.random() < args.plant_rate else None
            (d / "ocr.txt").write_text("\n".join(" ".join(x) for x in shown) + "\n", encoding="utf-8")
            manifest.append({
                "eid": eid, "decision_id": r["decision_id"], "volume": v, "section": r["section"],
                "page": r["page"], "language": r["language"], "scan": FALLRECHT.format(code=code),
                "text_source": ("html" if "servat.unibe.ch" in r["source_url"] else
                                "pdf_layer" if len(doc[0].get_text("words")) >= 20 else "tesseract"),
                "pages": sorted({lines[li]["page"] + 1 for li in ex["lines"]}),
                "crops": crops, "our_lines": [" ".join(x) for x in our_lines],
                "n_words": sum(len(x) for x in our_lines), "planted": planted,
            })
            got += 1
            print(f"vol {v}: {eid} {r['decision_id']} {manifest[-1]['n_words']} words", file=sys.stderr)
    with (work / "manifest.jsonl").open("w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    (work / "volume_words.json").write_text(json.dumps(vol_words))
    print(f"{len(manifest)} excerpts, {sum(m['n_words'] for m in manifest)} words", file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- score

_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "`": "'", "´": "'", "“": '"', "”": '"',
                         "„": '"', "«": '"', "»": '"', "¬": "-", "—": "-", "–": "-", "ſ": "s"})


_LINE_HYPHEN = re.compile(r"(\w)-\s+(?=[a-zäöüàâçéèêëîïôûùÿœæß])")
# Fraktur prints its hyphen as a double stroke, which the text layer renders "=":
# "Hardmeier=Jenny", "Niederlassungs= und". Between a letter and a letter or a space it
# is the hyphen, not an error.
_FRAKTUR_HYPHEN = re.compile(r"(?<=[A-Za-zÄÖÜäöüß])=(?=[A-Za-zÄÖÜäöüß]|\s)")


def canon(text: str) -> str:
    """Quotes and dashes unified, and a word hyphenated across a line joined. Joining runs
    on both texts alike, so it only removes differences of line breaking: the text layer
    sometimes re-joins a word the page splits, and the proofreader keeps the page's lines."""
    text = unicodedata.normalize("NFC", text).translate(_QUOTES)
    text = _FRAKTUR_HYPHEN.sub("-", text)
    return _LINE_HYPHEN.sub(r"\1", text)


def words(text: str) -> list[str]:
    """Whitespace-delimited words with leading and trailing punctuation stripped; a word
    made of punctuation only is dropped. A misread inside a word ("de:rn" for "dem")
    stays one wrong word."""
    out = []
    for t in canon(text).split():
        t = re.sub(r"^[^\w]+|[^\w]+$", "", t)
        if t:
            out.append(t)
    return out


def align(a: list, b: list) -> list[tuple]:
    """Levenshtein alignment of a (ours) to b (truth): [(op, a_item, b_item)]."""
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        ai = a[i - 1]; row = dp[i]; prev = dp[i - 1]
        for j in range(1, m + 1):
            c = 0 if ai == b[j - 1] else 1
            row[j] = min(prev[j - 1] + c, prev[j] + 1, row[j - 1] + 1)
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1):
            ops.append(("=" if a[i - 1] == b[j - 1] else "S", a[i - 1], b[j - 1])); i -= 1; j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            ops.append(("I", a[i - 1], None)); i -= 1
        else:
            ops.append(("D", None, b[j - 1])); j -= 1
    return ops[::-1]


def char_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j - 1] + (ca != cb), prev[j] + 1, cur[j - 1] + 1))
        prev = cur
    return prev[-1]


def fold(w: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", w.lower()) if not unicodedata.combining(ch))


def score_excerpt(ours: str, truth: str) -> dict:
    ow, tw = words(ours), words(truth)
    ops = align(ow, tw)
    errs = [o for o in ops if o[0] != "="]
    folded = sum(1 for o in errs if not (o[0] == "S" and fold(o[1]) == fold(o[2])))
    oc = " ".join(canon(ours).split()); tc = " ".join(canon(truth).split())
    # the same words in another order: a reading-order fault (the text layer read the two
    # pages of a spread line by line across), not a misread
    co, ct = Counter(ow), Counter(tw)
    unordered = max(sum((co - ct).values()), sum((ct - co).values()))
    return {
        "truth_words": len(tw), "word_errors": len(errs), "word_errors_folded": folded,
        "S": sum(o[0] == "S" for o in errs), "I": sum(o[0] == "I" for o in errs),
        "D": sum(o[0] == "D" for o in errs),
        "word_errors_unordered": unordered,
        "reading_order_fault": len(errs) > 2 * unordered + 10,
        "truth_chars": len(tc), "char_errors": char_distance(oc, tc), "ops": errs,
    }


def period(v: int) -> str:
    return "1875-1899" if v <= 25 else "1900-1929" if v <= 55 else "1930-1953"


def bootstrap(per_vol: dict, weights: dict, key_e: str, key_n: str, reps: int, seed: int):
    rng = random.Random(seed)
    vols = sorted(per_vol)
    est_u, est_w = [], []
    for _ in range(reps):
        tot_e = tot_n = 0.0
        wsum = 0.0
        for v in vols:
            items = per_vol[v]
            pick = [items[rng.randrange(len(items))] for _ in items]
            e = sum(p[key_e] for p in pick); n = sum(p[key_n] for p in pick)
            tot_e += e; tot_n += n
            if n:
                wsum += weights[v] * e / n
        est_u.append(tot_e / tot_n); est_w.append(wsum)
    def ci(xs):
        xs = sorted(xs)
        return [xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]]
    return ci(est_u), ci(est_w)


def cmd_score(args) -> int:
    work: Path = args.workdir
    manifest = [json.loads(line) for line in (work / "manifest.jsonl").open(encoding="utf-8")]
    vol_words = {int(k): v for k, v in json.loads((work / "volume_words.json").read_text()).items()}
    per_vol: dict[int, list[dict]] = defaultdict(list)
    rows, planted_found, planted_total, missing = [], 0, 0, []
    err_lines = ["eid\tdecision_id\tvolume\top\tours\tprinted"]
    for m in manifest:
        tp = work / "excerpts" / m["eid"] / "truth.txt"
        if not tp.exists():
            missing.append(m["eid"]); continue
        truth = tp.read_text(encoding="utf-8")
        s = score_excerpt("\n".join(m["our_lines"]), truth)
        if m.get("planted"):
            planted_total += 1
            pw, ow = m["planted"]["planted"], m["planted"]["original"]
            tw = set(words(truth))
            if not (set(words(pw)) - set(words(ow))) <= tw:
                planted_found += 1
        for op, a, b in s.pop("ops"):
            err_lines.append(f"{m['eid']}\t{m['decision_id']}\t{m['volume']}\t{op}\t{a or ''}\t{b or ''}")
        rec = {**{k: m[k] for k in ("eid", "decision_id", "volume", "language", "text_source")}, **s}
        rows.append(rec); per_vol[m["volume"]].append(rec)
    tot_w = sum(vol_words[v] for v in per_vol)
    weights = {v: vol_words[v] / tot_w for v in per_vol}

    def summary(recs):
        n = sum(r["truth_words"] for r in recs); e = sum(r["word_errors"] for r in recs)
        ef = sum(r["word_errors_folded"] for r in recs)
        c = sum(r["truth_chars"] for r in recs); ce = sum(r["char_errors"] for r in recs)
        eu = sum(r["word_errors_unordered"] for r in recs)
        return {"excerpts": len(recs), "words": n, "word_errors": e, "wer": e / n if n else None,
                "word_errors_unordered": eu, "wer_unordered": eu / n if n else None,
                "reading_order_faults": sum(1 for r in recs if r["reading_order_fault"]),
                "wer_case_accent_folded": ef / n if n else None, "chars": c, "char_errors": ce,
                "cer": ce / c if c else None,
                "excerpts_error_free": sum(1 for r in recs if r["word_errors"] == 0)}

    overall = summary(rows)
    ci_u, ci_w = bootstrap(per_vol, weights, "word_errors", "truth_words", args.reps, 7)
    cci_u, _ = bootstrap(per_vol, weights, "char_errors", "truth_chars", args.reps, 8)
    uci_u, uci_w = bootstrap(per_vol, weights, "word_errors_unordered", "truth_words", args.reps, 9)
    weighted = sum(weights[v] * sum(r["word_errors"] for r in per_vol[v]) /
                   max(1, sum(r["truth_words"] for r in per_vol[v])) for v in per_vol)
    out = {
        "overall": {**overall, "wer_ci95": ci_u, "cer_ci95": cci_u,
                    "wer_unordered_ci95": uci_u, "wer_unordered_volume_weighted_ci95": uci_w,
                    "wer_unordered_volume_weighted": sum(
                        weights[v] * sum(r["word_errors_unordered"] for r in per_vol[v]) /
                        max(1, sum(r["truth_words"] for r in per_vol[v])) for v in per_vol),
                    "wer_volume_weighted": weighted, "wer_volume_weighted_ci95": ci_w},
        "planted": {"total": planted_total, "found": planted_found,
                    "recall": planted_found / planted_total if planted_total else None},
        "by_period": {p: summary([r for r in rows if period(r["volume"]) == p])
                      for p in ("1875-1899", "1900-1929", "1930-1953")},
        "by_language": {lg: summary([r for r in rows if r["language"] == lg])
                        for lg in sorted({r["language"] or "?" for r in rows})},
        "by_text_source": {s: summary([r for r in rows if r["text_source"] == s])
                           for s in sorted({r["text_source"] for r in rows})},
        "by_volume": {v: summary(per_vol[v]) for v in sorted(per_vol)},
        "missing_truth": missing, "bootstrap_reps": args.reps,
        "excerpts": rows,
    }
    (work / "results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    (work / "errors.tsv").write_text("\n".join(err_lines) + "\n", encoding="utf-8")
    o = out["overall"]
    print(f"{o['excerpts']} excerpts, {o['words']} words: WER {o['wer']:.4f} "
          f"CI {ci_u[0]:.4f}-{ci_u[1]:.4f}; weighted {weighted:.4f}; CER {o['cer']:.4f}; "
          f"planted recall {out['planted']['recall']}; missing {len(missing)}", file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- tesscheck

def cmd_tesscheck(args) -> int:
    import pytesseract
    from PIL import Image
    work: Path = args.workdir
    manifest = [json.loads(line) for line in (work / "manifest.jsonl").open(encoding="utf-8")]
    out = ["eid\tkind\tours\tproofread\ttesseract"]
    for m in manifest:
        d = work / "excerpts" / m["eid"]
        if not (d / "truth.txt").exists():
            continue
        lang = "script/Fraktur" if m["volume"] <= 6 else "deu+fra+ita"
        tess = "\n".join(pytesseract.image_to_string(Image.open(d / c), lang=lang) for c in m["crops"])
        (d / "tesseract.txt").write_text(tess, encoding="utf-8")
        ours, truth = words("\n".join(m["our_lines"])), words((d / "truth.txt").read_text(encoding="utf-8"))
        tw = words(tess)
        # position-wise via alignment ours->truth, then look up tesseract's reading of the truth word
        t_ops = align(truth, tw)
        t_of: list[str | None] = []
        for op, a, b in t_ops:
            if op != "D":
                t_of.append(b)
        ti = 0
        for op, a, b in align(ours, truth):
            if op == "=":
                ti += 1; continue
            if op == "D" or op == "S":
                tr = t_of[ti] if ti < len(t_of) else None
                if op == "S" and tr == a:
                    out.append(f"{m['eid']}\tTESS_AGREES_WITH_OURS\t{a}\t{b}\t{tr}")
                elif tr == b:
                    out.append(f"{m['eid']}\tTESS_CONFIRMS_PROOFREAD\t{a or ''}\t{b}\t{tr}")
                else:
                    out.append(f"{m['eid']}\tTESS_THIRD_READING\t{a or ''}\t{b}\t{tr or ''}")
                ti += 1
            else:
                out.append(f"{m['eid']}\tINSERTED_IN_OURS\t{a}\t\t")
    (work / "tesscheck.tsv").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{len(out) - 1} disagreements classified", file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- corrections

def cmd_corrections(args) -> int:
    """Every proofread excerpt with at least one word error, for apply_bge_ocr_corrections.py."""
    work: Path = args.workdir
    n = 0
    with args.out.open("w", encoding="utf-8") as f:
        for line in (work / "manifest.jsonl").open(encoding="utf-8"):
            m = json.loads(line)
            tp = work / "excerpts" / m["eid"] / "truth.txt"
            if not tp.exists():
                continue
            truth = tp.read_text(encoding="utf-8").strip()
            ours = "\n".join(m["our_lines"])
            if score_excerpt(ours, truth)["word_errors"] == 0:
                continue
            f.write(json.dumps({"decision_id": m["decision_id"], "eid": m["eid"], "scan": m["scan"],
                                "pages": m["pages"], "ours": ours, "printed": truth},
                               ensure_ascii=False) + "\n")
            n += 1
    print(f"{n} excerpts with errors written to {args.out}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--input", type=Path, required=True)
    s.add_argument("--workdir", type=Path, required=True)
    s.add_argument("--per-volume", type=int, default=2)
    s.add_argument("--words", type=int, default=150)
    s.add_argument("--plant-rate", type=float, default=0.5)
    s.add_argument("--seed", type=int, default=20261202)
    s.set_defaults(fn=cmd_sample)
    c = sub.add_parser("score")
    c.add_argument("--workdir", type=Path, required=True)
    c.add_argument("--reps", type=int, default=10000)
    c.set_defaults(fn=cmd_score)
    t = sub.add_parser("tesscheck")
    t.add_argument("--workdir", type=Path, required=True)
    t.set_defaults(fn=cmd_tesscheck)
    k = sub.add_parser("corrections")
    k.add_argument("--workdir", type=Path, required=True)
    k.add_argument("--out", type=Path, required=True)
    k.set_defaults(fn=cmd_corrections)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
