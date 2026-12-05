"""Week 49 (27 November - 3 December 2026), Romansh: the painted ceiling of St. Martin, Zillis.

Source: the Romanesque painted wooden ceiling of St. Martin, Zillis (Schams, Graubuenden), c. 1114, the
oldest surviving figurative painted ceiling in the German-speaking world -- 153 square panels, 9 columns
x 17 rows, a border of sea-creature and monster panels running around a central Life-of-Christ programme
(weekly_poster_w49_assets/zillis/source.jpg, a 7015x9921 composite scan of the whole ceiling, Wikimedia
Commons, public domain -- see SOURCES.json; a review flag on the PD status is carried in the build report,
not printed on the poster).

Detection, not hand-tracing: the 153 panels are found from the composite's own pixels.

  Content bbox: a row/column "non-white" mask (gray < 240), then the LONGEST CONTIGUOUS run of coverage
  >30% in each direction -- not a plain min/max of where the threshold is ever cleared. The composite's
  own margins carry a handful of stray marks well outside the painted grid (a photographer's calibration
  disc over the top-left corner, scattered flecks past the bottom-right corner); a plain min/max bbox
  chases them and pulls the bottom and right edges ~100-300px past the real ceiling (caught in iteration by
  a visible white sliver along the render's right edge and an empty bottom-right crop; see v1/v2 vs. this
  file). The real grid clears the coverage threshold for thousands of pixels in a row, so the longest run
  is immune to a spec that clears it for a handful.

  Grid lines: within that bbox, a 9x17 uniform grid is the starting guess (period_r = bbox_h/17,
  period_c = bbox_w/9 -- both ~535px once the bbox fix above is in, confirming the panels are close to
  square, the cross-check that the division is right: `assert 0.85 < period_r/period_c < 1.15`). Each of
  the 18 horizontal and 10 vertical lines is then pulled onto the real dark/ornamental frame band nearest
  its uniform guess: a top-hat residual (box_blur(gray, 20) - gray, clipped >=0) picks out any pixel
  darker than its own 20px neighbourhood -- exactly what the braided/chevron frame bands are and a broad
  painted figure is not, since a figure darkens its neighbourhood along with itself -- averaged across the
  full bbox width (for rows) or height (for columns) so that one panel's own picture content cannot
  out-vote the frame line running under all 9 (or 17) of them. Each line is the strongest such peak within
  a +-6% (rows) / +-10% (columns) period window of its uniform guess, which is what lets the grid follow
  the composite's own slight rotation/warp panel by panel rather than assuming one rigid lattice.
  `assert (len(lines_c)-1) * (len(lines_r)-1) == 153 == 9 * 17`.

Crop: full-bleed 1080x1350 (4:5) from a source that is ~9:17 tall -- scaling or cropping boldly is asked
for, so the full 9-column width is kept and the view crops to the bottom 11 of 17 rows (rows 6-16): bbox
width x 1.25 / period_r ~= 11.05 rows, so 11 is the closest row count that fills the 4:5 frame at full
width without stretching more than a per-row rounding. That is 99 real panels, and every one of them is on
the poster -- nothing counted is off-canvas.

Reading order and the mapping: top-left to bottom-right (row-major) *within the 99 VISIBLE panels*, not
the full 153 -- a mark that isn't on the poster can't be checked, so the lighting is drawn from
`visible_order()`, never `panel_order()`. One lit panel = 50'000 November requests (round 7, raised from
30'000: at 30'000, 86 of 99 panels were lit and the dark area was a one-row sliver too small to hold three
large figures; at 50'000 light now genuinely floods in from the top of the crop and runs out partway
down): `round(2'579'892 / 50'000) == 52` of the 99 visible panels are lit, in reading order from the
crop's own top-left -- 5 full rows plus part of the 6th; the remaining 47 (the tail of that 6th row, all 5
rows below it) stay as the dark old wood, a genuinely large lower half, not a corner. One mapping, no
second encoding laid over it; both `99` and `52` are asserted, derived from the data, never hard-coded
past that.

Relighting -- "the whole ceiling into night first, then light each panel": `_base_grade` is applied
UNIFORMLY to every pixel of the crop before anything else happens, so there is no region that was ever a
different process from its neighbours -- a mild shadow-deepening gamma (1.18, not crushed, so a figure
stays legible in an unlit panel), a moderate desaturation (72% of each pixel's own colour kept, 28% toward
grey) and a warm umber colour balance (old wood, not a cool photographic night-blue). Only THEN, per lit
panel: `_lit_lift` brightens and warms that panel's own real pixels as a whole (a shadow-lifting gamma, a
saturation boost around each pixel's own mean, a warm gold push, a highlight knee that compresses only the
top of the range so a dense bright run doesn't flatten to flat white), blended in through the panel's own
detected frame-line box (feathered ~1px for antialiasing only -- the box IS the panel's real boundary, not
an arbitrary shape), and a true Gaussian bloom (3 box-blur passes, sigma 10 asset-px) screen-blends a soft
halo of the panel's own lit colour outward past its edge into its own frame band -- "kept inside/around the
panel" by a sigma that is a fraction of one panel's width. An earlier pass (kept as _v3) pushed the lift
hard enough (gamma 1.9, knee compression loosened) that with 86 of 99 panels lit the whole poster blew out
to near-white; this file's lift is more moderate specifically because so much of the crop is now lit --
checked by looking at the 216px thumbnail, not just the math.

Seams: the composite is stitched from several photographs. A real, non-periodic horizontal anomaly is
found (strength checked against a masked-out-the-real-frame-lines baseline, see `_global_guess`) at about
mid-crop and tracked in 60px-wide bins; a bin is softened (locally box-blurred, ~18px band) only when its
*local* seam position lands within FRAME_TOL of a real detected frame line there -- i.e. the seam is
crossing a border band, not a painted figure. 9 of 36 bins qualify; the rest of the crack's length crosses
panel interiors and is left untouched, exactly as asked ("without painting over the panels"). A second,
vertical anomaly was searched for the same way, but no non-border candidate reaches even half the
horizontal crack's strength -- the strongest "vertical seam" a plain search finds is always just a real
column border. Rather than claim a fix for something not demonstrably a seam, the vertical direction is
left alone; see `soften_seams`'s docstring and the build report for the measured strengths.

Headline (round 7): at 52/99 lit, the unlit block is 5+ full rows, not a one-row sliver, so all three
figures are now stacked as the poster's own second subject in that lower half -- 2'579'892 largest (200px
Anton), 673'026 next (135px), 923 smallest (100px), each with its own tag, then the key line, week line,
credit (from SOURCES.json) and opencaselaw.ch below, all inside one `.subject` block anchored at
`_dark_zone`'s `full_top` (the first fully-unlit row) and running to the poster's bottom edge -- read off
the real cell geometry for this week's mapping, not hard-coded, so it moves correctly if the lit count
ever changes the shape of the unlit block. The much smaller sub-row sliver at the lit/unlit boundary (the
tail end of the row the light runs out in) is left as plain dark ceiling, unused for text -- the full-width
block below is large enough on its own that crowding anything into that sliver would just recreate the
cramped-corner problem round 7 was asked to fix.

Romansh (Rumantsch Grischun), kept simple and standard per instruction -- two words flagged for a native
check, not proofread: "panel" in the key line (the brief's own placeholder term; unclear whether RG has or
prefers a native word here, e.g. "quadrel"/"retg", over the international "panel") and "illuminà" (the
past participle of "illuminar" -- gender/number agreement with "panel" assumed masculine singular, not
verified; rechecked after round 7's PER_PANEL change from 30'000 to 50'000 -- the noun and its agreement
are untouched by that, only the number itself changed, so the same doubt carries forward unchanged).
"Mintga", "emna", "dumonda(s)", "decisiun(s)", "agent(s)" and the month name "november" are standard RG and
not flagged. "Domini public" in the credit is also unverified -- it may be "domaine public" or another
form; flagged alongside the other two.

Iteration: see weekly_poster_w49_zillis_v1.py through _v7.py and the matching rm-zillis-v1..-v7.png.
v1 found the grid and mapping correctly but the relight was nearly invisible and the text overflowed its
zone. v2 rewrote the relight as a whole-panel lift and fixed the text geometry, but a 100%-crop of the
render's right edge and bottom strip caught a bbox bug (stray scan marks pulling the detected ceiling
edge past its real extent). v3 fixed the bbox and tuned the lift for colour punch, but still mapped from
the full 153-panel order at 20'000/panel -- 129 lit panels needed against only 99 visible meant 54 lit
marks were off-canvas, the "lit" base grade read as a flat grey box, and the credit line wrapped raggedly
under the figures. v4 fixed the mapping (30'000/panel, 99-panel) and the text geometry, and introduced
the night-first base grade -- but relit each lit panel's WHOLE cell rect, border included, so a lit
panel's own decorative border (and, through the bloom, its unlit neighbour's shared border too) came out
nearly as bright as its painted interior and adjacent lit tiles fused into one glow with no dark band
between them. v5 fixed that with the inset interior mask (now INNER_INSET) and retuned the lift against
measured luminance -- correct in substance, but a reviewer check at 864px/216px (v6, after the
coordinator's own in-place lift retune, gamma 1.9/sat 1.9, to stop the v5 lift bleaching the paint toward
cream) still read as "a photo of a ceiling with a dim corner": the night base (mean L~0.17) and the
thin (0.12-inset) borders were not dark/thick enough to survive thumbnail downsampling, the bloom
(sigma 6, weight 0.15) was too subtle to read as light at all, and the three figures were squeezed into
the small dark corner at a size nobody could read "across a room".

This file (round 6, three render-and-inspect passes at 864px/216px/100% crops): (1) `_base_grade` darkened
to mean L~0.08 (gamma 1.35, less colour kept at depth) and `INNER_INSET` widened 0.12->0.16, so the dark
grid between tiles survives downsampling instead of being smeared into its bright neighbours -- confirmed
at 216px as a clean lantern grid, not a uniformly bright photo; (2) the bloom widened to sigma 16 / weight
0.40 so it visibly spills gold onto the frame band around a lit panel, checked in a 100%-crop that the
border still reads darker than the interior; (3) the layout rebuilt around the real dark-zone shape: the
headline figure now fills its own lit-row-tall "wedge" at a size fit to that zone's own measured width
(108px, confirmed by measuring the rendered glyph bbox against the zone bbox, not guessed), and the two
secondary figures plus the key/week/credit/url lines were moved out of that cramped corner onto the fully
unlit bottom row, which is dark edge to edge -- left side for the figures, right side for the text lines,
both with room around them. No separate rectangle sits behind any of this text in any version -- it reads
off the dark unlit tiles and frame bands directly, via text-shadow only.

v6 (this file, before round 7) got the lantern contrast right, but the coordinator's round-7 review still
rejected the type: the dark area was still just that one bottom row, with 673'026 and 923 tiny next to the
headline, and several lit panels with a pale, thin-ink ground (little colour to begin with) were still
bleaching toward flat cream under the coordinator's own uniform gamma-1.9/sat-1.9 lift -- the same push
applied to an already-near-white pixel just clips it closer to white.

Round 7 (two render-and-inspect passes at 864px/216px/100% crops, after saving this state as _v7):
(1) `PER_PANEL` raised 30'000->50'000 (52 lit of 99, down from 86) so the unlit block becomes a genuinely
large lower half (5+ rows) instead of a one-row sliver -- confirmed at 864px that the light now visibly
"floods from the top and runs out" partway down; (2) `_lit_lift` made per-PIXEL luminance-adaptive (new
`headroom` term) rather than one constant gain for a whole panel, so an already-pale pixel (background
parchment, a thin ink line) gets a much gentler gamma/saturation/warmth push than a mid-tone or dark one
(real paint) -- checked numerically panel-by-panel against the coordinator's lift (a pale dragon-on-
parchment panel: meanL 0.855->0.837, sat 0.170->0.118 after widening the headroom range in a second pass;
a busy red/ochre panel: meanL only 0.686->0.670, sat 0.391->0.361, i.e. still visibly rich, not weakened to
match) -- see build report for the full before/after; (3) the footer rebuilt again: the round-6 "wedge" is
abandoned (at 52 lit it is now a near-useless 2-panel sliver) and all three figures are stacked as a single
`.subject` block filling the whole unlit lower half, in hierarchy order and at the coordinator's named
sizes (200px/135px/100px), with the key/week/credit/url lines below them -- checked at 100% that the dark
panels and wooden grid are still faintly visible behind the glow (no box, no strip) and that nothing
clips against the poster's bottom edge.

    design(week, lang) -> str      # a complete 1080x1350 HTML page
"""
from __future__ import annotations

import base64
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

import weekly_poster as wp
from weekly_poster_designs import esc

W, H = 1080, 1350
ASSET_W, ASSET_H = 2160, 2700  # 2x design space, 4:5

ASSETS = Path(__file__).with_name("weekly_poster_w49_assets") / "zillis"
SOURCE = ASSETS / "source.jpg"
SOURCES_JSON = ASSETS / "SOURCES.json"
GRID_CACHE = ASSETS / "grid_lines.json"

FONTS = Path(__file__).with_name("weekly_poster_w49_assets") / "fonts"
F_ANTON = FONTS / "Anton-Regular.ttf"
F_MONO_R = FONTS / "IBMPlexMono-Regular.ttf"
F_MONO_SB = FONTS / "IBMPlexMono-SemiBold.ttf"
F_SPECTRAL = FONTS / "Spectral-SemiBold.ttf"

NROWS, NCOLS = 17, 9
N_PANELS = NROWS * NCOLS                 # 153
PER_PANEL = 50_000
VIS_ROWS = 11                            # rows kept in the 4:5 crop (6..16 inclusive)
CROP_ROW0 = NROWS - VIS_ROWS             # 6
VISIBLE_PANELS = VIS_ROWS * NCOLS        # 99 -- every counted mark must be on the poster

WHITE_THRESH = 240
BBOX_FRAC = 0.30
TOPHAT_R = 20
ROW_WINDOW_FRAC = 0.06
COL_WINDOW_FRAC = 0.10

# each panel's own decorative (braid/chevron) border, as a fraction of the cell kept OUT of the relit
# "interior": measured, not guessed -- a top-hat border search (same technique as detect_grid, run
# per-panel on 10 representative lit panels) finds the inner scene border at top/bottom/left/right insets
# averaging ~0.10-0.16 of the panel's own width/height (see build report); one shared fraction is used
# for all 86 lit panels rather than an unreliable per-panel refit (the per-panel search is noisy -- some
# panels show a thin double rule, others a thicker braid). Round 6: taken at the measured range's upper
# end (0.16, was 0.12) -- a thicker dark border between tiles survives thumbnail downsampling, where a
# merely-measured-correct thin one gets smeared into its bright neighbour and the grid reads as one flat
# bright photo instead of separated lanterns.
INNER_INSET = 0.16

CREDIT = "S. Martin, Zillis, ca. 1114 · Foto Franz Emmenegger · Wikimedia Commons, domini public"
TAG = "DUMONDAS D'AGENTS IA"
TAG_DECISIONS = "NOVAS DECISIUNS"


# ---- shared image primitives (true Gaussian via 3 box passes) ---------------------------------------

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


# ---- grid detection -----------------------------------------------------------------------------------

def _longest_run(profile: np.ndarray, thresh: float) -> tuple[int, int]:
    """(start, end) of the longest contiguous stretch of `profile` above `thresh` -- the real painted
    grid, as opposed to a stray scan speck, dust mark or calibration dot sitting in the white margin: a
    speck clears the coverage threshold at one or two indices, the grid clears it for thousands in a row,
    so the longest run is robust to it in a way a plain min/max-of-exceedance bbox is not (the composite's
    own bottom-right corner has exactly such a scattering of marks past the ceiling's real edge)."""
    best = (0, 0, 0)
    start = None
    n = len(profile)
    for i in range(n):
        if profile[i] > thresh:
            if start is None:
                start = i
        elif start is not None:
            if i - start > best[2]:
                best = (start, i, i - start)
            start = None
    if start is not None and n - start > best[2]:
        best = (start, n, n - start)
    return best[0], best[1]


def _refine_lines(profile: np.ndarray, period: float, n_lines: int, window_frac: float) -> np.ndarray:
    """n_lines+1 line positions: index 0 and n_lines pinned to the profile ends (the bbox edges), the
    n_lines-1 internal lines pulled to the strongest top-hat peak within window_frac*period of their
    uniform guess i*period."""
    length = len(profile)
    window = window_frac * period
    out = [0.0]
    for i in range(1, n_lines):
        center = i * period
        lo = max(0, int(center - window))
        hi = min(length, int(center + window))
        seg = profile[lo:hi]
        peak = lo + int(np.argmax(seg))
        out.append(float(peak))
    out.append(float(length - 1))
    return np.array(out)


def detect_grid() -> dict:
    """Content bbox + the 18 row / 10 column frame-line positions, in full source-pixel coordinates.
    Cached to GRID_CACHE (detection on the 7015x9921 source, deterministic, no reason to repeat it)."""
    if GRID_CACHE.exists():
        return json.loads(GRID_CACHE.read_text())

    im = Image.open(SOURCE).convert("RGB")
    assert im.size == (7015, 9921), f"unexpected source size {im.size}"
    gray = np.asarray(im, dtype=np.float64).mean(axis=2)

    mask = gray < WHITE_THRESH
    rows, cols = mask.mean(axis=1), mask.mean(axis=0)
    r0, r1 = _longest_run(rows, BBOX_FRAC)
    c0, c1 = _longest_run(cols, BBOX_FRAC)

    sub = gray[r0:r1, c0:c1]
    bg = box_blur(sub, TOPHAT_R)
    seam = np.clip(bg - sub, 0, None)
    row_prof = seam.mean(axis=1)
    col_prof = seam.mean(axis=0)

    period_r = (r1 - r0) / NROWS
    period_c = (c1 - c0) / NCOLS
    # square panels are the cross-check: the two independently-derived periods should roughly agree
    assert 0.85 < period_r / period_c < 1.15, (period_r, period_c)

    lines_r = _refine_lines(row_prof, period_r, NROWS, ROW_WINDOW_FRAC) + r0
    lines_c = _refine_lines(col_prof, period_c, NCOLS, COL_WINDOW_FRAC) + c0

    out = {"c0": c0, "r0": r0, "c1": c1, "r1": r1,
           "lines_r": lines_r.tolist(), "lines_c": lines_c.tolist()}
    GRID_CACHE.write_text(json.dumps(out))
    return out


def panel_order() -> list[tuple[int, int]]:
    """153 (row, col) pairs in reading order: row-major, top-left to bottom-right."""
    return [(r, c) for r in range(NROWS) for c in range(NCOLS)]


def visible_order() -> list[tuple[int, int]]:
    """The 99 (row, col) pairs that are actually on the poster (the 4:5 crop, rows CROP_ROW0..16),
    in reading order from the top-left VISIBLE panel. Every lit mark must be a mark the reader can
    see and count, so the lighting mapping is drawn from this list, not the full 153-panel order."""
    return [(r, c) for r in range(CROP_ROW0, NROWS) for c in range(NCOLS)]


# ---- crop + relight -----------------------------------------------------------------------------------

def load_crop_and_cells() -> tuple[np.ndarray, dict[tuple[int, int], tuple[float, float, float, float]]]:
    """(rgb float64 ASSET_H x ASSET_W x 3, {(row,col): (x0,y0,x1,y1) in asset px}) for the visible
    rows CROP_ROW0..16."""
    grid = detect_grid()
    lines_r, lines_c = grid["lines_r"], grid["lines_c"]

    crop_x0, crop_x1 = lines_c[0], lines_c[NCOLS]
    crop_y0, crop_y1 = lines_r[CROP_ROW0], lines_r[NROWS]

    im = Image.open(SOURCE).convert("RGB")
    crop = im.crop((round(crop_x0), round(crop_y0), round(crop_x1), round(crop_y1)))
    up = crop.resize((ASSET_W, ASSET_H), Image.LANCZOS)
    rgb = np.asarray(up, dtype=np.float64)

    sx = ASSET_W / (crop_x1 - crop_x0)
    sy = ASSET_H / (crop_y1 - crop_y0)
    cells = {}
    for r in range(CROP_ROW0, NROWS):
        for c in range(NCOLS):
            x0, x1 = lines_c[c], lines_c[c + 1]
            y0, y1 = lines_r[r], lines_r[r + 1]
            cells[(r, c)] = ((x0 - crop_x0) * sx, (y0 - crop_y0) * sy,
                              (x1 - crop_x0) * sx, (y1 - crop_y0) * sy)
    return rgb, cells


# ---- the composite's own stitch seams: soften only where they cross a real frame band -----------------

SEAM_BIN = 60       # asset px: local-tracking bin width (a fraction of one panel's ~240-245px pitch)
SEAM_SEARCH = 110   # asset px: how far a bin's local seam position may drift from the global guess
SEAM_NB = 12         # asset px: neighbour offset used to find the thin-crack anomaly (not paint, not a
                     # frame band's own slower gradient, both wider than this)
FRAME_TOL = 36       # asset px: "on a frame band" if the local seam sits this close to a detected line


def _spike_pos(profile: np.ndarray, center: int, search: int, nb: int = SEAM_NB) -> int:
    """Index of the strongest local |pixel - its own +-nb neighbours| anomaly within
    [center-search, center+search] -- what a thin scan-stitch crack looks like against the slower
    gradients of paint and the wider frame bands around it."""
    n = len(profile)
    lo, hi = max(0, center - search), min(n, center + search)
    seg = profile[lo:hi]
    if len(seg) <= 2 * nb:
        return center
    neigh = 0.5 * (np.roll(seg, nb) + np.roll(seg, -nb))
    spike = np.abs(seg - neigh)
    spike[:nb] = 0
    spike[-nb:] = 0
    return lo + int(np.argmax(spike))


MIN_REL_STRENGTH = 0.5   # a direction's off-border anomaly must be at least this fraction of the
                         # stronger direction's to be trusted as a real seam, not a real frame line


def _global_guess(profile: np.ndarray, lines: list[float], nb: int) -> tuple[int, float]:
    """(position, strength) of the strongest anomaly NOT within FRAME_TOL of a real detected frame
    line -- a real frame line is itself the strongest, most periodic anomaly in the image, so a plain
    global argmax just re-finds the grid every time. Excluding a band around every known line first is
    what lets a genuine, non-periodic stitch artifact win instead."""
    n = len(profile)
    neigh = 0.5 * (np.roll(profile, nb) + np.roll(profile, -nb))
    spike = np.abs(profile - neigh)
    spike[:nb] = 0
    spike[-nb:] = 0
    masked = spike.copy()
    for ln in lines:
        lo, hi = max(0, int(ln - FRAME_TOL - 4)), min(n, int(ln + FRAME_TOL + 4))
        masked[lo:hi] = 0
    idx = int(np.argmax(masked))
    return idx, float(masked[idx])


def soften_seams(rgb: np.ndarray,
                  cells: dict[tuple[int, int], tuple[float, float, float, float]]) -> tuple[np.ndarray, dict]:
    """The composite is stitched from several photographs, most visibly a horizontal crack at about
    mid-crop. It is tracked locally (its position drifts a handful of px bin to bin -- the photographs it
    joins are not perfectly aligned) by finding, in each 60px-wide bin, the strongest thin-anomaly spike
    within SEAM_SEARCH px of a global guess. A bin is softened (blended with a locally box-blurred patch,
    ~18px band straddling the seam) only when that local position lands within FRAME_TOL of a real
    detected frame line -- i.e. the seam is crossing a border band there, not a painted figure. Where the
    tracked seam lands mid-panel instead, the bin is left completely untouched: painting over the art is
    not an option, so that stretch of the crack is simply left showing.

    A second, vertical crack was looked for the same way, but there is no candidate position whose
    off-border anomaly strength comes close to the horizontal crack's own (the strongest anomaly away
    from the real frame lines is a real painted edge, not a seam) -- a plain global-argmax search just
    re-finds a real column border every time, which is a non-fix (smoothing a real border that was never
    broken). Rather than "soften" something that is not demonstrably a seam, the vertical direction is
    left alone and reported as such (see the build report for the measured strengths)."""
    h, w, _ = rgb.shape
    gray = rgb.mean(axis=2)

    rows = sorted({r for (r, _c) in cells})
    cols = sorted({c for (_r, c) in cells})
    lines_r = sorted({cells[(r, cols[0])][1] for r in rows} | {float(h)})
    lines_c = sorted({cells[(rows[0], c)][0] for c in cols} | {float(w)})

    rowmean = gray.mean(axis=1)
    y_guess, y_strength = _global_guess(rowmean, lines_r, SEAM_NB)
    colmean = gray.mean(axis=0)
    x_guess, x_strength = _global_guess(colmean, lines_c, SEAM_NB)

    out = rgb.copy()
    blurred = np.stack([box_blur(rgb[..., k], 6) for k in range(3)], axis=-1)
    report = {"y_guess": y_guess, "y_strength": round(y_strength, 1),
              "x_guess": x_guess, "x_strength": round(x_strength, 1),
              "horizontal_bins_softened": 0, "horizontal_bins_total": 0,
              "vertical_softened": False}

    for x0 in range(0, w, SEAM_BIN):
        x1 = min(w, x0 + SEAM_BIN)
        col = gray[:, x0:x1].mean(axis=1)
        y = _spike_pos(col, y_guess, SEAM_SEARCH)
        report["horizontal_bins_total"] += 1
        if min(abs(y - ly) for ly in lines_r) <= FRAME_TOL:
            b0, b1 = max(0, y - 9), min(h, y + 9)
            out[b0:b1, x0:x1] = blurred[b0:b1, x0:x1]
            report["horizontal_bins_softened"] += 1

    if x_strength >= MIN_REL_STRENGTH * y_strength:
        report["vertical_softened"] = True
        for y0 in range(0, h, SEAM_BIN):
            y1 = min(h, y0 + SEAM_BIN)
            row = gray[y0:y1, :].mean(axis=0)
            x = _spike_pos(row, x_guess, SEAM_SEARCH)
            if min(abs(x - lx) for lx in lines_c) <= FRAME_TOL:
                b0, b1 = max(0, x - 9), min(w, x + 9)
                out[y0:y1, b0:b1] = blurred[y0:y1, b0:b1]

    return out, report


def choose_lit(n_nov: int) -> set[tuple[int, int]]:
    """The lit subset of the 99 VISIBLE panels, in reading order from the visible crop's own
    top-left: every one of them is on the poster, so the count can be checked against the render.

    Round 7: PER_PANEL raised 30'000 -> 50'000 (52 lit of 99, down from 86) so the lit block no longer
    covers most of the ceiling -- light now floods in from the top and runs out about half way down (5
    full rows of 11 lit, a sliver of the 6th), leaving a genuinely large, unambiguous dark lower half for
    the type, rather than a one-row sliver at the bottom."""
    order = visible_order()
    assert len(order) == VISIBLE_PANELS == 99
    n_lit = round(n_nov / PER_PANEL)
    assert n_lit == 52
    assert VISIBLE_PANELS - n_lit == 47
    return set(order[:n_lit])


def _base_grade(rgb: np.ndarray) -> np.ndarray:
    """The WHOLE crop pushed into one even night first, applied uniformly across every pixel so there is
    no region that is a different process from its neighbours (no box, no rectangle, just one ceiling,
    darker everywhere): a shadow-deepening gamma, a moderate (not total) desaturation so each panel's own
    hue survives -- an unlit panel should read as "this picture, at night", never as a flat grey fill --
    and a warm umber/brown colour balance (old wood, candle-dark, not a cool photographic night-blue).

    Round 6: a reviewer check at 216px found that a mean L~0.17 base, next to an only mildly brighter lit
    panel, survives thumbnail downsampling as "a photo of a ceiling with a dim corner" -- the real grid
    lines are a few px wide and get smeared into their bright neighbours on resize, so the dark/lit split
    has to be strong enough to still read after that smearing. Retuned to mean L~0.08 (gamma 1.35, only
    68% of each pixel's own colour kept at this depth -- more desaturation reads as "night" rather than
    "muddy colour" once this dark) so that even a heavily downsampled thumbnail reads as lanterns in a
    dark grid, not a dim photo."""
    norm = np.clip(rgb / 255.0, 0, 1)
    desat = norm.mean(axis=2, keepdims=True)
    muted = norm * 0.68 + desat * 0.32      # keep most of each panel's own colour -- "faintly legible"
    muted = np.clip(muted, 0, 1) ** 1.35    # deeper shadow than round 5, still not crushed to black
    graded = muted * np.array([1.00, 0.86, 0.60]) * 0.22   # warm umber-dark, not grey/blue
    return np.clip(graded, 0, 1) * 255.0


def _lit_lift(rgb: np.ndarray) -> np.ndarray:
    """A lit panel's own real pixels, brightened and warmed as a whole (not gated by local contrast,
    so a low-contrast panel still visibly glows): a strong shadow-lifting gamma, a saturation boost
    around each pixel's own mean, and a warm (gold, not blue) colour push -- the real paint colours
    carrying candle light, not a flat tint over them. A first pass at this (gamma 1.22) measured out
    at mean L~0.65 and looked like a no-op next to the raw scan, because the source is already a light
    parchment palette; the coordinator's own retune (gamma 1.9) fixed that for the busy, saturated
    panels (reds, greens, figures) but round 7's review caught several PALE-GROUND panels (a thin-ink
    grey/cream dragon outline on bare parchment, little colour to begin with) bleaching further toward a
    flat cream -- the same flat additive warm push and gamma applied to an already-near-white pixel just
    pushes it closer to white and washes out its faint linework.

    Fixed by making the push PER-PIXEL luminance-adaptive rather than one constant for the whole panel:
    `headroom` is 1 for an already-dark/mid pixel (L0<=0.55, gets the full round-6 push) and 0 for an
    already-pale one (L0>=0.85, gets a much gentler push instead of the same one) -- gamma, the
    saturation multiplier and the warm-channel push are all interpolated by it. Checked panel-by-panel
    (see build report) against the coordinator's lift on both a pale panel (grey dragon on bare
    parchment -- round 6 bleached its ground to flat cream and nearly lost the ink line; this pass keeps
    the ground greyish and the line legible) and a busy one (red/ochre figures -- headroom~1 there, so
    the result is visually identical to round 6, not weaker)."""
    norm = np.clip(rgb / 255.0, 0, 1)
    L0 = norm.mean(axis=2, keepdims=True)
    lo, hi = 0.45, 0.80   # widened from an initial (0.55, 0.85): at the narrower range a genuinely pale
    # panel (e.g. a thin-ink dragon outline on bare parchment, mean L0~0.74) still landed at headroom~0.37
    # -- a real but modest reduction, not enough next to the bleaching this was meant to fix. Checked
    # against a busy, saturated panel at the same time so the widening does not undercut round 6's
    # "rich glass" target for panels that were never pale to begin with (see build report for both).
    headroom = 1.0 - np.clip((L0 - lo) / (hi - lo), 0, 1)
    gamma = 1.0 + 1.1 * headroom                       # 2.1 dark/mid (like round 6's 1.9), 1.0 (no-op) pale
    lifted = 1 - (1 - norm) ** gamma
    mean_c = lifted.mean(axis=2, keepdims=True)
    sat = np.clip(mean_c + (lifted - mean_c) * (1.0 + 1.0 * headroom), 0, 1)
    warm = np.clip(sat + np.array([0.12, 0.05, -0.10]) * (0.15 + 0.85 * headroom), 0, 1)
    # highlight knee: compress only the top of the range so a dense bright run does not flatten to white
    knee = 0.88
    over = np.clip(warm - knee, 0, None)
    warm = np.where(warm > knee, knee + over / (1 + over * 2.2), warm)
    return np.clip(warm, 0, 1) * 255.0


def _relight(rgb: np.ndarray, base: np.ndarray,
             cells: dict[tuple[int, int], tuple[float, float, float, float]],
             lit: set[tuple[int, int]]) -> np.ndarray:
    """Only the INTERIOR of a lit panel (its cell inset by INNER_INSET on every side, i.e. the painted
    scene, not its own decorative braid border) is lit. The border strip itself is left in `base` --
    the same night grade an unlit panel's border carries -- so a lit panel's own frame reads exactly
    like its unlit neighbour's: dark, not "as bright as the panel". The bloom is a halo off that SAME
    inner mask, spilling gold out past the interior into its own frame band.

    Round 6: the halo was a "small, weak" sigma-6/weight-0.15 blend -- correct in spirit but invisible
    at normal viewing distance, so it did not read as a lantern-light bloom at all, just a slightly soft
    edge. Widened to sigma 16 (visibly spills onto the frame band, not just antialiases the cut) and
    weight 0.40 (strong enough to see as light, not strong enough to wash the border to the panel's own
    brightness -- the border is still visibly darker than the interior in a 100% crop)."""
    h, w, _ = rgb.shape
    hot_full = _lit_lift(rgb)
    mask = np.zeros((h, w), dtype=np.float64)
    core_col = np.zeros((h, w, 3), dtype=np.float64)

    for (r, c), (x0, y0, x1, y1) in cells.items():
        if (r, c) not in lit:
            continue
        cw, ch = x1 - x0, y1 - y0
        ix0f, iy0f = x0 + cw * INNER_INSET, y0 + ch * INNER_INSET
        ix1f, iy1f = x1 - cw * INNER_INSET, y1 - ch * INNER_INSET
        ix0, iy0, ix1, iy1 = round(ix0f), round(iy0f), round(ix1f), round(iy1f)
        if ix1 <= ix0 or iy1 <= iy0:
            continue
        mask[iy0:iy1, ix0:ix1] = 1.0
        core_col[iy0:iy1, ix0:ix1] = hot_full[iy0:iy1, ix0:ix1]

    # antialias the inner-box edge over a couple of px, no further
    edge = gaussian_blur(mask, 1.4)
    halo = gaussian_blur(mask, 16.0)
    halo_col = np.stack([gaussian_blur(core_col[..., k] * mask, 16.0) for k in range(3)], axis=-1)
    halo_avg = np.divide(halo_col, np.maximum(halo[..., None], 1e-6))

    core = base * (1 - edge[..., None]) + hot_full * edge[..., None]
    env_halo = (1 - np.exp(-halo * 1.4))[..., None] * 0.40
    out = core * (1 - env_halo) + halo_avg * env_halo
    return np.clip(out, 0, 255)


def _b64_jpeg(arr: np.ndarray) -> str:
    img = Image.fromarray(arr.astype("uint8"), "RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=93)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font_faces() -> str:
    def b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    return f"""
@font-face{{font-family:'Zil Display';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_ANTON)}) format('truetype')}}
@font-face{{font-family:'Zil Mono';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_R)}) format('truetype')}}
@font-face{{font-family:'Zil Mono';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_SB)}) format('truetype')}}
@font-face{{font-family:'Zil Serif';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_SPECTRAL)}) format('truetype')}}
"""


def _doc(css: str, body: str, lang: str) -> str:
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<style>*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{position:relative;font-variant-numeric:lining-nums tabular-nums;-webkit-font-smoothing:antialiased}}
{_font_faces()}
{css}</style></head><body>{body}</body></html>"""


def _dark_zone(cells: dict[tuple[int, int], tuple[float, float, float, float]],
               lit: set[tuple[int, int]]) -> tuple[float, float, float]:
    """(partial_left, partial_top, full_top), all in DESIGN px (asset / 2): partial_top is where the
    first (right-aligned) unlit panel of the mapping starts -- text above partial_top must stay right of
    partial_left -- and full_top is where the first FULLY unlit row starts -- text at or below full_top
    is safe at any x. Both are read off the real cell geometry, not guessed."""
    order = visible_order()
    first_unlit = order[len(lit)]
    p_row, p_col = first_unlit
    partial_left = cells[(p_row, p_col)][0] / 2
    partial_top = cells[(p_row, p_col)][1] / 2
    full_row = p_row if p_col == 0 else p_row + 1
    assert full_row < NROWS, "mapping leaves no fully-unlit row for the footer text"
    full_top = cells[(full_row, 0)][1] / 2
    return partial_left, partial_top, full_top


def design(week: dict, lang: str) -> str:
    assert lang == "rm", "the Zillis poster is Romansh-only"
    n_added = week["added"]
    usage = week["usage"]
    n_calls = usage["agent_calls"]
    n_nov = usage["november"]["agent_calls"]

    rgb, cells = load_crop_and_cells()
    rgb, _seam_report = soften_seams(rgb, cells)
    lit = choose_lit(n_nov)
    # every lit AND every unlit panel in this mapping is inside the visible 99-panel crop -- every
    # counted mark is on the poster, and the count can be checked against the render
    assert set(cells) == set(visible_order()) and len(cells) == VISIBLE_PANELS == 99
    unlit_in_crop = [rc for rc in cells if rc not in lit]
    assert len(unlit_in_crop) == VISIBLE_PANELS - len(lit) == 47

    base = _base_grade(rgb)
    out = _relight(rgb, base, cells, lit)
    bg_b64 = _b64_jpeg(out)

    partial_left, partial_top, full_top = _dark_zone(cells, lit)

    n_nov_fmt = wp.fmt(n_nov, lang)
    n_calls_fmt = wp.fmt(n_calls, lang)
    n_added_fmt = wp.fmt(n_added, lang)
    per_panel_fmt = wp.fmt(PER_PANEL, lang)
    week_line = f"Emna {week['week_no']} · 27.11.–3.12.2026"
    key_line = f"Mintga panel illuminà: {per_panel_fmt} dumondas d'agents IA en november."

    # the credit: one line if it is legible at a reasonable size, else a deliberate two-line break at
    # the "·" nearest the middle (never a ragged browser-chosen wrap)
    credit_one_line = len(CREDIT) <= 112
    if credit_one_line:
        credit_html = esc(CREDIT)
    else:
        parts = CREDIT.split(" · ")
        mid = len(" · ".join(parts)) // 2
        acc, cut = "", len(parts) - 1
        for i, p in enumerate(parts[:-1]):
            acc += p + " · "
            if len(acc) >= mid:
                cut = i + 1
                break
        credit_html = esc(" · ".join(parts[:cut])) + '<br>' + esc(" · ".join(parts[cut:]))

    # Round 7 layout: 52/99 lit (down from 86) leaves a genuinely large, unambiguous dark lower half --
    # 5+ full rows, not a one-row sliver -- so the sub-panel "wedge" from rounds 5/6 is abandoned and ALL
    # three figures become the poster's second subject, stacked big in that lower half, in hierarchy
    # order (largest = the headline), with the key/week/credit/url lines below them. The tiny 2-panel
    # sliver at the edge of the lit/unlit boundary row is left as plain dark ceiling -- not used for text,
    # there is no reason to crowd anything into it when the full-width block below is this large.
    css = f"""
body{{background:#0c0703;color:#f3ecdf}}
.bg{{position:absolute;inset:0;width:{W}px;height:{H}px;object-fit:cover}}
.subject{{position:absolute;left:40px;top:{full_top:.1f}px;right:40px;bottom:30px;
  display:flex;flex-direction:column;align-items:flex-end;justify-content:flex-end;text-align:right}}
.tag1{{font-family:'Zil Mono',monospace;font-weight:600;font-size:15px;letter-spacing:.14em;
  color:rgba(243,236,223,.86);text-shadow:0 2px 10px rgba(0,0,0,.85)}}
.fig1{{margin-top:6px;font-family:'Zil Display',sans-serif;font-weight:400;font-size:200px;
  line-height:0.82;letter-spacing:0.002em;color:#ffcf7e;
  text-shadow:0 0 36px rgba(255,200,110,.65),0 0 90px rgba(255,160,70,.38),0 8px 20px rgba(0,0,0,.85)}}
.sub1{{margin-top:8px;font-family:'Zil Mono',monospace;font-weight:400;font-size:15px;
  letter-spacing:.05em;color:rgba(243,236,223,.82);text-shadow:0 1px 8px rgba(0,0,0,.8)}}
.fig2{{margin-top:20px;font-family:'Zil Display',sans-serif;font-weight:400;font-size:135px;
  line-height:0.84;color:#f3ecdf;text-shadow:0 0 22px rgba(255,210,150,.4),0 4px 14px rgba(0,0,0,.8)}}
.tag2{{margin-top:7px;font-family:'Zil Mono',monospace;font-weight:600;font-size:12.5px;
  letter-spacing:.08em;color:rgba(243,236,223,.78);text-shadow:0 1px 8px rgba(0,0,0,.8)}}
.fig3{{margin-top:18px;font-family:'Zil Display',sans-serif;font-weight:400;font-size:100px;
  line-height:0.86;color:#f3ecdf;text-shadow:0 0 18px rgba(255,210,150,.38),0 3px 12px rgba(0,0,0,.8)}}
.tag3{{margin-top:6px;font-family:'Zil Mono',monospace;font-weight:600;font-size:11.5px;
  letter-spacing:.08em;color:rgba(243,236,223,.76);text-shadow:0 1px 8px rgba(0,0,0,.8)}}
.key{{margin-top:22px;font-family:'Zil Serif',serif;font-style:italic;font-weight:600;font-size:16px;
  line-height:1.3;color:rgba(255,210,150,.95);text-shadow:0 2px 8px rgba(0,0,0,.75)}}
.week{{margin-top:8px;font-family:'Zil Mono',monospace;font-weight:600;font-size:12px;
  letter-spacing:.05em;color:rgba(243,236,223,.84);text-shadow:0 1px 8px rgba(0,0,0,.75)}}
.credit{{margin-top:6px;font-family:'Zil Mono',monospace;font-weight:400;font-size:11px;line-height:1.3;
  letter-spacing:.01em;color:rgba(222,214,200,.72);text-shadow:0 1px 6px rgba(0,0,0,.75)}}
.url{{margin-top:7px;font-family:'Zil Mono',monospace;font-weight:600;font-size:13.5px;
  letter-spacing:.06em;color:#ffcf7e;text-shadow:0 1px 8px rgba(0,0,0,.75)}}
"""
    body = f"""<img class="bg" src="data:image/jpeg;base64,{bg_b64}" alt="">
<div class="subject">
<div class="tag1">{esc(TAG)}</div>
<div class="fig1">{esc(n_nov_fmt)}</div>
<div class="sub1">en november</div>
<div class="fig2">{esc(n_calls_fmt)}</div>
<div class="tag2">{esc(TAG)} · Emna {week['week_no']}</div>
<div class="fig3">{esc(n_added_fmt)}</div>
<div class="tag3">{esc(TAG_DECISIONS)}</div>
<div class="key">{esc(key_line)}</div>
<div class="week">{esc(week_line)}</div>
<div class="credit">{credit_html}</div>
<div class="url">opencaselaw.ch</div>
</div>"""
    return _doc(css, body, lang)
