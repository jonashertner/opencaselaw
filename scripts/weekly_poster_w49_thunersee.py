"""Week 49 (27 November - 3 December 2026), English: Ferdinand Hodler, "Der Thunersee mit
symmetrischer Spiegelung vor Sonnenaufgang" (Lake Thun with Symmetric Reflection before Sunrise),
1904 -- weekly_poster_w49_assets/thunersee/source.jpg, 4914x4404, public domain (SOURCES.json).

v6 (v1, v3, v4, v5 kept as weekly_poster_w49_thunersee_v*.py). v5 night-graded the whole painting,
stacked the figures in a polite centred column and lit flat gold pebbles in a strip. v6 keeps
Hodler's own dawn palette where his light is (sky, mountains, mirror), lets the foreground shore fall
into the shadow before sunrise, and sets the figures on the painting's own axis of symmetry.

Crop: (789,0)-(4312,4404) on the original, 3523x4404 (4:5), centred on the valley so both mountain
flanks and their reflections meet on the vertical axis; Lanczos to 2160x2700.

THE MARKS -- 30 whole pebbles on the shore (asset y >= 1960), candidates from
weekly_poster_w49_assets/thunersee/detect_stones.py (candidates.npz): Hodler draws every pebble with a
blue-black outline, so B-G above a threshold marks outline paint; those pixels plus the darkest 12 % of
the band form a barrier; at thresholds 12/8/5 and dilations 2/4/6/8 the free space is split into
4-connected components at full asset resolution, each grown back by its dilation radius to reach its
outline. Kept: 900-45,000 px, >= 0.42 of the bbox, aspect 0.33-3.4, not touching the band top;
overlaps go to the tightest barrier. That gives 41 candidates; KEEP names the 30 chosen by eye from
100 % crops. Dropped: #3, #11, #13, #21, #24, #29 (two or more stones merged, #11 also carries the
signature), #32, #33 (no outline, in the water), #7, #20, #28 (slivers at the frame). Asserted: 30
masks, no shared pixel.

30 is the number of days in November; the pebbles are read left to right by centroid x and take
November 1..30 in that order.

THE LIGHT: frac_i = requests on day i / requests on the busiest day (linear, no floor, no gamma). A
pebble's lit colour is its own pixels warmed (R up, B down: Hodler's brushwork stays, now in gold), and
the pebble moves from its shadowed colour towards that lit colour by exactly frac_i. The bloom is the
sum of two Gaussians of frac_i * lit, added linearly; a shared highlight knee above 228 only touches
near-white pixels. `_lift_check` gives the mean lift per pebble divided by frac_i.

THE SHADOW: rows above the shore keep Hodler's colours (slightly deepened); from the far edge of the
calm water down to the shore the painting falls smoothly into shadow (cooled), the shore before the
sun reaches it. Only the 30 pebbles are lit.

THE FIGURES sit on the axis of symmetry, in Hodler's blue on his pale sky: 2,579,892 (November) in the
sky above the valley; 673,026 (this week) and 923 (decisions) in the pale V where the sky is mirrored
in the lake. Key line above the shore; week line, credit and opencaselaw.ch in light type on the
shadowed shore.

    design(week, lang) -> str      # a complete 1080x1350 HTML page
"""
from __future__ import annotations

import base64
import io
import math
from pathlib import Path

import numpy as np
from PIL import Image

import weekly_poster as wp
from weekly_poster_designs import esc

W, H = 1080, 1350

ASSETS = Path(__file__).with_name("weekly_poster_w49_assets") / "thunersee"
SOURCE = ASSETS / "source.jpg"
CANDIDATES = ASSETS / "candidates.npz"
CROP = (789, 0, 4312, 4404)             # (x0,y0,x1,y1) on the 4914x4404 original: 3523x4404, 4:5, centred on the valley
ASSET_W, ASSET_H = 2160, 2700           # exactly 2x design space

FONTS = Path(__file__).with_name("weekly_poster_w49_assets") / "fonts"
F_ANTON = FONTS / "Anton-Regular.ttf"
F_MONO_R = FONTS / "IBMPlexMono-Regular.ttf"
F_MONO_SB = FONTS / "IBMPlexMono-SemiBold.ttf"
F_SPECTRAL = FONTS / "Spectral-SemiBold.ttf"

BAND_Y0 = 1960                          # asset px: the shore starts here (pebbles below)
N_STONES = 30                           # the 30 days of November
KEEP = [0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 14, 15, 16, 17, 18, 19, 22, 23, 25, 26,
        27, 30, 31, 34, 35, 36, 37, 38, 39, 40]

SHADOW_Y0, SHADOW_Y1 = 1640, 2060       # asset rows: shadow ramps in linearly between these
SHADOW = 0.36
WARM = np.array([1.15, 0.92, 0.45])     # lit pebble = own pixels x WARM + LIFT
LIFT = np.array([50.0, 10.0, 0.0])

CREDIT = "Ferdinand Hodler, Lake Thun, Symmetric Reflection before Sunrise, 1904 · public domain"
KEY_LINE = "Each lit pebble is a day of November: the brighter, the more requests."
TAG_NOV = "REQUESTS FROM AI AGENTS IN NOVEMBER"
TAG_WEEK = "REQUESTS FROM AI AGENTS THIS WEEK"
TAG_DECISIONS = "NEW DECISIONS"


# ---- image primitives (true Gaussian via 3 box passes) ----------------------------------------------

def box_blur(a: np.ndarray, r: int) -> np.ndarray:
    h, w = a.shape
    csum = np.cumsum(np.cumsum(a, axis=0, dtype=np.float64), axis=1)
    csum = np.pad(csum, ((1, 0), (1, 0)))
    ys, xs = np.arange(h), np.arange(w)
    y0, y1 = np.clip(ys - r, 0, h), np.clip(ys + r + 1, 0, h)
    x0, x1 = np.clip(xs - r, 0, w), np.clip(xs + r + 1, 0, w)
    Y0, X0 = np.meshgrid(y0, x0, indexing="ij")
    Y1, X1 = np.meshgrid(y1, x1, indexing="ij")
    s = csum[Y1, X1] - csum[Y0, X1] - csum[Y1, X0] + csum[Y0, X0]
    return s / ((Y1 - Y0) * (X1 - X0))


def gaussian_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    r = max(1, round((math.sqrt(4 * sigma * sigma + 1) - 1) / 2))
    out = a
    for _ in range(3):
        out = box_blur(out, r)
    return out


def load_crop() -> np.ndarray:
    im = Image.open(SOURCE).convert("RGB")
    assert im.size == (4914, 4404), f"unexpected source size {im.size}"
    crop = im.crop(CROP)
    assert crop.size == (3523, 4404), f"unexpected crop size {crop.size}"
    return np.asarray(crop.resize((ASSET_W, ASSET_H), Image.LANCZOS), dtype=np.float64)


# ---- marks -------------------------------------------------------------------------------------------

def detect_stones() -> list[dict]:
    z = np.load(CANDIDATES)
    bh, bw = (int(v) for v in z["shape"])
    y0 = int(z["half_y0"])
    assert y0 == BAND_Y0 and bw == ASSET_W and y0 + bh == ASSET_H
    allm = np.unpackbits(z["masks"], axis=-1, count=bw).astype(bool)
    assert len(KEEP) == len(set(KEEP)) == N_STONES and max(KEEP) < len(allm)
    masks = allm[KEEP]
    assert int(masks.sum(axis=0).max()) == 1, "two pebbles share a pixel"
    out = []
    for m in masks:
        ys, xs = np.nonzero(m)
        full = np.zeros((ASSET_H, ASSET_W), dtype=bool)
        full[y0:, :] = m
        out.append(dict(mask=full, area=int(m.sum()), cx=float(xs.mean()), cy=float(ys.mean()) + y0))
    out.sort(key=lambda d: d["cx"])
    return out


# ---- grade and light ---------------------------------------------------------------------------------

def shade(rgb: np.ndarray) -> np.ndarray:
    """Hodler's colours above the shore (deepened a touch), falling linearly into a cool shadow."""
    h = rgb.shape[0]
    y = np.arange(h, dtype=np.float64)
    t = np.clip((y - SHADOW_Y0) / (SHADOW_Y1 - SHADOW_Y0), 0, 1)
    t = (t * t * (3 - 2 * t))[:, None, None]      # smoothstep: the shadow has no visible start line
    top = rgb * 0.94
    cool = rgb * np.array([0.80, 0.92, 1.08]) * SHADOW
    return np.clip(top * (1 - t) + cool * t, 0, 255)


def relight(rgb: np.ndarray, base: np.ndarray, stones: list[dict], fracs: list[float]) -> np.ndarray:
    h, w, _ = rgb.shape
    out = base.copy()
    core = np.zeros((h, w, 3), dtype=np.float64)
    lit_all = np.clip(rgb * WARM + LIFT, 0, 255)
    for stone, frac in zip(stones, fracs):
        m = stone["mask"]
        alpha = np.clip(gaussian_blur(m.astype(np.float64), 1.0), 0, 1) * frac
        out = out + (lit_all - out) * alpha[..., None]
        core[m] = lit_all[m] * frac
    glow = np.stack([gaussian_blur(core[..., c], 4.0) * 0.12 + gaussian_blur(core[..., c], 18.0) * 0.20
                     for c in range(3)], axis=-1)
    v = out + glow
    knee = 228.0
    over = np.clip(v - knee, 0, None)
    v = np.where(v > knee, knee + (255 - knee) * (1 - np.exp(-over / (255 - knee))), v)
    return np.clip(v, 0, 255)


def _lift_check(base, out, stones, fracs) -> np.ndarray:
    return np.array([(out[s["mask"]].mean() - base[s["mask"]].mean()) / f for s, f in zip(stones, fracs)])


# ---- page --------------------------------------------------------------------------------------------

def _b64_jpeg(arr: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(arr.astype("uint8"), "RGB").save(buf, "JPEG", quality=93)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font_faces() -> str:
    def b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")
    return f"""
@font-face{{font-family:'Thun Display';font-weight:400;src:url(data:font/ttf;base64,{b64(F_ANTON)}) format('truetype')}}
@font-face{{font-family:'Thun Mono';font-weight:400;src:url(data:font/ttf;base64,{b64(F_MONO_R)}) format('truetype')}}
@font-face{{font-family:'Thun Mono';font-weight:600;src:url(data:font/ttf;base64,{b64(F_MONO_SB)}) format('truetype')}}
@font-face{{font-family:'Thun Serif';font-weight:600;src:url(data:font/ttf;base64,{b64(F_SPECTRAL)}) format('truetype')}}
"""


def design(week: dict, lang: str) -> str:
    assert lang == "en", "the Thunersee poster is English-only"
    usage = week["usage"]
    nov = usage["november"]

    rgb = load_crop()
    stones = detect_stones()
    assert len(stones) == N_STONES == 30
    days = sorted(nov["by_day"])
    assert len(days) == 30 and days[0] == "2026-11-01" and days[-1] == "2026-11-30"
    peak = max(nov["by_day"].values())
    fracs = [nov["by_day"][d] / peak for d in days]
    assert max(fracs) == 1.0

    base = shade(rgb)
    out = relight(rgb, base, stones, fracs)
    bg = _b64_jpeg(out)

    f_nov = wp.fmt(nov["agent_calls"], lang)
    f_week = wp.fmt(usage["agent_calls"], lang)
    f_added = wp.fmt(week["added"], lang)
    week_line = f"Week {week['week_no']} · 27.11.–3.12.2026"

    blue = "#1f2a63"
    css = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{position:relative;background:#0b1014;font-variant-numeric:lining-nums tabular-nums;
  -webkit-font-smoothing:antialiased}}
{_font_faces()}
.bg{{position:absolute;inset:0;width:{W}px;height:{H}px}}
.ax{{position:absolute;left:0;right:0;text-align:center;color:{blue}}}
.num{{font-family:'Thun Display',sans-serif;line-height:.84;letter-spacing:-.005em}}
.tag{{font-family:'Thun Mono',monospace;font-weight:600;letter-spacing:.17em}}
.nov{{top:34px}} .nov .num{{font-size:196px}} .nov .tag{{font-size:19px;margin-top:12px}}
.wk{{top:560px}} .wk .num{{font-size:132px}} .wk .tag{{font-size:16px;margin-top:10px}}
.dc{{top:742px}} .dc .num{{font-size:92px}} .dc .tag{{font-size:15px;margin-top:9px}}
.key{{position:absolute;left:0;right:0;top:946px;text-align:center;font-family:'Thun Serif',serif;
  font-style:italic;font-weight:600;font-size:23px;color:#f7e7c4;text-shadow:0 2px 14px rgba(0,0,0,.6)}}
.meta{{position:absolute;left:0;right:0;top:992px;text-align:center;font-family:'Thun Mono',monospace;
  color:rgba(240,232,214,.86);text-shadow:0 1px 8px rgba(0,0,0,.85)}}
.meta .wl{{font-weight:600;font-size:15px;letter-spacing:.08em}}
.meta .cr{{font-size:12px;margin-top:5px}}
.meta .url{{font-weight:600;font-size:15px;letter-spacing:.07em;margin-top:5px;color:#ffd98f}}
"""
    body = f"""<img class="bg" src="data:image/jpeg;base64,{bg}" alt="">
<div class="ax nov"><div class="num">{esc(f_nov)}</div><div class="tag">{esc(TAG_NOV)}</div></div>
<div class="ax wk"><div class="num">{esc(f_week)}</div><div class="tag">{esc(TAG_WEEK)}</div></div>
<div class="ax dc"><div class="num">{esc(f_added)}</div><div class="tag">{esc(TAG_DECISIONS)}</div></div>
<div class="key">{esc(KEY_LINE)}</div>
<div class="meta"><div class="wl">{esc(week_line)}</div><div class="cr">{esc(CREDIT)}</div>
<div class="url">opencaselaw.ch</div></div>"""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>{css}</style></head>
<body>{body}</body></html>"""
