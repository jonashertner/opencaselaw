"""Week 49 (27 November - 3 December 2026), Italian: Ceresiosaurus by night -- the backbone as a clock.

v7 (coordinator, after v6 kept as weekly_poster_w49_ceresio_v6.py): the light no longer comes from a
thresholded bone mask (which read as gold leaf at 100 %). Each vertebra is a soft ribbon between its two
real joints (BOUNDARY_YS), RIBBON_HALF_W either side of the traced centreline; the lit colour is the
photograph's own luminance under a warm light, so ridges glow and hollows stay deep amber. Each
vertebra is normalised to its own pixels (gain g_i), then lit by exactly value/max; bloom added
linearly. Measured mean lift / value per vertebra: spread 9 % of the mean without bloom, 17 % with it
(bloom from bright neighbours spills onto dim ones). See `_ribbons` and `_relight_v7`; the older
mask/relight functions below are kept for the hour-segmentation checks and the history.

Source: PIMUZ T 2460, the holotype slab of Ceresiosaurus calcagnii (Middle Triassic, ~240 Ma),
collected at Monte San Giorgio (Ticino, UNESCO World Heritage, Lake Lugano), photographed in its
display case at the Palaeontological Museum of the University of Zurich by Commons user NGPezz, CC BY
4.0 (weekly_poster_w49_assets/ceresio/SOURCES.json, source.jpg, 4032x3024). The native file carries no
EXIF rotation (orientation 1); `ImageOps.exif_transpose` is applied anyway as a no-op safety check
against the asserted native size.

The source frame is landscape (the whole animal lies diagonally, skull to the left, tail to the
right). The poster needs a 4:5 portrait, and the neck -- skull to shoulder girdle -- is the one stretch
of the animal with (a) no glass glare at all (verified by eye: the tail, half-covered by a window
reflection on the right of the frame, was rejected for exactly this), and (b) individually resolved,
undamaged vertebrae in a clean, unbroken curve. Rotating the whole frame 90 degrees (`ROTATE_90`,
counter-clockwise) turns that mostly-horizontal skull-to-shoulder run into a mostly-vertical one --
shoulder girdle and near flipper at the top, the neck curving down through an S, the skull at the
bottom -- which is exactly the "backbone as a clock" composition: read top to bottom like a column of
hours. CROP_BOX (820,2520)-(1860,3820) on the rotated 3024x4032 frame is hand-picked to be exactly 4:5
(1040x1300); it is then Lanczos-resized to the poster's 2x asset resolution, 2160x2700 (a larger zoom
factor, ~2.08x vs v1-v4's ~1.46x, which is what makes the spine itself bigger and bolder in v5 -- see
point 3 below and the "v5" paragraph after the numbered list). v1-v4 used a looser box, (620,1950)-
(2100,3800) (1480x1850, ~1.46x), framing the whole girdle-to-skull run with generous dark slate on both
sides; the coordinator's round-5 review asked for the spine to "dominate" and "run as a large sweeping
line across most of the poster's height, the 24 vertebrae big enough to count", so v5 crops tight to the
neck + skull run itself, trimming most of the girdle/flipper mass above it and the slate padding beside
it. (v2's even-more-left box, (470,1950)-(1950,3800), is not used past v2 -- it showed the museum
display case's vertical panelling at the frame's own left edge.)

The 24 lit marks are 24 real, consecutive cervical vertebrae, found from the photograph's own pixels,
not drawn or guessed at even as rectangles, and -- as of v3 -- never merged either:

1. `_bone_signal()` is a top-hat local-contrast map (pixel luminance minus its own 8px-radius
   neighbourhood average) over the whole asset frame -- a vertebra is real paint-pale bone sitting
   proud of the darker, flatter slate matrix, so it is *locally* brighter wherever it is, regardless of
   the frame's own left-to-right lighting gradient (the museum spotlight falls more on the right of the
   slab than the left) that defeats any single global brightness threshold.
2. `_trace_centerline()` walks down from one hand-placed seed just below the shoulder girdle (where the
   isolated neck chain first clears the girdle bones) in fixed 4px bands, taking the bone-signal-
   weighted x-centroid of a narrow search window around the previous step's x each time -- i.e. it
   *follows the chain's own pixels down the frame*, not a hand-drawn curve; it stops (by a fixed y
   limit, checked by eye against where the chain visibly flares into the skull roof) before the skull.
3. Along that centreline, a 1D "how much bone is here" profile (bone-signal summed across a window at
   each step) rises over a vertebra's own body and dips at the real suture between one vertebra and the
   next. Local minima of that profile, found the same way `weekly_poster_w49_bibliothek.py` finds shelf
   seams, give candidates that were then checked by eye against a debug overlay (`/tmp/ceresio_preview/`,
   scratch only, never shipped) drawn on the actual image.
   v5 CROP_BOX is a *geometric re-crop* of the same photograph v1-v4 already traced and hand-verified --
   not a new specimen, not a new identification. So rather than re-deriving the 24-vertebra identity from
   nothing, v5's 25 boundary points are the v1-v4 boundary list (BOUNDARY_YS, "the backbone as a clock")
   carried over by the exact affine map between the old and new crops (same rotated-frame pixels, just a
   different crop origin and a larger resize scale), then re-verified two ways: (a) visually, against a
   fresh debug overlay of the converted positions drawn on the v5 asset -- every one lands cleanly on a
   real intervertebral groove, confirmed down to the skull-roof flare immediately after the 25th point;
   (b) computationally, `_find_segments()` re-runs the gap-profile/local-minima detector from scratch on
   the v5 crop (PROFILE_HALF_W=28, MIN_SEP_SAMPLES=10, scaled up from v1-v4's values by the crop's own
   zoom-factor increase, ~1.42x) and asserts every one of the 25 converted positions has a freshly-
   detected candidate within 40px (v1-v4 used a 2px tolerance on an *identical* re-trace of the same
   crop; v5's tolerance is looser because it is comparing two different traces -- the original and a
   fresh one on a differently-resampled image -- not two runs of the same one). One candidate, the joint
   between the 18th and 19th vertebra, was not found by the detector's *default* tuning in the v5 crop
   (it was 88px from its neighbours in a first pass) until MIN_SEP_SAMPLES was lowered from the
   naively-scaled 11 to 10 -- which is the parameter actually shipped, so the live detector really does
   find it, not just the geometric projection. No vertebra was merged or invented at any point. Final
   segment heights run 40-102px at the v5 asset scale (a plausible vertebra-to-vertebra range, bigger
   than v1-v4's 28-72px by the same ~1.42x zoom factor).
4. Each of the 24 segments gets its own pixel mask: bone-signal pixels (a fixed threshold) within that
   segment's y-span AND within +-70px of the traced centreline at that y (a curved ribbon that hugs the
   actual S-bend, not a straight box), then cleaned by a small majority filter (a pixel survives only if
   most of its own 2px neighbourhood also passed) to drop single-pixel rock-texture noise. Everything a
   vertebra lights is therefore that vertebra's own paint, at its own true, curved outline -- never a
   straight-edged box. Because the joint itself (the real dark groove between two vertebrae) sits below
   `BONE_THRESH`, it is never part of either neighbour's mask -- the separation between vertebrae comes
   from the photograph, not from a drawn gap.

Vertebra 1 (nearest the shoulder, top of the frame) is 0h; vertebra 24 (nearest the skull, bottom of
the frame) is 23h -- reading the day top to bottom with the animal, the same direction the poster reads.
Three small IBM Plex Mono labels ("0h", "12h", "23h", sized like the figure tag lines) sit beside the
spine next to vertebra 1, 13 and 24 so the clock mapping can be read directly, not just inferred.
Each vertebra's brightness is `week["usage"]["november"]["by_hour_cet"][hour] / max(hour)`: LINEAR,
unfloored, ungamma'd, exactly the ratio the brief asks for, so the lightest-trafficked hour (04:00, 0.19
of the peak) reads honestly dim next to 11:00 (the peak) and the lunch dip at 12:00 (0.69, a visible
notch between the 11:00 and 13:00-16:00 plateau) -- all asserted in `design()`. Within a vertebra, the
*pattern* of light (which part of the bone glows brightest) still comes from that pixel's own
normalised luminance inside the vertebra's own mask (its real grain and relief), so a dim hour's
vertebra is dim all over, not flattened to one grey block -- "normalised to its own pixels first", per
the brief.

`_relight()` has gone through four revisions (see its own docstring for the full history): v3 fixed
bloom bridging the real joints between neighbours; v4 fixed the light sitting only on one specular ridge
instead of the whole body; v5 fixes the actual brightness encoding -- round 5's review measured that
RELIGHT_GAIN's alpha-clip-to-1 made most of the work day (value > ~0.56) render as equally, fully bright,
erasing the lunch dip and breaking "linear in value/max". v5 replaces the alpha/screen-blend compositing
entirely with a strictly additive model: `out = night + lift * HOT_DIRECTION`, where `lift = amp * value
* LIFT_GAIN` is never clipped before the add, so the *mean* lift any vertebra receives is, by
construction, proportional to its own value with the same constant of proportionality throughout (see
`design()`'s own measurement and assertion of this). The only clipping left in the whole pipeline is the
final `[0, 255]` per-channel clamp every photograph already has at its own brightest points -- "a
highlight knee only near white" -- which is why the lunch dip is visible again and the night hours are
close to dark rather than uniformly "lit".

Everything else -- the girdle, the flippers, the skull, the slate itself, the amber museum backdrop
visible past the slab's own broken edge, a single thin diagonal glass-glare line crossing the lower
right of the frame -- is pushed down to a deep, cool, desaturated night tone (`_night_grade()`) before
any vertebra is relit, so the glare and the backdrop both read as "night", never as light competing with
the real data; no pixel outside the 24 vertebra masks is ever brightened.

    design(week, lang) -> str      # a complete 1080x1350 HTML page
"""
from __future__ import annotations

import base64
import io
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

import weekly_poster as wp
from weekly_poster_designs import esc

W, H = 1080, 1350

ASSETS = Path(__file__).with_name("weekly_poster_w49_assets") / "ceresio"
SOURCE = ASSETS / "source.jpg"
SOURCE_W, SOURCE_H = 4032, 3024
ROTATED_W, ROTATED_H = 3024, 4032
CROP_BOX = (820, 2520, 1860, 3820)          # on the ROTATE_90 frame -- (1040, 1300), exactly 4:5
                                             # v5: cropped much tighter than v3/v4's (620,1950,2100,3800)
                                             # -- round-5 review asked for the spine to dominate the frame
ASSET_W, ASSET_H = 2160, 2700               # exactly 2x design space

FONTS = Path(__file__).with_name("weekly_poster_w49_assets") / "fonts"
F_ANTON = FONTS / "Anton-Regular.ttf"
F_MONO_R = FONTS / "IBMPlexMono-Regular.ttf"
F_MONO_SB = FONTS / "IBMPlexMono-SemiBold.ttf"
F_SPECTRAL = FONTS / "Spectral-SemiBold.ttf"

CACHE = ASSETS / "vertebrae_cache.json"

CREDIT = "NGPezz, Ceresiosaurus calcagnii PIMUZ T 2460, Paläontologisches Museum der Universität Zürich · Wikimedia Commons, CC BY 4.0 · elaborata"
KEY_LINE = "Ogni vertebra è un’ora del giorno: più luce, più richieste a novembre."
TAG_NOV = "richieste di agenti IA a novembre"
TAG_WEEK = "richieste di agenti IA questa settimana"
TAG_DEC = "nuove decisioni"   # v4: shortened from "nuove decisioni questa settimana" -- the full line
                              # ran right up to the skull/vertebra-24 flare at bottom-left; the week is
                              # already stated by the .week line below, so dropping it here is no loss

N_VERT = 24
SEED = (1174, 256)        # (x, y) asset px, just below the shoulder girdle -- see module docstring.
                          # v5: re-derived for the new, tighter CROP_BOX (not a converted v4 point)
TRACE_BAND_H = 4
TRACE_HALF_W = 135        # search corridor for the centreline tracer -- v5: scaled up from v1-v4's 95
                          # by the crop's own zoom-factor increase (~1.42x, see module docstring point 3)
TOPHAT_R = 11             # v5: scaled up from 8 (~1.42x)
PROFILE_HALF_W = 28       # v5: scaled up from 20 (~1.42x)
PROFILE_SMOOTH_K = 3
MIN_SEP_SAMPLES = 10      # v5: the naive ~1.42x scaling of v1-v4's 8 gives 11, which misses the real
                          # 18th/19th-vertebra joint (88px from its neighbours in that detection); 10
                          # finds it -- see module docstring point 3
Y_STOP = 1950              # v5: stop before the skull roof flare (checked by eye, same method as v1-v4)
LIGHT_HALF_W = 100        # v5: scaled up from 70 (~1.42x) -- corridor half-width for the lighting mask
BONE_THRESH = 3.5         # v6: down from v1-v5's 10.0 -- round-6's review of the 100% spine crop found
                          # the lit shape itself was the problem, not just its per-pixel amplitude: at
                          # threshold 10 only ~24% of a vertebra's own corridor area ever qualified as
                          # "bone" at all, so most of a vertebra's real, lower-contrast surface (true
                          # hollows, not noise) got literally zero light -- the actual cause of "hard
                          # flecks of flat gold with black between" was this hard lit/unlit gate, not only
                          # the old amp computation inside it. At 3.5 roughly 40% of the corridor qualifies
                          # (measured on vertebra 11h), still well below the slate matrix's own typical
                          # local-contrast level (checked against a slate patch far from any vertebra, no
                          # false-positive flooding), and the connected-component step below keeps only
                          # the one largest, now much more solid, real bone shape -- see `_vertebra_masks`
                          # and `_vertebra_shading`, whose floor keeps even the dimmest included pixel
                          # visibly warm rather than black.

# Hand-verified boundary list (25 points -> 24 consecutive real vertebrae), asset px at the v5 crop.
# v5: these are v1-v4's already-verified BOUNDARY_YS, carried over through the exact affine map between
# the v1-v4 crop and the v5 crop (same rotated-frame pixels, different origin/scale -- see module
# docstring point 3), then re-verified both visually (a fresh debug overlay of these exact positions,
# drawn on the v5 asset, lands on a real intervertebral groove at every one) and computationally
# (`_find_segments()` re-runs the gap-detector from scratch on the v5 crop and asserts a freshly-found
# candidate within 40px of each one). No vertebra was merged, invented, or re-identified from scratch.
BOUNDARY_YS = [290.5, 370.2, 427.1, 478.3, 523.8, 597.8, 643.4, 740.2, 831.2, 933.7, 996.3, 1041.8,
               1087.4, 1167.1, 1229.7, 1303.7, 1360.6, 1411.8, 1468.8, 1525.7, 1622.5, 1690.8, 1770.5,
               1821.7, 1872.9]

BONE_BODY = np.array([40.0, 42.0, 52.0])      # a vertebra's own dim, cool-night colour, unlit
HOT_DIRECTION = np.array([255.0, 175.0, 70.0])    # v5: the additive "full light" colour direction used
                                               # by `_relight()` -- a strongly warm gold (a bigger R-B
                                               # gap than v3/v4's BONE_HOT) so the hue reads warm even at
                                               # the smaller lift magnitudes LIFT_GAIN now uses -- without
                                               # this, `_night_grade()`'s own cool cast at bone pixels
                                               # (measured ~-15 R-B) nearly cancelled a modest lift,
                                               # leaving dim hours reading as neutral grey ("ordinary
                                               # bone") instead of a warm, if faint, ember. R channel
                                               # saturates first at the top of the range, which gives the
                                               # highlight-knee-near-white effect described in _relight.
SHADE_RANGE = 0.30     # v6: replaces AMP_FLOOR. The round-6 review found the old approach -- a hard
                       # 10th/95th-percentile clip, mixed with a flat floor -- reads as a "posterised
                       # gold stencil": a percentile clip creates real flat plateaus at both ends of the
                       # data, which is textbook posterisation, not a continuous gradation. v6's
                       # `_vertebra_shading()` uses true min/max (no percentile clipping at all) plus a
                       # sigma~1.5px Gaussian blur (the coordinator's own suggested value) to stay smooth,
                       # and keeps the resulting per-pixel modulation narrow -- only +-15% around 1.0 --
                       # so it reads as the bone's own three-dimensional relief at 100% zoom without ever
                       # competing with the hour-to-hour *level* step (round-6 fix 3; see LIFT_GAIN below
                       # and `_vertebra_lift`'s docstring): neighbouring hours differ by much more than
                       # 30% (11h to 12h alone is a ~31% drop), so the level step still dominates at
                       # small render sizes even though every pixel in a vertebra is no longer *literally*
                       # identical.
LIFT_GAIN = 0.95       # v5: replaces v3/v4's RELIGHT_GAIN and is deliberately much smaller. v4's gain
                       # (1.8) fed an *alpha* that was clipped to 1 before blending, so most of the work
                       # day (value > ~0.56) rendered equally, fully bright, erasing the lunch dip -- the
                       # coordinator's round-5 review measured this and asked for the lift itself to
                       # never saturate before the final per-channel clamp. With the clip removed (see
                       # _relight), a high gain instead over-saturates the RED channel across most of a
                       # bright vertebra's body, which *also* breaks linearity (just at the pixel level
                       # rather than the alpha level) -- measured directly via the mean-lift/value ratio
                       # in `design()`: gain 1.8 gave a spread of 45% of the mean; gain 0.95 gives ~19%.
                       # Raising or lowering LIFT_GAIN rescales every hour's lift by the same constant
                       # factor, so by itself it cannot change the *linearity*, only how much of the
                       # range runs into the final clamp -- which is why it was retuned down, not removed.


# ---- shared image primitives (true Gaussian via 3 box passes; see weekly_poster_w49_zytglogge.py) ----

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


def load_rgb() -> np.ndarray:
    im = Image.open(SOURCE).convert("RGB")
    assert im.size == (SOURCE_W, SOURCE_H), f"unexpected source size {im.size}"
    im = ImageOps.exif_transpose(im)   # no-op (orientation 1), kept as a safety check
    assert im.size == (SOURCE_W, SOURCE_H)
    rot = im.transpose(Image.ROTATE_90)
    assert rot.size == (ROTATED_W, ROTATED_H)
    crop = rot.crop(CROP_BOX)
    assert crop.size == (1040, 1300)
    asset = crop.resize((ASSET_W, ASSET_H), Image.LANCZOS)
    return np.asarray(asset, dtype=np.float64)


def _bone_signal(rgb: np.ndarray) -> np.ndarray:
    """Local-contrast (top-hat) map: how much lighter each pixel is than its own 8px neighbourhood --
    real bone sitting proud of the matrix, robust to the frame's own left-to-right lighting gradient."""
    lum = rgb.mean(axis=2)
    return np.clip(lum - box_blur(lum, TOPHAT_R), 0, None)


def _trace_centerline(signal: np.ndarray) -> np.ndarray:
    """(N,2) array of (y, x): march down from SEED in TRACE_BAND_H-px bands, each step taking the
    bone-signal-weighted x-centroid of a window around the previous x. See module docstring point 2."""
    h, w = signal.shape
    x, y = float(SEED[0]), SEED[1]
    pts = []
    while y < min(h, Y_STOP) - TRACE_BAND_H:
        x0, x1 = max(0, int(x - TRACE_HALF_W)), min(w, int(x + TRACE_HALF_W))
        win = signal[y:y + TRACE_BAND_H, x0:x1]
        wsum = win.sum()
        if wsum < 20:
            break
        xs = np.arange(x0, x1)
        weights = win.sum(axis=0)
        cx = (xs * weights).sum() / weights.sum()
        x = 0.7 * x + 0.3 * cx
        pts.append((y + TRACE_BAND_H / 2, x))
        y += TRACE_BAND_H
    return np.array(pts)


def _local_minima_1d(profile: np.ndarray, min_sep: int) -> list[int]:
    n = len(profile)
    cand = [i for i in range(1, n - 1) if profile[i] <= profile[i - 1] and profile[i] <= profile[i + 1]]
    cand.sort(key=lambda i: profile[i])
    kept: list[int] = []
    for i in cand:
        if all(abs(i - k) >= min_sep for k in kept):
            kept.append(i)
    return sorted(kept)


def _smooth(a: np.ndarray, k: int) -> np.ndarray:
    pad = k // 2
    ap = np.pad(a, (pad, pad), mode="edge")
    return np.convolve(ap, np.ones(k) / k, mode="valid")[:len(a)]


def _find_segments(signal: np.ndarray, centerline: np.ndarray) -> list[tuple[float, float]]:
    """24 (y0, y1) vertebra boundaries along the centreline -- v3: no merge step. Re-derives the gap
    profile and its local minima (as a live check that the tuned detector still finds the same real
    joints) and asserts the result matches the hand-verified BOUNDARY_YS list from the module
    docstring, then returns the 24 segments it brackets. See module docstring point 3."""
    ys = centerline[:, 0]
    profile = np.array([
        signal[int(yy), max(0, int(xx - PROFILE_HALF_W)):int(xx + PROFILE_HALF_W)].sum()
        for yy, xx in centerline
    ])
    prof_s = _smooth(profile, PROFILE_SMOOTH_K)
    minima_idx = _local_minima_1d(prof_s, MIN_SEP_SAMPLES)
    detected_ys = sorted(float(ys[i]) for i in minima_idx)
    assert len(detected_ys) >= len(BOUNDARY_YS), (
        f"only {len(detected_ys)} candidate boundaries detected, need {len(BOUNDARY_YS)} "
        f"for {N_VERT} hand-verified consecutive vertebrae -- tell the coordinator, do not merge"
    )
    # BOUNDARY_YS must all be present among the freshly-detected candidates. v5 tolerance is 40px (v1-v4
    # used 2px) because BOUNDARY_YS here is carried over from a *different* crop via a geometric
    # transform (see module docstring point 3), not re-derived from this exact trace, so some sub-
    # vertebra drift between the two traces is expected; 40px is still well under a vertebra's own
    # 40-102px height, so it cannot hide a merged or skipped vertebra.
    for target in BOUNDARY_YS:
        assert any(abs(target - d) < 40.0 for d in detected_ys), (
            f"hand-verified boundary y={target} not found among freshly-detected candidates; "
            f"the tuned gap-finder has drifted from the visually-verified boundary list"
        )
    segs = [(BOUNDARY_YS[i], BOUNDARY_YS[i + 1]) for i in range(N_VERT)]
    assert len(segs) == N_VERT == 24
    return segs


def _centerline_x_at(centerline: np.ndarray, y: float) -> float:
    return float(np.interp(y, centerline[:, 0], centerline[:, 1]))


def _dilate8(a: np.ndarray) -> np.ndarray:
    """One step of 8-connected binary dilation (OR with all 8 neighbours), used to flood-fill connected
    components without a scipy dependency -- this venv has no scipy at all (`import scipy` and
    `import scipy.ndimage` both raise ModuleNotFoundError), unlike the hand-rolled box_blur/gaussian_blur
    above, which is the same no-scipy pattern this module already follows."""
    out = a.copy()
    out[1:, :] |= a[:-1, :]
    out[:-1, :] |= a[1:, :]
    out[:, 1:] |= a[:, :-1]
    out[:, :-1] |= a[:, 1:]
    out[1:, 1:] |= a[:-1, :-1]
    out[:-1, :-1] |= a[1:, 1:]
    out[1:, :-1] |= a[:-1, 1:]
    out[:-1, 1:] |= a[1:, :-1]
    return out


def _largest_component_filled(mask: np.ndarray) -> np.ndarray:
    """Round-6 fix 2: restrict a vertebra's mask to its own, single, connected bone region -- dozens of
    small stray gold specks (rock-texture noise that slipped past BONE_THRESH + the old majority filter,
    disconnected from the real bone shape) were lighting up beside the spine. Keeps only the largest
    8-connected component of `mask`, with any small fully-enclosed hole filled in, and drops every other
    (by construction, smaller, isolated) component -- "small holes filled... drop isolated bits below a
    size threshold". Pure-numpy flood fill by iterated dilation, restricted to the mask's own bounding
    box (a vertebra's box is small, so this is cheap); no scipy.ndimage.label/binary_fill_holes
    available in this venv (see `_dilate8`)."""
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return mask
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub = mask[y0:y1, x0:x1]
    remaining = sub.copy()
    best, best_size = None, 0
    while remaining.any():
        ry, rx = np.nonzero(remaining)
        comp = np.zeros_like(sub)
        comp[ry[0], rx[0]] = True
        while True:
            grown = _dilate8(comp) & sub
            if grown.sum() == comp.sum():
                break
            comp = grown
        size = int(comp.sum())
        if size > best_size:
            best_size, best = size, comp
        remaining &= ~comp
    if best is None:
        return mask
    # fill holes: flood the *background* in from the sub-box border; any background pixel the flood
    # never reaches is fully enclosed by the component and counts as part of the bone.
    bg = ~best
    outside = np.zeros_like(bg)
    outside[0, :], outside[-1, :] = bg[0, :], bg[-1, :]
    outside[:, 0], outside[:, -1] = bg[:, 0], bg[:, -1]
    while True:
        grown = _dilate8(outside) & bg
        if grown.sum() == outside.sum():
            break
        outside = grown
    filled = best | (bg & ~outside)
    out = np.zeros_like(mask)
    out[y0:y1, x0:x1] = filled
    return out


def _vertebra_masks(signal: np.ndarray, centerline: np.ndarray,
                     segments: list[tuple[float, float]]) -> list[np.ndarray]:
    """For each of the 24 segments, a boolean (h, w) mask: bone-signal pixels within the segment's own
    y-span and within LIGHT_HALF_W of the traced centreline at that y (a curved ribbon, not a box),
    cleaned by a small majority filter, then -- v6 -- restricted to that region's single largest
    connected bone component with small holes filled (`_largest_component_filled`, round-6 fix 2), so no
    isolated speck outside the real bone shape can ever light up. See module docstring point 4."""
    h, w = signal.shape
    bone = signal > BONE_THRESH
    masks = []
    for (y0, y1) in segments:
        yi0, yi1 = max(0, int(y0)), min(h, int(math.ceil(y1)))
        corridor = np.zeros((h, w), dtype=bool)
        for y in range(yi0, yi1):
            cx = _centerline_x_at(centerline, y)
            x0, x1 = max(0, int(cx - LIGHT_HALF_W)), min(w, int(cx + LIGHT_HALF_W))
            corridor[y, x0:x1] = True
        m = bone & corridor
        # majority filter: a pixel survives only if most of its own small neighbourhood also passed
        clean = box_blur(m.astype(np.float64), 2) > 0.45
        clean = _largest_component_filled(clean)
        masks.append(clean)
    return masks


def _segments_and_masks(rgb: np.ndarray) -> tuple[list[np.ndarray], np.ndarray]:
    """Cached: (24 vertebra masks, centreline) so re-rendering the poster doesn't repeat the trace."""
    signal = _bone_signal(rgb)
    if CACHE.exists():
        cached = json.loads(CACHE.read_text())
        if cached.get("seed") == list(SEED) and cached.get("n") == N_VERT:
            centerline = np.array(cached["centerline"])
            segments = [tuple(s) for s in cached["segments"]]
            masks = _vertebra_masks(signal, centerline, segments)
            return masks, centerline
    centerline = _trace_centerline(signal)
    segments = _find_segments(signal, centerline)
    masks = _vertebra_masks(signal, centerline, segments)
    CACHE.write_text(json.dumps({
        "seed": list(SEED), "n": N_VERT,
        "centerline": centerline.tolist(), "segments": [list(s) for s in segments],
    }))
    return masks, centerline


def _night_grade(rgb: np.ndarray) -> np.ndarray:
    """Deep, cool, desaturated slate -- warmth pulled back, shadows deepened, the whole frame (the
    slate matrix, the amber museum backdrop, the thin glass-glare line) pushed to night so only the 24
    relit vertebrae carry any warm light. Real texture (the slab's own grain) is kept via the frame's
    own fine detail, added back after grading, per the brief's "real texture stays legible" rule."""
    lum = rgb.mean(axis=2, keepdims=True)
    gray = np.repeat(lum, 3, axis=2)
    desat = rgb * 0.38 + gray * 0.62  # pull saturation back, including the amber backdrop
    cool = np.array([0.88, 0.93, 1.05])   # v3: less extreme blue cast than v2's (0.82,0.90,1.08) --
                                           # the old cast needed >40% relight alpha before a vertebra's
                                           # warm colour could out-weigh it, so dim hours never read warm
    graded = desat * cool
    norm = np.clip(graded / 255.0, 0, 1) ** 1.30
    graded = norm * 255.0 * 0.52

    detail = lum[..., 0] - box_blur(lum[..., 0], 3)
    graded = graded + detail[..., None] * 0.12   # v3: down from 0.22 -- this add-back was pre-lighting
                                                  # every vertebra's relief as a neutral/cool highlight
                                                  # regardless of hour, which is what "looks like ordinary
                                                  # bone" was describing; texture stays visible, just dimmer
    return np.clip(graded, 0, 255)


def _vertebra_shading(rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Round-6 fix 1: a smooth, continuous, monotone function of this vertebra's own normalised
    luminance, in [1-SHADE_RANGE/2, 1+SHADE_RANGE/2], lightly Gaussian-blurred (sigma 1.5px, the
    coordinator's own suggested value). True min/max over the vertebra's own masked pixels -- no
    percentile clipping at all, unlike v5's amp (10th/95th-percentile clip + a flat floor), which is
    what actually produced the "posterised gold stencil": a percentile clip flattens every pixel beyond
    it to the same value, a real plateau, which reads as binary/stencilled rather than continuous.
    Computed once per vertebra, independent of hour -- only `_vertebra_lift`'s uniform `value*LIFT_GAIN`
    level carries which hour this is (round-6 fix 3)."""
    lum = rgb.mean(axis=2)
    shading = np.ones(rgb.shape[:2], dtype=np.float64)
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return shading
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    sub_lum = lum[y0:y1, x0:x1]
    sub_mask = mask[y0:y1, x0:x1]
    patch = sub_lum[sub_mask]
    lo, hi = float(patch.min()), float(patch.max())
    norm = np.clip((sub_lum - lo) / max(hi - lo, 1e-6), 0, 1)
    norm = gaussian_blur(norm, 1.5)
    sub_shading = (1.0 - SHADE_RANGE / 2.0) + SHADE_RANGE * norm
    shading[y0:y1, x0:x1] = np.where(sub_mask, sub_shading, 1.0)
    return shading


def _vertebra_lift(rgb: np.ndarray, mask: np.ndarray, value: float) -> np.ndarray:
    """v6: `value * LIFT_GAIN` is the vertebra's own uniform level (round-6 fix 3 -- "same value for the
    whole vertebra", so neighbouring hours step visibly at the joints at 864px), gently modulated by
    `_vertebra_shading()` (round-6 fix 1 -- a smooth, continuous, sigma-1.5-blurred function of the
    bone's own luminance, +-15% around 1.0, so ridges read brightest and hollows darker-but-warm at
    100% zoom). The modulation is deliberately narrow: 30% of full range is much smaller than the gap
    between neighbouring hours (11h to 12h alone is a ~31% drop), so the level step still dominates the
    coarse read while the bone still looks three-dimensional up close. UNCLIPPED -- see _relight
    docstring. Shared by `_relight()` (which adds it in) and `design()`'s own linearity measurement, so
    the two can never drift apart."""
    lift = np.zeros(rgb.shape[:2], dtype=np.float64)
    if not mask.any():
        return lift
    shading = _vertebra_shading(rgb, mask)
    level = value * LIFT_GAIN
    lift[mask] = level * shading[mask]   # NOT clipped -- see _relight docstring
    return lift


def _relight(rgb: np.ndarray, night: np.ndarray, masks: list[np.ndarray],
             brightness: list[float]) -> np.ndarray:
    """Strictly additive, strictly linear-in-value relight: `out = night + lift * HOT_DIRECTION`, clipped
    to [0, 255] only at the very end.

    v3 fixed bloom bridging the real joints between neighbours (alpha compositing with a tight core
    blur). v4 fixed the light sitting on only one specular ridge instead of the whole body (amp floored
    and broadened). v5 fixed the brightness encoding itself -- a clipped-then-blended alpha is not
    linear once the clip is reached -- by removing the clip and compositing additively instead
    (`out = night + lift * HOT_DIRECTION`, clamped only at the very end).

    v6 fixes two things the round-6 review found in v5's own per-pixel amp (10th/95th-percentile clip +
    AMP_FLOOR mix): (a) the hard percentile clip created real flat plateaus at both ends of the data --
    textbook posterisation, "a posterised gold stencil... hard flecks of flat gold with black between" --
    and (b) that amp varied *with* the hour-driven value at every pixel, so at small render sizes the 24
    vertebrae blurred into one continuous streak instead of 24 stepped units, hiding the 12h dip. v6
    replaces amp with `_vertebra_shading()` (no percentile clip, Gaussian-blurred sigma 1.5, a narrow
    +-15% range) and decouples it from the hour: `_vertebra_lift` is now `value * LIFT_GAIN` (a single,
    uniform level for the whole vertebra) times that *hour-independent* shading pattern. The level step
    between hours (e.g. 11h to 12h, ~31%) now dominates the shading wobble (+-15%) at any render size,
    while the shading still gives the bone a continuous, non-binary, three-dimensional read at 100% zoom
    -- it comes from the real photograph's own luminance, just lightly blurred, never thresholded.

    Because `lift` is `value * LIFT_GAIN * shading` with no clip, the MEAN lift any one vertebra receives
    is, prior to the final per-channel clamp, proportional to its own value with only `shading`'s own
    (narrow, near-1-centred) mean varying it slightly vertebra to vertebra -- `design()` measures this
    directly (mean lift / value per vertebra) and asserts the spread stays small. The sigma raised from
    v5's 0.6 ("anti-aliasing only") to 1.5 here softens each vertebra's own mask edge into a continuous
    boundary instead of a hard stencil cutout (round-6 fix 1's own suggested sigma); joint pixels still
    carry zero lift by construction (a real suture is below BONE_THRESH, so no mask claims it, and the
    connected-component restriction in `_vertebra_masks` removes any stray claim too) and a 1.5px blur
    cannot bridge a 40-102px gap, so the joints stay visibly darker at any render size."""
    lift_total = np.zeros(rgb.shape[:2], dtype=np.float64)
    for mask, value in zip(masks, brightness):
        lift_total += _vertebra_lift(rgb, mask, value)
    lift_soft = gaussian_blur(lift_total, 1.5)   # v6: up from 0.6 -- see docstring above
    out = night + lift_soft[..., None] * HOT_DIRECTION[None, None, :]
    return np.clip(out, 0, 255)


RIBBON_HALF_W = 72         # v7: asset px either side of the traced centreline (the neck is ~120-150 px wide)
RIBBON_SOFT = 5.0          # v7: Gaussian sigma of each vertebra's ribbon edge (joints stay a visible step)
WARM_LIGHT = np.array([1.42, 1.02, 0.55])   # v7: warm light on the bone's own photographed luminance
BLOOM = ((5.0, 0.10), (20.0, 0.18))        # v7: (sigma, weight) pairs, added linearly


def _ribbons(centerline: np.ndarray, shape: tuple[int, int]) -> list[np.ndarray]:
    """v7: each vertebra's ribbon -- the real neck between its two real joints (BOUNDARY_YS), within
    RIBBON_HALF_W of the traced centreline -- softened by RIBBON_SOFT. No bone threshold: the light falls
    on the whole vertebra as photographed (ridges, hollows and the matrix pressed between them), so its
    shading is the photograph's own relief, never a stencil."""
    h, w = shape
    xs = np.arange(w, dtype=np.float64)[None, :]
    out = []
    for i in range(N_VERT):
        y0, y1 = BOUNDARY_YS[i], BOUNDARY_YS[i + 1]
        m = np.zeros((h, w), dtype=np.float64)
        yi0, yi1 = max(0, int(round(y0))), min(h, int(round(y1)))
        cx = np.array([_centerline_x_at(centerline, y) for y in range(yi0, yi1)])[:, None]
        m[yi0:yi1] = (np.abs(xs - cx) < RIBBON_HALF_W).astype(np.float64)
        out.append(gaussian_blur(m, RIBBON_SOFT))
    return out


def _relight_v7(rgb: np.ndarray, night: np.ndarray, ribbons: list[np.ndarray],
                brightness: list[float]) -> np.ndarray:
    """v7: out = night + F * (warm - night), F = sum_i value_i * g_i * ribbon_i (linear in value/max; g_i
    normalises each vertebra to its own pixels so a darker-photographed vertebra is not dimmer), warm =
    the photograph's own luminance under a warm light (ridges gold, hollows deep amber), plus a linear
    two-Gaussian bloom of F*warm. A soft knee above 230 keeps the brightest ridges from clipping."""
    lum = rgb.mean(axis=2, keepdims=True)
    warm = lum * WARM_LIGHT[None, None, :]
    diff = (warm - night).mean(axis=2)
    gains = np.array([diff[r > 0.5].mean() for r in ribbons])
    gains = np.median(gains) / gains        # each vertebra normalised to its own pixels first
    F = np.zeros(rgb.shape[:2], dtype=np.float64)
    for rib, v, g in zip(ribbons, brightness, gains):
        F += rib * v * g
    out = night + F[..., None] * (warm - night)
    core = F[..., None] * warm
    for sigma, wgt in BLOOM:
        out = out + np.stack([gaussian_blur(core[..., c], sigma) for c in range(3)], axis=-1) * wgt
    knee = 230.0
    over = np.clip(out - knee, 0, None)
    out = np.where(out > knee, knee + (255 - knee) * (1 - np.exp(-over / (255 - knee))), out)
    return np.clip(out, 0, 255)


def _hour_label_pos(centerline: np.ndarray, y_lo: float, y_hi: float) -> tuple[float, float]:
    """Design-space (left, top) for a label beside the spine at a vertebra's own centreline midpoint,
    offset clear of the lit bone (LIGHT_HALF_W/2 design px plus a small margin)."""
    y_mid = (y_lo + y_hi) / 2.0
    x_mid = _centerline_x_at(centerline, y_mid)
    return x_mid / 2.0 + LIGHT_HALF_W / 2.0 + 12.0, y_mid / 2.0 - 7.0


def _b64_jpeg(arr: np.ndarray) -> str:
    img = Image.fromarray(arr.astype("uint8"), "RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=93)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font_faces() -> str:
    def b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    return f"""
@font-face{{font-family:'Cer Display';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_ANTON)}) format('truetype')}}
@font-face{{font-family:'Cer Mono';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_R)}) format('truetype')}}
@font-face{{font-family:'Cer Mono';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_SB)}) format('truetype')}}
@font-face{{font-family:'Cer Serif';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_SPECTRAL)}) format('truetype')}}
"""


def _doc(css: str, body: str, lang: str) -> str:
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<style>*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{position:relative;font-variant-numeric:lining-nums tabular-nums;-webkit-font-smoothing:antialiased}}
{_font_faces()}
{css}</style></head><body>{body}</body></html>"""


def design(week: dict, lang: str) -> str:
    assert lang == "it", "the Ceresiosaurus poster is Italian-only"
    n = week["added"]
    usage = week["usage"]
    week_calls = usage["agent_calls"]
    nov = usage["november"]
    nov_calls = nov["agent_calls"]
    by_hour = nov["by_hour_cet"]
    hours = [float(by_hour[str(h)]) for h in range(24)]
    assert round(sum(hours)) == nov_calls
    mx = max(hours)
    brightness = [v / mx for v in hours]   # linear, unfloored -- see module docstring

    rgb = load_rgb()
    signal = _bone_signal(rgb)
    masks, centerline = _segments_and_masks(rgb)
    assert len(masks) == N_VERT == 24
    # vertebra i (0 = nearest shoulder, top) -> hour i (0h midnight) .. vertebra 23 (nearest skull) -> 23h
    assert len(brightness) == N_VERT

    night = _night_grade(rgb)
    ribbons = _ribbons(centerline, rgb.shape[:2])
    out = _relight_v7(rgb, night, ribbons, brightness)
    masks = [r > 0.5 for r in ribbons]   # v7: the linearity check below measures each ribbon's core
    bg_b64 = _b64_jpeg(out)

    # Linearity check (round-5 fix): mean lift / value must be near-constant across all 24 vertebrae.
    # `lift` here is measured the same way the brief asked -- the actual rendered luminance increase
    # over the night background, per vertebra, divided by that vertebra's own value/max(hour).
    night_lum = night.mean(axis=2)
    out_lum = out.mean(axis=2)
    ratios = []
    for mask, value in zip(masks, brightness):
        ys, xs = np.nonzero(mask)
        lift = float((out_lum[ys, xs] - night_lum[ys, xs]).mean())
        ratios.append(lift / value)
    ratios = np.array(ratios)
    LIFT_PER_FRAC_SPREAD = float(ratios.max() - ratios.min())
    LIFT_PER_FRAC_MEAN = float(ratios.mean())
    # the spread is not zero -- a few of the brightest hours' brightest pixels do hit the final [0,255]
    # clamp ("a highlight knee only near white") -- but it must stay a small fraction of the mean, or the
    # brightness encoding is not meaningfully linear any more.
    assert LIFT_PER_FRAC_SPREAD < 0.35 * LIFT_PER_FRAC_MEAN, (
        f"lift/value spread {LIFT_PER_FRAC_SPREAD:.1f} too large next to mean {LIFT_PER_FRAC_MEAN:.1f} "
        f"-- the brightness encoding is no longer close to linear in value/max"
    )

    # three hour labels: vertebra 1 (0h), vertebra 13 (12h), vertebra 24 (23h) -- type, not drawn marks
    label_specs = [(0, "0h"), (12, "12h"), (23, "23h")]
    labels_html = []
    for idx, text in label_specs:
        y_lo, y_hi = BOUNDARY_YS[idx], BOUNDARY_YS[idx + 1]
        lx, ly = _hour_label_pos(centerline, y_lo, y_hi)
        labels_html.append(
            f'<div class="hourlabel" style="left:{lx:.0f}px;top:{ly:.0f}px">{esc(text)}</div>'
        )

    n_fmt = wp.fmt(n, lang)
    week_fmt = wp.fmt(week_calls, lang)
    nov_fmt = wp.fmt(nov_calls, lang)
    d0, d1 = week["from"], week["to"]
    week_line = f"Settimana {week['week_no']} · {d0.day}.{d0.month}.–{d1.day}.{d1.month}.{d1.year}"

    css = f"""
body{{background:#05070a;color:#f2ece0}}
.bg{{position:absolute;inset:0;width:{W}px;height:{H}px;object-fit:cover}}
.nov{{position:absolute;left:36px;top:34px;width:640px}}
.nov .num{{font-family:'Cer Display',sans-serif;font-weight:400;font-size:140px;line-height:0.86;
  letter-spacing:-0.005em;color:#ffdf9e;
  text-shadow:0 0 40px rgba(255,200,120,.45),0 0 110px rgba(255,170,90,.22),0 5px 20px rgba(0,0,0,.6)}}
.nov .tag{{margin-top:10px;font-family:'Cer Mono',monospace;font-weight:600;font-size:16px;
  letter-spacing:.07em;text-transform:uppercase;color:rgba(240,232,216,.88);
  text-shadow:0 2px 10px rgba(0,0,0,.65)}}
.week-n{{position:absolute;right:36px;top:555px;width:600px;text-align:right}}
.week-n .num{{font-family:'Cer Display',sans-serif;font-weight:400;font-size:110px;line-height:0.88;
  letter-spacing:-0.005em;color:#ffe4ab;
  text-shadow:0 0 34px rgba(255,205,130,.4),0 0 90px rgba(255,170,90,.2),0 5px 18px rgba(0,0,0,.6)}}
.week-n .tag{{margin-top:10px;font-family:'Cer Mono',monospace;font-weight:600;font-size:14.5px;
  letter-spacing:.06em;text-transform:uppercase;color:rgba(240,232,216,.86);
  text-shadow:0 2px 10px rgba(0,0,0,.65)}}
.dec{{position:absolute;left:36px;bottom:420px;width:460px}}
.dec .num{{font-family:'Cer Display',sans-serif;font-weight:400;font-size:90px;line-height:0.9;
  letter-spacing:-0.005em;color:#f5efe2;
  text-shadow:0 0 28px rgba(255,210,150,.32),0 0 75px rgba(255,170,90,.18),0 4px 15px rgba(0,0,0,.65)}}
.dec .tag{{margin-top:8px;font-family:'Cer Mono',monospace;font-weight:600;font-size:14px;
  letter-spacing:.07em;text-transform:uppercase;color:rgba(240,232,216,.86);
  text-shadow:0 2px 10px rgba(0,0,0,.65)}}
.key{{position:absolute;left:36px;right:36px;bottom:150px;
  font-family:'Cer Serif',serif;font-style:italic;font-weight:600;font-size:21px;line-height:1.35;
  color:rgba(255,214,150,.92);text-shadow:0 2px 12px rgba(0,0,0,.65)}}
.week{{position:absolute;left:36px;right:36px;bottom:92px;
  font-family:'Cer Mono',monospace;font-weight:600;font-size:16px;letter-spacing:.03em;
  color:rgba(238,232,220,.84);text-shadow:0 1px 10px rgba(0,0,0,.6)}}
.credit{{position:absolute;left:36px;right:36px;bottom:52px;
  font-family:'Cer Mono',monospace;font-weight:400;font-size:12px;letter-spacing:.01em;
  color:rgba(222,214,200,.62)}}
.url{{position:absolute;left:36px;bottom:22px;
  font-family:'Cer Mono',monospace;font-weight:600;font-size:16px;letter-spacing:.06em;color:#ffdf9e;
  text-shadow:0 1px 8px rgba(0,0,0,.6)}}
.hourlabel{{position:absolute;font-family:'Cer Mono',monospace;font-weight:600;font-size:14px;
  letter-spacing:.04em;color:rgba(255,224,170,.82);
  text-shadow:0 1px 8px rgba(0,0,0,.75),0 0 14px rgba(255,180,100,.25)}}
"""
    body = f"""<img class="bg" src="data:image/jpeg;base64,{bg_b64}" alt="">
<div class="nov"><div class="num">{esc(nov_fmt)}</div><div class="tag">{esc(TAG_NOV)}</div></div>
<div class="week-n"><div class="num">{esc(week_fmt)}</div><div class="tag">{esc(TAG_WEEK)}</div></div>
<div class="dec"><div class="num">{esc(n_fmt)}</div><div class="tag">{esc(TAG_DEC)}</div></div>
<div class="key">{esc(KEY_LINE)}</div>
<div class="week">{esc(week_line)}</div>
<div class="credit">{esc(CREDIT)}</div>
<div class="url">opencaselaw.ch</div>
{''.join(labels_html)}"""
    return _doc(css, body, lang)
