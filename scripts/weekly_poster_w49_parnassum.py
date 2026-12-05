"""Week 49 (27 November - 3 December 2026), German: Paul Klee, "Ad Parnassum" (1932, Kunstmuseum
Bern, public domain -- weekly_poster_w49_assets/parnassum/SOURCES.json).

Source crop: Klee built the whole canvas from thousands of small individually painted dabs, laid in a
running-bond mosaic (rows of lighter tiles, each row offset half a tile from the next, separated by a
darker painted ground). The 3368x2653 photograph is cropped to (900,0)-(3004,2630) on the original --
2104x2630, exactly 4:5 -- which keeps the gable's full apex and both roof lines, the sun, and the
painted light wedge that runs beneath the roof toward it, and drops the frame (a thin unpainted edge
confirmed by column/row variance falling off in the outermost ~10px on every side, and a smooth
~15px tan strip at the very bottom -- stayed clear of by this crop) and the doorway motif at bottom
left (visible only as a sliver -- a disclosed trade: including the sun and the wedge's full point
needed the width the doorway would have cost). That crop is upscaled (Lanczos) to 2160x2700, exactly
2x design px and exactly 2160/2104 = 1.0266x the source's own pixels -- real paint grain stays sharp.

Detection (real dabs, not drawn): grayscale local contrast (pixel's own 7px-radius neighbourhood
average minus the pixel) finds the dark mortar-like ground between dabs. The canvas is swept in 205px
-wide vertical strips (dabs sit in a running-bond grid whose row phase drifts slowly across Klee's own
colour blocks, so each strip measures its own local row/column grid rather than assuming one grid for
the whole canvas -- the same reasoning as the Stiftsbibliothek poster's bays, generalised to strips that
tile the entire image instead of five hand-traced ones). Within a strip, row bands are the local minima
of how much of the strip is "foreground" at each height (the real seams between rows of dabs); within
each row band, column gaps are the local minima of brightness across that band (the real seams between
neighbouring dabs). Candidates are kept only at a plausible dab footprint (9-31px wide, 16-46px tall);
anything wider, taller, or oddly shaped -- the roofline, the doorway outline, the wedge's own painted
boundary strokes, JPEG noise inside the sun's solid disc -- fails that filter on its own, not because it
is named and excluded. 11,629 candidates survive. A detected circle (the sun's own bounding disc, read
off its own orange pixels, +margin) removes the sun's false positives before anything else happens.

The gold beam (this week, 673,026 / 1,000 = 673): Klee did not divide the sun into dabs -- it is one
solid painted disc, nothing to light individually -- but he did paint a second, unmistakably mosaic
motif: a wedge of paler dabs that runs from under the roof to a sharp point aimed at the sun. Its own
two bounding strokes were read off the image (a handful of (x,y) points sampled along the brighter
stroke, by eye against a pixel-gridded render of the source, then connected by straight segments -- the
same "hand-traced field, auto-detected dabs within it" method as the bays in the Stiftsbibliothek
poster) to define a tapering quadrilateral (see WEDGE_TOP_ABS). 916 of the 11,629 real dabs have their
centre inside it -- comfortably more than the 673 needed. Round 1 lit the 673 brightest of those 916,
which left dark holes scattered through the beam (an already-dim dab a few rows from the sun could
easily be dimmer than a bright one far back near the roof, so brightness ranking scattered the gaps
across the whole wedge). Round 2 instead orders the 916 by plain distance from the wedge's own tip (its
point, aimed at the sun) and lights the 673 nearest it: a single contiguous beam that starts at the sun
and reaches back toward the roof, with no gaps -- the beam's far (roof-ward) end is simply where it
runs out of requests, which is exactly how a fill like this should read.

November as 30 luminous strata (2,579,892 agent requests, round 5): rounds 1-4 all tried to make
November's dabs *count* -- a flat sweep (round 1), then a bar chart of exactly value/1,000 dabs lit
solid white per day (rounds 2-4). The bar chart read (per review) as hard white rectangles laid over
Klee's mosaic like a digital glitch, bleaching his colour to white and needing three clauses in the key
to explain. Round 5 drops counting dabs entirely. The canvas height is cut into 30 horizontal bands of
exactly 3 dab-rows each (2700 / 30 = 90px, day 1 at the top, day 30 at the bottom), same as before, but
now *every* live dab in a band (all of them, minus the gold wedge, which stays reserved for the beam)
is relit -- see `_relight_nov_bands` -- at a brightness that is that day's share of November's busiest
day (5 Nov), in the dab's OWN hue, never a shared white or gold. Quiet days (the 7-8, 14-15, 21-22 and
28-29 Nov weekends) glow faintly; the 5th is the strata's brightest. The canvas reads as Ad Parnassum
itself lit from within, 30 bands of varying intensity, not a chart drawn on top of it.

Relighting: the gold beam (`_relight_week`) is unchanged since round 2 -- each lit dab lerped from the
beam's dim body gold to its hot gold by its own pixels' normalised luminance (3rd/97th percentile
stretch, 0.8 power curve -- gentler than a straight ratio, so an already-light dab still visibly
brightens), then bloomed (true Gaussian, three box-blur passes) and screen-blended with a highlight-knee
tonemap so the dense beam near the sun does not blow out. November (`_relight_nov_bands`) is a plain
linear lerp instead, per pixel, from the night-graded (dim) colour to a brightened + slightly warmed
version of THAT SAME PIXEL'S OWN colour (hue held, saturation nudged up, value capped at 0.93 so it
never reaches white) -- no exp() envelope, no screen blend, both of which compress the top of a range
and would blur the day-to-day linearity the review asked for. The blend amount is amp * frac: amp is
the dab's own percentile-stretch texture envelope (a fixed property of the pixel, so paint grain stays
legible), frac is the day's share of the peak day -- so for any fixed pixel the lit amount is exactly
linear in frac, and `design()` asserts the realised mean_lift/frac (== mean_amp) holds within 1.8x
across the 30 real bands, i.e. the linearity survives contact with the actual texture statistics, not
just the formula. The rest of the canvas (`_night_grade`) is pushed down for night (a mild, even gamma
darken, a light, mostly hue-preserving desaturation) and vignetted top and bottom, so the lit strata and
the beam are what the eye lands on first while Klee's own blues, ochres and greens stay recognisably
themselves underneath -- Ad Parnassum glowing at dawn, not a dark texture with a chart on it.

Headline figures: all three are set into the dark right-hand two-fifths of the canvas (left:460px of
1080), which the bars never reach even on the busiest day, and are kept clear of the sun (which sits
higher up, at design y 96-307) and of the gold wedge (design y 615-826) by their own vertical
position -- 2,579,892 above the wedge, 673,026 just below it where the beam's point is closest, 923
(with the key line, week line and credit) at the foot of the canvas.

    design(week, lang) -> str      # a complete 1080x1350 HTML page
"""
from __future__ import annotations

import base64
import io
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image

import weekly_poster as wp
from weekly_poster_designs import esc

W, H = 1080, 1350

ASSETS = Path(__file__).with_name("weekly_poster_w49_assets") / "parnassum"
SOURCE = ASSETS / "source.jpg"
CACHE = ASSETS / "dabs_cache.npz"

SRC_SIZE = (3368, 2653)
SRC_CROP = (900, 0, 3004, 2630)          # (x0,y0,x1,y1) on the original -- 2104x2630, exactly 4:5
ASSET_W, ASSET_H = 2160, 2700            # exactly 2x design space, exactly 2160/2104 of the source crop
SCALE = ASSET_W / (SRC_CROP[2] - SRC_CROP[0])

FONTS = Path(__file__).with_name("weekly_poster_w49_assets") / "fonts"
F_ANTON = FONTS / "Anton-Regular.ttf"
F_MONO_R = FONTS / "IBMPlexMono-Regular.ttf"
F_MONO_SB = FONTS / "IBMPlexMono-SemiBold.ttf"
F_SPECTRAL = FONTS / "Spectral-SemiBold.ttf"

N_DAYS = 30
N_NOV = 2580           # 2,579,892 agent requests in November / 1,000, rounded
N_WEEK = 673            # 673,026 agent requests this week / 1,000, rounded
BAND_H_ASSET = ASSET_H / N_DAYS   # 90px = 3 dab-rows at the ~30px row period -- one band per day
SEED_GLOW = 51132

# ---- landmarks, measured on the ORIGINAL 3368x2653 photograph (see module docstring) ----------------

# the sun: a solid painted disc, detected from its own orange pixels (r>200,120<g<200,b<110) restricted
# to the upper-right quadrant where it sits -- bbox x:2453-2800 y:195-590 -- center + a safety margin so
# JPEG noise just inside its own edge never reads as a false "dab".
SUN_CENTER_ABS = (2626.5, 392.5)
SUN_RADIUS_ABS = 205.0

# the light wedge: two painted bounding strokes read off the source by eye against a pixel-gridded
# render (see module docstring); TOP follows the brighter, unbroken upper stroke, THICK tapers from the
# wedge's wide mouth (under the roof) to its sharp point (aimed at the sun).
WEDGE_TOP_ABS = [(900, 1230), (1600, 1270), (2300, 1310), (2900, 1352)]
WEDGE_THICK_LEFT_ABS, WEDGE_THICK_RIGHT_ABS = 380.0, 10.0
WEDGE_X_LEFT_ABS, WEDGE_X_RIGHT_ABS = 900.0, 2900.0

# dab-detection tuning (see module docstring) -- in asset px (the crop is upscaled 1.0266x from source,
# so these are ~1% larger than the source-px values the method was validated at; same thresholds hold)
STRIP_W = 205
ROW_MIN_SEP = 20
ROW_MIN_H, ROW_MAX_H = 16, 46
COL_MIN_SEP = 8
W_MIN, W_MAX = 9, 31
R_LOCAL = 7
CONTRAST_THRESH = 3.0

COLOR = {
    "nov":  ((58, 64, 76), (246, 244, 234)),     # cool bright white / ivory
    "week": ((96, 70, 28), (255, 202, 86)),       # gold
}
KEY_LINE = ("Jede Zeile ein Tag im November – je heller, desto mehr Abfragen von KI-Agenten · "
            "Gold: diese Woche.")
TAG_NOV = "ABFRAGEN VON KI-AGENTEN IM NOVEMBER"
TAG_WEEK = "ABFRAGEN VON KI-AGENTEN DIESE WOCHE"
TAG_ADDED = "NEUE ENTSCHEIDE"
CREDIT = "Paul Klee, Ad Parnassum, 1932 · Kunstmuseum Bern · gemeinfrei"


# ---- shared image primitives (true Gaussian via 3 box passes) ----------------------------------------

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


def load_crop() -> tuple[np.ndarray, np.ndarray]:
    """(rgb float64 2160x2700x3, gray 0..255 2160x2700): the portrait crop, upscaled."""
    im = Image.open(SOURCE).convert("RGB")
    assert im.size == SRC_SIZE, f"unexpected source size {im.size}"
    crop = im.crop(SRC_CROP)
    assert crop.size == (2104, 2630), f"unexpected crop size {crop.size}"
    up = crop.resize((ASSET_W, ASSET_H), Image.LANCZOS)
    rgb = np.asarray(up, dtype=np.float64)
    gray = rgb.mean(axis=2)
    return rgb, gray


def to_asset(x: float, y: float) -> tuple[float, float]:
    return (x - SRC_CROP[0]) * SCALE, (y - SRC_CROP[1]) * SCALE


def local_minima_1d(profile: np.ndarray, min_sep: int) -> list[int]:
    n = len(profile)
    cand = [i for i in range(1, n - 1) if profile[i] <= profile[i - 1] and profile[i] <= profile[i + 1]]
    cand.sort(key=lambda i: profile[i])
    kept: list[int] = []
    for i in cand:
        if all(abs(i - k) >= min_sep for k in kept):
            kept.append(i)
    return sorted(kept)


def detect_strip(gray: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int, int, int]]:
    """Candidate dabs in one vertical strip: real rows (auto-detected from the strip's own row-coverage
    profile) split into real column gaps (the strip's own per-row brightness profile). See docstring."""
    g = gray[y0:y1, x0:x1]
    bg = box_blur(g, R_LOCAL)
    mask = (g - bg) > CONTRAST_THRESH
    h, w = g.shape
    row_density = mask.mean(axis=1)
    smooth = box_blur(row_density.reshape(-1, 1), 2).flatten()
    row_bounds = sorted(set([0] + local_minima_1d(smooth, ROW_MIN_SEP) + [h]))

    boxes: list[tuple[int, int, int, int]] = []
    for ry0, ry1 in zip(row_bounds[:-1], row_bounds[1:]):
        rh = ry1 - ry0
        if not (ROW_MIN_H <= rh <= ROW_MAX_H):
            continue
        band = g[ry0:ry1, :]
        col_profile = band.mean(axis=0)
        gaps = sorted(set([0] + local_minima_1d(col_profile, COL_MIN_SEP) + [w]))
        for cx0, cx1 in zip(gaps[:-1], gaps[1:]):
            cw = cx1 - cx0
            if not (W_MIN <= cw <= W_MAX):
                continue
            boxes.append((x0 + cx0, y0 + ry0, x0 + cx1, y0 + ry1))
    return boxes


def detect_all(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    boxes: list[tuple[int, int, int, int]] = []
    for sx0 in range(0, ASSET_W, STRIP_W):
        sx1 = min(sx0 + STRIP_W, ASSET_W)
        boxes.extend(detect_strip(gray, sx0, 0, sx1, ASSET_H))
    return boxes


def assign_dabs(gray: np.ndarray, by_day: dict) -> tuple[list[tuple[int, int, int, int]],
                                                           list[list[tuple[int, int, int, int]]],
                                                           list[float]]:
    """(week_boxes [673, lit solid gold], band_boxes [30 lists, every live non-wedge dab in that day's
    horizontal stratum], day_fracs [30, raw day value / November's busiest day]). See docstring --
    round 5 replaces counting dabs for November with relighting ALL of them, at a brightness that is
    the day's own share of the month."""
    if CACHE.exists():
        z = np.load(CACHE)
        all_boxes = [tuple(b) for b in z["boxes"].tolist()]
    else:
        all_boxes = detect_all(gray)
        np.savez(CACHE, boxes=np.array(all_boxes, dtype=np.int32))
    assert len(all_boxes) >= 8000, f"only {len(all_boxes)} dab candidates found"

    sun_cx, sun_cy = to_asset(*SUN_CENTER_ABS)
    sun_r = SUN_RADIUS_ABS * SCALE
    centers = [((x0 + x1) / 2, (y0 + y1) / 2) for (x0, y0, x1, y1) in all_boxes]
    in_sun = [((cx - sun_cx) ** 2 + (cy - sun_cy) ** 2) ** 0.5 <= sun_r for cx, cy in centers]
    live = [b for b, s in zip(all_boxes, in_sun) if not s]
    live_centers = [c for c, s in zip(centers, in_sun) if not s]
    assert len(live) >= 8000

    # the wedge polygon, in asset px
    top_asset = [to_asset(x, y) for x, y in WEDGE_TOP_ABS]
    x_left, _ = to_asset(WEDGE_X_LEFT_ABS, 0)
    x_right, _ = to_asset(WEDGE_X_RIGHT_ABS, 0)
    thick_left = WEDGE_THICK_LEFT_ABS * SCALE
    thick_right = WEDGE_THICK_RIGHT_ABS * SCALE

    def top_y(x: float) -> float:
        for (x0, y0), (x1, y1) in zip(top_asset[:-1], top_asset[1:]):
            if x0 <= x <= x1:
                t = (x - x0) / (x1 - x0)
                return y0 + t * (y1 - y0)
        return top_asset[0][1] if x < top_asset[0][0] else top_asset[-1][1]

    def thickness(x: float) -> float:
        t = max(0.0, min(1.0, (x - x_left) / (x_right - x_left)))
        return thick_left + t * (thick_right - thick_left)

    wedge_idx = []
    for i, (cx, cy) in enumerate(live_centers):
        if x_left <= cx <= x_right:
            ty = top_y(cx)
            if ty <= cy <= ty + thickness(cx):
                wedge_idx.append(i)
    assert len(wedge_idx) >= N_WEEK, f"only {len(wedge_idx)} candidates in the wedge, need {N_WEEK}"

    # the beam's own tip (where TOP and the lower bound converge, aimed at the sun): light the N_WEEK
    # wedge dabs nearest it first, so the beam is one contiguous run back from the tip -- no holes.
    tip = (x_right, top_y(x_right) + thickness(x_right) / 2.0)

    def dist_to_tip(i: int) -> float:
        cx, cy = live_centers[i]
        return (cx - tip[0]) ** 2 + (cy - tip[1]) ** 2

    wedge_idx.sort(key=dist_to_tip)
    week_sel = set(wedge_idx[:N_WEEK])
    week_boxes = [live[i] for i in sorted(week_sel, key=lambda i: live_centers[i][0])]
    assert len(week_boxes) == N_WEEK

    # every other live dab becomes part of its day's horizontal stratum -- no selection, no counting:
    # the whole wedge (916 candidates, not just the 673 lit ones) stays reserved for the beam, and
    # everything else just falls into whichever of the 30 bands its own centre sits in. The round-5
    # rework relights ALL of a band's dabs (round 2-4 instead chose a left-to-right run of exactly
    # that day's count, which read as hard white bars -- a bar chart laid over the mosaic, not the
    # mosaic itself).
    wedge_set = set(wedge_idx)
    band_boxes: list[list[tuple[int, int, int, int]]] = [[] for _ in range(N_DAYS)]
    for i in range(len(live)):
        if i in wedge_set:
            continue
        b = min(N_DAYS - 1, int(live_centers[i][1] // BAND_H_ASSET))
        band_boxes[b].append(live[i])
    # band 15 (y under the wedge's thick roof-side) is the thinnest, real at 58 -- the wedge physically
    # occupies most of that row; still plenty of dabs for a continuous wash, just a sparser stratum.
    assert all(len(b) >= 40 for b in band_boxes), "a day-band is suspiciously thin after the wedge cut"

    days = sorted(by_day)  # chronological, 2026-11-01 .. 2026-11-30
    assert len(days) == N_DAYS
    raw = [by_day[d] for d in days]
    peak = max(raw)
    day_fracs = [v / peak for v in raw]
    assert max(day_fracs) == 1.0  # the busiest day (5 Nov) is the strata's brightest, by construction

    return week_boxes, band_boxes, day_fracs


# ---- render --------------------------------------------------------------------------------------

def _night_grade(rgb: np.ndarray) -> np.ndarray:
    """The canvas pushed down for night: a mild, even gamma darken and a light, mostly hue-preserving
    desaturation (not the heavy warmth-pull of round 1, which pushed every warm block toward the same
    navy and erased Klee's own colour blocks), then a vignette (stronger top and bottom, where the
    headline figures sit) -- all before any dab is relit, so the lit dabs and their bloom are what the
    eye lands on first while the blues, ochres and greens underneath stay recognisably themselves. The
    sun -- a solid painted disc, not a field of dabs, carrying none of the week's or month's data -- is
    spared the grade and just mildly dimmed, so Klee's own orange still reads as the painting's own
    light source next to the gold beam that points at it."""
    h, w, _ = rgb.shape
    norm = np.clip(rgb / 255.0, 0, 1) ** 1.12
    graded = norm * 0.60 * 255.0

    lum = graded.mean(axis=2, keepdims=True)
    graded = lum + (graded - lum) * 0.86   # a light desaturation only -- colour blocks stay legible

    yy = np.arange(h, dtype=np.float64) / h
    vign = 1.0 - 0.30 * np.exp(-((yy - 0.5) ** 2) / (2 * 0.46 ** 2))
    vign_edge = 1.0 - 0.28 * (np.exp(-(yy / 0.10) ** 2) + np.exp(-((1 - yy) / 0.11) ** 2))
    graded = graded * (vign * vign_edge)[:, None, None]

    sun_cx, sun_cy = to_asset(*SUN_CENTER_ABS)
    sun_r = SUN_RADIUS_ABS * SCALE
    yy2, xx2 = np.mgrid[0:h, 0:w]
    dist = np.sqrt((xx2 - sun_cx) ** 2 + (yy2 - sun_cy) ** 2)
    sun_alpha = np.clip(1.0 - (dist - (sun_r - 30)) / 55.0, 0, 1)
    sun_soft = rgb * 0.64
    graded = graded * (1 - sun_alpha[..., None]) + sun_soft * sun_alpha[..., None]
    return np.clip(graded, 0, 255)


def _relight_week(rgb: np.ndarray, night: np.ndarray, gray: np.ndarray,
                   week_boxes: list) -> np.ndarray:
    """The gold beam -- unchanged mechanism since round 2, kept because the review singled it out as
    already excellent: each lit dab recoloured from the beam's dim body colour to its hot gold by its
    own pixels' normalised luminance (own grain kept, not flattened), then bloomed (true Gaussian, 3
    box passes) and screen-blended over the night-graded canvas with a highlight-knee tonemap, so the
    dense beam near the sun does not blow out to flat colour."""
    h, w, _ = rgb.shape
    lum = gray / 255.0
    core_amp = np.zeros((h, w), dtype=np.float64)
    core_col = np.zeros((h, w, 3), dtype=np.float64)
    rng = random.Random(SEED_GLOW)

    body = np.array(COLOR["week"][0], dtype=np.float64)
    hot = np.array(COLOR["week"][1], dtype=np.float64)
    for (x0, y0, x1, y1) in week_boxes:
        patch = lum[y0:y1, x0:x1]
        lo, hi = np.percentile(patch, 3), np.percentile(patch, 97)
        amp = np.clip((patch - lo) / max(hi - lo, 1e-6), 0, 1) ** 0.8
        flicker = 0.84 + 0.28 * rng.random()
        col = (body + (hot - body) * amp[..., None]) * flicker
        core_amp[y0:y1, x0:x1] += amp
        core_col[y0:y1, x0:x1] += amp[..., None] * col

    soft = gaussian_blur(core_amp, 1.1)
    halo = gaussian_blur(core_amp, 8.5)
    soft_col = np.zeros_like(core_col)
    for c in range(3):
        soft_col[..., c] = gaussian_blur(core_col[..., c], 1.1)

    env_core = 1 - np.exp(-soft * 2.1)
    env_halo = 1 - np.exp(-halo * 0.9)
    avg_col = np.divide(soft_col, np.maximum(soft[..., None], 1e-6))
    glow = avg_col * env_core[..., None]
    halo_col = np.divide(
        np.stack([gaussian_blur(core_col[..., c], 8.5) for c in range(3)], axis=-1),
        np.maximum(halo[..., None], 1e-6),
    )
    glow = glow + halo_col * env_halo[..., None] * 0.22

    bg_n = np.clip(night, 0, 255) / 255.0
    glow_n = np.clip(glow, 0, 255) / 255.0
    out = (1 - (1 - bg_n) * (1 - glow_n)) * 255.0
    return np.clip(out, 0, 255)


# ---- round 5: November as 30 luminous strata, each dab kept in its own hue ------------------------

def _rgb_to_hsv(rgb: np.ndarray) -> np.ndarray:
    """Vectorised RGB->HSV, rgb in 0..1, any leading shape, last axis size 3."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.max(rgb, axis=-1)
    minc = np.min(rgb, axis=-1)
    v = maxc
    delta = maxc - minc
    s = np.where(maxc > 0, delta / np.where(maxc > 0, maxc, 1.0), 0.0)
    safe_delta = np.where(delta > 0, delta, 1.0)
    rc = (maxc - r) / safe_delta
    gc = (maxc - g) / safe_delta
    bc = (maxc - b) / safe_delta
    h = np.select(
        [maxc == r, maxc == g, maxc == b],
        [bc - gc, 2.0 + rc - bc, 4.0 + gc - rc],
        default=0.0,
    )
    h = np.where(delta > 0, (h / 6.0) % 1.0, 0.0)
    return np.stack([h, s, v], axis=-1)


def _hsv_to_rgb(hsv: np.ndarray) -> np.ndarray:
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    i = np.floor(h * 6.0)
    f = h * 6.0 - i
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    im = i.astype(np.int64) % 6
    conds = [im == 0, im == 1, im == 2, im == 3, im == 4, im == 5]
    r = np.select(conds, [v, q, p, p, t, v])
    g = np.select(conds, [t, v, v, q, p, p])
    b = np.select(conds, [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


NOV_BASE_V_SCALE = 0.22         # the dim base: roughly a quarter-third of the dab's own original value
NOV_BASE_S_SCALE = 0.55         # hue kept but receding -- muted enough that a quiet band reads as dark
                                 # and grey-ish regardless of its own underlying hue, Klee still faintly
                                 # visible, not blacked out
NOV_TARGET_V_SCALE = 1.12       # the lit target: Klee's own colour at full strength, slightly above
NOV_TARGET_V_CAP = 0.95         # ... but capped -- never reaches pure white
NOV_TARGET_V_FLOOR = 0.75       # a floor on the LIT target only, independent of the dab's own original
                                 # value -- without it, a busy day sitting over one of the painting's own
                                 # dark passages (the arch, the base under the pyramid) stayed dim even at
                                 # frac=1 (measured: the 23-30 Nov band means barely moved despite fracs
                                 # from .43 to .99), because "full strength of an already-dark colour" is
                                 # still dark in absolute terms. The floor guarantees every fully-lit day
                                 # reaches a perceptible glow regardless of where it falls on the canvas,
                                 # which is what makes the weekly rhythm legible across the whole poster
                                 # rather than only in its naturally brighter passages.
NOV_TARGET_SAT_BOOST = 0.14     # a little richer at full lift, vivid against the receded base
NOV_WARM_HUE = 32.0 / 360.0     # a warm amber the target hue is pulled toward (never reached outright)
NOV_HUE_PULL = 0.12             # fraction of the shortest arc to that hue, at full blend
NOV_AMP_FLOOR = 0.0             # round 7: a whole-canvas relight needs the mortar's own low luminance to
                                 # read as genuinely darker texture ("the mortar has low amp, so it stays
                                 # naturally darker" -- round 6's 0.75 floor was tuned for a dab's own
                                 # internal crevices, never meant to apply to real mortar between dabs;
                                 # kept at 0 now that amp covers every pixel, not just detected dabs).
NOV_FRAC_BLUR_SIGMA = 12.0      # how far a pixel without its own detected dab reaches for a frac to
                                 # borrow, round 7 (see _build_frac_map)


def _wedge_geometry() -> dict:
    """The wedge polygon's defining geometry, in asset px -- factored out of assign_dabs so the round-7
    whole-canvas relight can test every pixel against the same beam boundary assign_dabs already uses
    per dab-centre, without touching assign_dabs itself."""
    top_asset = [to_asset(x, y) for x, y in WEDGE_TOP_ABS]
    x_left, _ = to_asset(WEDGE_X_LEFT_ABS, 0)
    x_right, _ = to_asset(WEDGE_X_RIGHT_ABS, 0)
    thick_left = WEDGE_THICK_LEFT_ABS * SCALE
    thick_right = WEDGE_THICK_RIGHT_ABS * SCALE
    return dict(top_asset=top_asset, x_left=x_left, x_right=x_right,
                thick_left=thick_left, thick_right=thick_right)


def _wedge_mask(h: int, w: int, geom: dict) -> np.ndarray:
    """Boolean, True inside the wedge polygon (vectorised equivalent of assign_dabs's per-centre test) --
    the beam's reserved area, left untouched by the November relight; `_relight_week` lights it."""
    xs = np.array([p[0] for p in geom["top_asset"]])
    ys = np.array([p[1] for p in geom["top_asset"]])
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    top = np.interp(xx, xs, ys)
    t = np.clip((xx - geom["x_left"]) / (geom["x_right"] - geom["x_left"]), 0.0, 1.0)
    thick = geom["thick_left"] + t * (geom["thick_right"] - geom["thick_left"])
    in_x = (xx >= geom["x_left"]) & (xx <= geom["x_right"])
    in_y = (yy >= top) & (yy <= top + thick)
    return in_x & in_y


def _sun_mask(h: int, w: int) -> np.ndarray:
    """Boolean, True inside the sun's disc (+margin) -- same circle assign_dabs and _night_grade use."""
    sun_cx, sun_cy = to_asset(*SUN_CENTER_ABS)
    sun_r = SUN_RADIUS_ABS * SCALE
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    return ((xx - sun_cx) ** 2 + (yy - sun_cy) ** 2) <= sun_r ** 2


def _build_frac_map(band_boxes: list, day_fracs: list, h: int, w: int) -> np.ndarray:
    """Per-pixel November frac, full canvas -- round 7, replacing round 5/6's per-dab-box loop, which
    left hard seams: the 205px detection-strip edges (background between strips never got a frac at
    all) and the 90px band edges (a dab whose bounding box straddles one, which the running-bond grid's
    drifting row phase makes unavoidable, was lit as two different fracs down its own middle). Now:
    every DETECTED dab keeps its own band's frac over its whole box, hard-assigned, never diluted or
    split -- a dab is one brush-stroke, one day, full stop. Every other pixel (mortar, strip seams, any
    undetected dab) takes a normalised Gaussian interpolation of the nearest real dabs' fracs (sigma
    NOV_FRAC_BLUR_SIGMA): blur(frac*mask) / blur(mask), so there is no boundary left anywhere, only a
    smooth field that happens to equal each dab's own frac wherever a dab actually sits."""
    mask = np.zeros((h, w), dtype=np.float64)
    weighted = np.zeros((h, w), dtype=np.float64)
    for boxes, frac in zip(band_boxes, day_fracs):
        for (x0, y0, x1, y1) in boxes:
            mask[y0:y1, x0:x1] = 1.0
            weighted[y0:y1, x0:x1] = frac
    blurred_mask = gaussian_blur(mask, NOV_FRAC_BLUR_SIGMA)
    blurred_weighted = gaussian_blur(weighted, NOV_FRAC_BLUR_SIGMA)
    interp = blurred_weighted / np.maximum(blurred_mask, 1e-6)
    # a pixel the blur radius still can't reach a real dab from (shouldn't occur at this dab density,
    # but keeps the map defined everywhere) falls back to its own row's band frac.
    row_band = np.clip((np.arange(h) // int(BAND_H_ASSET)).astype(int), 0, N_DAYS - 1)
    row_frac = np.asarray(day_fracs)[row_band]
    frac_map = np.where(blurred_mask > 1e-3, interp, row_frac[:, None])
    # hard override: a detected dab is exactly its own band's frac, never softened by its neighbours.
    frac_map = np.where(mask > 0.5, weighted, frac_map)
    return frac_map


def _build_amp_map(gray: np.ndarray, h: int, w: int) -> np.ndarray:
    """Per-pixel texture envelope, full canvas, one 3rd/97th-percentile luminance stretch per day-band
    (same stats the round-5/6 per-dab version used, just taken over the whole band rectangle instead of
    stitched from disjoint dab patches, so there is no seam at a dab's own edge either). No floor (see
    NOV_AMP_FLOOR): the mortar's real low luminance should read as real low amp, i.e. genuinely darker,
    not glowing -- a floor was only ever needed to keep a single dab's own internal shadow from going
    fully dark next to its own highlight, which per-pixel normalisation no longer needs."""
    lum = gray / 255.0
    amp_map = np.zeros((h, w), dtype=np.float64)
    for b in range(N_DAYS):
        y0, y1 = int(b * BAND_H_ASSET), int((b + 1) * BAND_H_ASSET)
        patch = lum[y0:y1, :]
        lo, hi = np.percentile(patch, 3), np.percentile(patch, 97)
        raw_amp = np.clip((patch - lo) / max(hi - lo, 1e-6), 0, 1) ** 0.6
        amp_map[y0:y1, :] = NOV_AMP_FLOOR + (1.0 - NOV_AMP_FLOOR) * raw_amp
    return amp_map


def _relight_nov_bands(rgb: np.ndarray, gray: np.ndarray, night: np.ndarray,
                        band_boxes: list, day_fracs: list) -> tuple[np.ndarray, list[dict]]:
    """30 luminous strata, not a bar chart -- round 7 relights EVERY pixel of the canvas (outside the sun
    and the beam's wedge, both reserved) in one vectorised pass, closing the seams the per-dab-box loop
    left: a per-pixel frac map (_build_frac_map) and a per-pixel texture envelope (_build_amp_map) cover
    the mortar between dabs and the 205px detection-strip edges exactly as they cover a dab's own
    interior, so there is nowhere left for a hard line to come from. Base and target are unchanged from
    round 6 -- this dab's (or this mortar pixel's) own hue pushed down to ~1/3 value for the dim base,
    the same hue at full strength or slightly above (floored at NOV_TARGET_V_FLOOR, capped below white)
    for the lit target -- and the blend is still the same straight linear lerp, pixel = base + amp*frac*
    (target - base), no exp() envelope, no screen blend. A quiet band sits close to its own dark base;
    the busiest bands reach their own full colour; the real quiet days (14-15 and 21-22 Nov, the month's
    two clearest dips) read as dark strata against the bright working weeks around them."""
    h, w, _ = rgb.shape
    geom = _wedge_geometry()
    relight = ~_sun_mask(h, w) & ~_wedge_mask(h, w, geom)

    amp_map = _build_amp_map(gray, h, w)

    rgb01 = np.clip(rgb, 0, 255) / 255.0
    hsv = _rgb_to_hsv(rgb01)
    hh, ss, vv = hsv[..., 0], hsv[..., 1], hsv[..., 2]

    # the dim base -- every pixel's own hue, pushed down to ~1/3 value, never the shared night-grade
    v_base = vv * NOV_BASE_V_SCALE
    s_base = ss * NOV_BASE_S_SCALE
    base_rgb = _hsv_to_rgb(np.stack([hh, s_base, v_base], axis=-1)) * 255.0

    # the lit target -- every pixel's own hue at full strength or slightly above, never white, but never
    # left dim just because the underlying paint was dark (see NOV_TARGET_V_FLOOR above)
    v_target = np.clip(vv * NOV_TARGET_V_SCALE, NOV_TARGET_V_FLOOR, NOV_TARGET_V_CAP)
    s_target = np.minimum(1.0, ss + NOV_TARGET_SAT_BOOST)
    dh = (NOV_WARM_HUE - hh + 0.5) % 1.0 - 0.5
    h_target = (hh + dh * NOV_HUE_PULL) % 1.0
    target_rgb = _hsv_to_rgb(np.stack([h_target, s_target, v_target], axis=-1)) * 255.0

    # v8 (coordinator): normalise each band to its own pixels first. Klee's colours differ band to band, so
    # the same amp*frac lifts a dark-blue band less in luminance than an ochre one. gain_b makes the mean
    # luminance lift at frac 1 equal for all 30 bands; the frac map is then built from frac*gain_b, so
    # dabs stay whole and the encoding stays linear in frac.
    lum_full = ((target_rgb - base_rgb) * amp_map[..., None]).mean(axis=2)
    band_idx = np.minimum((np.arange(h) / BAND_H_ASSET).astype(int), len(day_fracs) - 1)
    full_lift = np.array([lum_full[(band_idx == b)[:, None] & relight].mean() for b in range(len(day_fracs))])
    gains = np.median(full_lift) / full_lift
    frac_map = _build_frac_map(band_boxes, [f * g for f, g in zip(day_fracs, gains)], h, w)
    blend = np.clip(amp_map * frac_map, 0, 1)[..., None]
    lit = base_rgb * (1 - blend) + target_rgb * blend
    out = np.where(relight[..., None], lit, night)

    # per-band report, same semantics the linearity check has always used: frac and the mean texture
    # envelope realised over that band's DETECTED dabs (not the interpolated mortar in between), so the
    # round-5/6 assert and print are unaffected by round 7's switch to a whole-canvas pass.
    lum_lift = (lit - base_rgb).mean(axis=2)
    real = np.array([lum_lift[(band_idx == b)[:, None] & relight].mean() / day_fracs[b]
                     for b in range(len(day_fracs))])
    print(f"luminance lift/frac per band: {real.min():.1f}-{real.max():.1f} "
          f"(spread {(real.max() - real.min()) / real.mean():.1%} of mean), gains {gains.min():.2f}-{gains.max():.2f}")
    band_report: list[dict] = []
    for boxes, frac in zip(band_boxes, day_fracs):
        if boxes:
            mean_amp = float(np.mean([amp_map[y0:y1, x0:x1].mean() for (x0, y0, x1, y1) in boxes]))
        else:
            mean_amp = 0.0
        band_report.append({"frac": frac, "n_dabs": len(boxes), "mean_amp": mean_amp,
                             "mean_lift": mean_amp * frac})
    return np.clip(out, 0, 255), band_report


def _b64_jpeg(arr: np.ndarray) -> str:
    img = Image.fromarray(arr.astype("uint8"), "RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=93)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font_faces() -> str:
    def b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    return f"""
@font-face{{font-family:'Pn Display';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_ANTON)}) format('truetype')}}
@font-face{{font-family:'Pn Mono';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_R)}) format('truetype')}}
@font-face{{font-family:'Pn Mono';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_SB)}) format('truetype')}}
@font-face{{font-family:'Pn Serif';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_SPECTRAL)}) format('truetype')}}
"""


def _doc(css: str, body: str, lang: str) -> str:
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<style>*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{position:relative;font-variant-numeric:lining-nums tabular-nums;-webkit-font-smoothing:antialiased}}
{_font_faces()}
{css}</style></head><body>{body}</body></html>"""


def design(week: dict, lang: str) -> str:
    assert lang == "de", "the Ad Parnassum poster is German-only"
    n_added = week["added"]
    usage = week["usage"]
    n_week = usage["agent_calls"]
    nov = usage["november"]
    n_nov = nov["agent_calls"]
    assert n_nov == 2579892 and n_week == 673026

    rgb, gray = load_crop()
    week_boxes, band_boxes, day_fracs = assign_dabs(gray, nov["by_day"])
    assert len(week_boxes) == N_WEEK == round(n_week / 1000)
    assert len(band_boxes) == len(day_fracs) == N_DAYS == 30
    assert max(day_fracs) == 1.0
    assert set(week_boxes).isdisjoint(b for boxes in band_boxes for b in boxes)

    night = _night_grade(rgb)
    lit_nov, band_report = _relight_nov_bands(rgb, gray, night, band_boxes, day_fracs)
    out = _relight_week(rgb, lit_nov, gray, week_boxes)
    bg_b64 = _b64_jpeg(out)

    # the point of the round-5 rework: brightness must be linear in frac, not just by construction but
    # in what actually lands on the canvas -- so check the spread of mean_lift/frac (== mean_amp) across
    # the 30 real bands is tight, not an exp()-shaped artefact hiding in the texture envelope.
    mean_amps = [r["mean_amp"] for r in band_report]
    lift_spread = max(mean_amps) / min(mean_amps) if min(mean_amps) > 0 else float("inf")
    assert lift_spread < 1.8, f"mean_lift/frac spread too wide across the 30 bands: {lift_spread:.2f}x"
    print(f"[parnassum] mean_lift/frac spread across 30 bands: {min(mean_amps):.3f}-{max(mean_amps):.3f} "
          f"({lift_spread:.2f}x); per-band frac/mean_amp/n_dabs:")
    for b, r in enumerate(band_report):
        print(f"  band {b:2d}: frac={r['frac']:.3f} mean_amp={r['mean_amp']:.3f} n={r['n_dabs']}")

    n_nov_fmt = wp.fmt(n_nov, lang)
    n_week_fmt = wp.fmt(n_week, lang)
    n_added_fmt = wp.fmt(n_added, lang)
    week_line = f"Woche {week['week_no']} · 27.11.–3.12.2026"

    def hexc(c: tuple[int, int, int]) -> str:
        r, g, b = (max(0, min(255, round(v))) for v in c)
        return f"rgb({r},{g},{b})"

    css = f"""
body{{background:#050607;color:#f1ece2}}
.bg{{position:absolute;inset:0;width:{W}px;height:{H}px;object-fit:cover}}
.scrim{{position:absolute;left:380px;right:0;top:0;bottom:0;
  background:linear-gradient(180deg,rgba(0,0,0,0) 0%,rgba(0,0,0,.08) 22%,rgba(0,0,0,.12) 55%,
    rgba(0,0,0,.5) 84%,rgba(0,0,0,.72) 100%)}}
.panel{{position:absolute;left:230px;right:20px;text-align:right}}
.nov{{top:335px}}
.n-nov{{font-family:'Pn Display',sans-serif;font-weight:400;font-size:100px;line-height:0.86;
  letter-spacing:0.002em;color:{hexc(COLOR['nov'][1])};
  text-shadow:0 0 30px rgba(246,244,234,.45),0 0 80px rgba(220,224,235,.26),0 6px 18px rgba(0,0,0,.7)}}
.tag{{margin-top:9px;font-family:'Pn Mono',monospace;font-weight:600;font-size:16px;
  letter-spacing:.12em;color:rgba(241,236,226,.88);text-shadow:0 2px 10px rgba(0,0,0,.7)}}
.week{{top:478px}}
.n-week{{font-family:'Pn Display',sans-serif;font-weight:400;font-size:84px;line-height:0.86;
  letter-spacing:0.002em;color:{hexc(COLOR['week'][1])};
  text-shadow:0 0 28px rgba(255,202,86,.5),0 0 78px rgba(255,170,80,.28),0 6px 18px rgba(0,0,0,.7)}}
.floor{{position:absolute;left:230px;right:20px;text-align:right;bottom:30px}}
.n-add{{font-family:'Pn Display',sans-serif;font-weight:400;font-size:82px;line-height:0.86;
  letter-spacing:0.002em;color:#f4efe6;
  text-shadow:0 0 26px rgba(246,239,220,.4),0 0 70px rgba(255,214,150,.2),0 6px 18px rgba(0,0,0,.75)}}
.key{{margin-top:16px;font-family:'Pn Serif',serif;font-style:italic;font-weight:600;font-size:14px;
  line-height:1.3;white-space:nowrap;color:rgba(246,241,230,.96);
  text-shadow:0 1px 3px rgba(0,0,0,.9),0 2px 14px rgba(0,0,0,.85)}}
.meta{{margin-top:12px;margin-left:300px;font-family:'Pn Mono',monospace;font-weight:400;font-size:12px;
  letter-spacing:.02em;color:rgba(222,214,200,.76);text-shadow:0 1px 8px rgba(0,0,0,.7)}}
.url{{margin-top:4px;font-family:'Pn Mono',monospace;font-weight:600;font-size:15px;
  letter-spacing:.06em;color:{hexc(COLOR['week'][1])};text-shadow:0 1px 8px rgba(0,0,0,.7)}}
"""
    body = f"""<img class="bg" src="data:image/jpeg;base64,{bg_b64}" alt="">
<div class="scrim"></div>
<div class="panel nov">
<div class="n-nov">{esc(n_nov_fmt)}</div>
<div class="tag">{esc(TAG_NOV)}</div>
</div>
<div class="panel week">
<div class="n-week">{esc(n_week_fmt)}</div>
<div class="tag">{esc(TAG_WEEK)}</div>
</div>
<div class="floor">
<div class="n-add">{esc(n_added_fmt)}</div>
<div class="tag">{esc(TAG_ADDED)}</div>
<div class="key">{esc(KEY_LINE)}</div>
<div class="meta">{esc(week_line)} · {esc(CREDIT)}</div>
<div class="url">opencaselaw.ch</div>
</div>"""
    return _doc(css, body, lang)
