"""Week 49 (27 November - 3 December 2026), French: Grasset's "Novembre" -- a calendar page for its

v6 (coordinator; v5 kept as weekly_poster_w49_novembre_v5.py, an unfinished agent rewrite with a
tighter crop as _v6wip.py): same 30 hand-grouped marks. The plate goes deeper into dusk (level 0.30),
and `_relight_v6` is strictly linear: each mark moves from its dusk colour towards its own printed
colour under a warm light by frac*g_i (g_i normalises each mark to its own pixels), with a linear
two-Gaussian bloom. Figures: 2'579'892 and 673'026 in the dark upper left facing Grasset's NOVEMBRE,
923 upright in the plate's own pale border panel; no rotated type. The old `_relight` is kept below
for history; `design()` prints the measured lift/frac spread.
own month.

Source: Eugène Grasset (Lausanne 1845 - Sceaux 1917), "Novembre", a plate of the calendar "La Belle
Jardinière", 1896, colour lithograph (weekly_poster_w49_assets/novembre/SOURCES.json). Two CC0 scans
are on disk; `source.jpg` (3532x4800, Flickr, "Halloween HJB", clean saturated colour) is used --
`source_alt1.jpg` (Paris Musées / Musée Carnavalet G.24925, 4544x5336) is the same plate but a faded,
desaturated sheet mounted on board with a wide visible mat, which would have meant either a much
smaller crop of the plate itself or carrying mat/board into a "full-bleed" poster; the Flickr scan's
own colour and resolution are both better for this. Credit line below names Grasset, the work, the
calendar and 1896; CC0 needs no "modified" notice.

The plate's own printed frame is measured off its pixels (dark double rule, found as the first/last
column per row under luminance 150 and the first/last row per column, scanning several rows/columns
from the middle out): x 377-3116, y 681-4311 on the source's own axes, essentially constant across
scans (the double rule is a few px off a true rectangle only from paper cockle). A full-bleed 4:5 crop
has to come out of that 2739x3630 box: at the frame's own width a 4:5 box would be only 3424 tall
(3630 available, 206px to spare) -- height-limited, not width-limited, so the crop uses the frame's
own full width. The 206px is cut entirely from the top (sky and bare branches, the least-asked-about
part of the plate), landing the crop at (377, 891)-(3113, 4311), exactly 2736x3420 = 4:5. That
trims the very top loop of the grey ribbon bow over the NOVEMBRE lozenge -- a disclosed deviation
accepted so the empty cartouche (left) and empty bottom banner (the calendar's own two blank fields,
where the dates would have been printed) stay completely in frame, together with the entire flower
bush, the basket and the red-leaved shrub. The crop is then resized (Lanczos) straight to 2160x2700,
exactly the poster's 2x asset resolution and exactly 0.7895x the crop's own native pixels (a mild
downscale, so real print grain and the halftone of the orange ink both stay visible, not smoothed).

The lit marks are the plate's own red/orange flower heads and red-orange oak leaves (an iris-flowered
gladiolus-type bloom printed in one saturated orange-red ink over a pale ground, and the red-orange
leaves of the shrub the woman stands beside), found by colour, not drawn. A pixel counts as
"flower-red" where, on the resized asset, red clears green by more than 35 and red clears blue by more
than 55 (red itself above 90) -- thresholds set by sampling real flower-orange (~ (190,75,18),
(168,101,33)) against the plate's own closest other warm colours: the sepia/tan background hatching
(~ (163,144,101), red-green gap ~19) and the dark bark of the tree (near-black, fails the red>90 floor)
both sit well clear of the flower reading, so the same thresholds that catch every petal catch neither.
Detection runs over two hand-traced fields: FIELD (1480,870)-(2150,1870), the whole flower group the
woman is picking from including the loose blooms in her hand and her basket, and SHRUB
(280,1380)-(900,2550), the red-leaved shrub at the plate's left/middle-left. One further hand-cut
exclusion, EXCL_BASKET (1470,1755)-(1710,1875), removes the basket's own woven wicker -- striped in the
same orange ink as the flowers it holds -- from FIELD.

v1-v3 picked the 30 largest raw connected components by pixel count and called each one a "mark." A
flower head's petals are usually several components (the plate's own black ink separates petal lobes),
so that gave about 12 real flower heads split across most of the 30 marks -- not 30 whole elements, and
not checkable by eye. v4 instead numbers every surviving component on a 100%-scale debug overlay
(scratch only, not shipped: `/tmp/novembre_view/debug/flower_components2.png` + zoom crops) and groups
them by hand, by proximity plus a direct look at each candidate merge -- the same hand-traced-region
convention this file already uses for FIELD/SHRUB/EXCL_BASKET, just applied component-by-component. 37
raw components survive a 150px noise floor in FIELD (`assert len(flower_candidates) == 37`); grouped
into 13 whole flower heads (FLOWER_GROUPS, each a list of component indices into the (y,x)-sorted
candidate list). SHRUB yields 22 raw components, of which 3 are a visibly different pale-yellow leaf
(sampled mean green ~161-171 against ~65-85 for the red-orange leaves -- `LEAF_GREEN_MAX = 130` keeps
only the latter, `assert len(leaf_candidates) == 19`); grouped into 17 whole leaves (LEAF_GROUPS). One
flower group (the lower stem bloom) is split into two marks on a visible seam found while checking the
merge by eye (`/tmp/novembre_view/debug/f7_zoom.png`), which is what brings the flower count to 13
rather than 12. 13 + 17 = 30 (`assert len(marks) == N_MARKS == 30`), one whole flower head or one whole
leaf per mark, no petal fragments and no half-leaves.

The 30 marks are put in reading order -- the shrub's 17 leaves first (top to bottom), then the 13
flower heads (top to bottom, left to right within a height band) -- and matched one-for-one, in that
order, to November's 30 UTC days (`usage["november"]["by_day"]`, sorted 2026-11-01 .. 2026-11-30): left
shrub first, then the flowers the woman is picking, which is a readable order, not a quantity order --
which mark is "biggest" and which day is "busiest" are unrelated.

Each matched mark is relit on its own real pixels only. Brightness is linear in that day's own
agent-call count divided by November's busiest day (135,884, 2026-11-05) -- no floor, no gamma on that
ratio: November's quietest day, 2026-11-14 (34,534 calls, ratio 0.254), is a visibly dim ember next to
2026-11-05's full warm bloom, not darkness, because the real data never gets close to zero. Within a
mark's own box a second, separate factor -- the pixel's own normalised luminance, percentile-stretched
to that mark's own pixel range -- keeps the petal's or leaf's real printed shading (the ink is not
flat; every petal and every leaf already has a lighter face and a darker fold) instead of flattening it
to one solid tint; this factor has no bearing on the day's count, it only keeps the mark's own texture
honest, per the brief. The two factors multiply. The rest of the plate -- the unchosen flowers and
leaves, the basket, the woman, the bare trees -- is pushed toward a deep November dusk first
(colour kept and even lifted a touch before the drop in level, so the dusk reads as darker ink, not
flatter/greyer ink; gamma-deepened harder than v1-v3 so shadows fall away while highlight hue survives;
vignetted) so the 30 lit marks are what the eye lands on even at thumbnail size; a true Gaussian bloom
(three box-blur passes, now at three radii -- a tight core, a mid halo and a wide thumbnail-legible
skirt) is screen-blended from each lit mark's own glow in a brighter, more clearly incandescent amber
than v1-v3, and a highlight-knee tonemap keeps 2026-11-05's mark from blowing out to flat white.

Headline figures sit where the calendar's own dates were meant to go. v1-v3 split the cartouche's own
140 design-px width between two rotated spines, which could not both clear label size; v4 keeps only
the week's new-decisions figure (923) there, spun 90 degrees the way a spine or a filing tab is
lettered, now set at the cartouche's own full width (well over 100 design-px of cap height) with its
label moved to plain upright caption text above it, since that is what no longer fits turned sideways
at this size -- still ordinary HTML type on the cartouche's blank paper, not a mark under design rule 1
(image pixels). The week's call total (673'026) moves out of the cartouche entirely, upright, onto the
bottom banner above November's own total, which keeps its place as the single biggest figure on the
poster since it is this round's new number; the key line sits on its own line above both banner
figures, on a darkened band of the artwork, so it no longer crowds either the banner or the credit
line below it.

    design(week, lang) -> str      # a complete 1080x1350 HTML page, lang == "fr" only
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

ASSETS = Path(__file__).with_name("weekly_poster_w49_assets") / "novembre"
SOURCE = ASSETS / "source.jpg"
SRC_CROP = (377, 891, 3113, 4311)      # (x0,y0,x1,y1) on the 3532x4800 original -- 2736x3420, 4:5
ASSET_W, ASSET_H = 2160, 2700           # exactly 2x design space

FONTS = Path(__file__).with_name("weekly_poster_w49_assets") / "fonts"
F_ANTON = FONTS / "Anton-Regular.ttf"
F_MONO_R = FONTS / "IBMPlexMono-Regular.ttf"
F_MONO_SB = FONTS / "IBMPlexMono-SemiBold.ttf"
F_SPECTRAL = FONTS / "Spectral-SemiBold.ttf"

N_MARKS = 30                      # the 30 days of November, one whole flower head or leaf each
SEED_GLOW = 7703

# ---- detection fields (asset px) -------------------------------------------------------------------
FIELD = (1480, 870, 2150, 1870)                 # the whole flower bush, hand-held blooms and basket
SHRUB = (280, 1380, 900, 2550)                  # the red-leaved shrub at left/middle-left
EXCL_BASKET = (1470, 1755, 1710, 1875)          # the basket's own woven wicker -- not a flower
MIN_AREA = 150                                   # noise floor on connected components
LEAF_GREEN_MAX = 130                             # mean green channel: red-orange leaf vs pale-yellow leaf

# flower-red / orange threshold (see module docstring for the sampled colours behind these numbers)
RG_MIN = 35
RB_MIN = 55
R_MIN = 90

# Hand-curated whole-element groups: each list is 1-based indices into the (cy,cx)-sorted candidate
# list for that field (flower_candidates() / leaf_candidates()), built by numbering every raw
# component on a scratch-only debug overlay and checking each proposed merge by eye -- see module
# docstring. Raw candidate counts are asserted in the two *_candidates() functions below, so a change
# in the source crop or the colour thresholds fails loudly here rather than silently reshuffling marks.
FLOWER_GROUPS = [
    [3], [2, 4], [5, 7, 8, 9], [6, 10], [11, 13, 14], [12],
    [15], [16, 17, 18], [19, 20, 21], [23, 24, 27, 31], [25, 28, 29, 30, 33], [26, 32, 34], [35, 36],
]
LEAF_GROUPS = [
    [1], [2], [3], [4], [5], [6], [7], [8], [9], [10],
    [11, 12], [13], [14], [15], [16], [17], [18, 19],
]

# cartouche (asset px): the plate's own blank vertical field, left of the tree
CARTOUCHE = (40, 1490, 320, 2390)

CREDIT = "Eugène Grasset, Novembre, La Belle Jardinière, 1896 · CC0"
KEY_LINE = "Chaque fleur ou feuille allumée : un jour de novembre, plus vive avec plus de requêtes."
TAG_BANNER = "REQUÊTES D’AGENTS IA EN NOVEMBRE"
LABEL_DECISIONS = "NOUVELLES DÉCISIONS"
LABEL_WEEK = "REQUÊTES D’AGENTS IA CETTE SEMAINE"


# ---- shared image primitives (true Gaussian via 3 box passes) -------------------------------------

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
    """rgb float64 2160x2700x3: the full-bleed plate crop, resized to the 2x asset resolution."""
    im = Image.open(SOURCE).convert("RGB")
    assert im.size == (3532, 4800), f"unexpected source size {im.size}"
    crop = im.crop(SRC_CROP)
    assert crop.size == (2736, 3420), f"unexpected crop size {crop.size}"
    assert crop.size[0] / crop.size[1] == 0.8, "crop is not 4:5"
    up = crop.resize((ASSET_W, ASSET_H), Image.LANCZOS)
    return np.asarray(up, dtype=np.float64)


def flower_mask(rgb: np.ndarray) -> np.ndarray:
    """Boolean mask of the plate's own flower-orange ink (see module docstring for the thresholds)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mask = (r - g > RG_MIN) & (r - b > RB_MIN) & (r > R_MIN)
    mask[EXCL_BASKET[1]:EXCL_BASKET[3], EXCL_BASKET[0]:EXCL_BASKET[2]] = False
    return mask


def label_components(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """8-connected flood fill over a boolean array -- no scipy in this venv."""
    h, w = mask.shape
    labeled = np.zeros((h, w), dtype=np.int32)
    visited = np.zeros((h, w), dtype=bool)
    current = 0
    ys, xs = np.nonzero(mask)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue
        current += 1
        stack = [(sy, sx)]
        visited[sy, sx] = True
        while stack:
            cy, cx = stack.pop()
            labeled[cy, cx] = current
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0:
                        continue
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        stack.append((ny, nx))
    return labeled, current


def _components_in(rgb: np.ndarray, field: tuple[int, int, int, int]) -> list[dict]:
    """Every real flower-ink connected component in `field`, area >= MIN_AREA pixels, as absolute
    (ys, xs) index arrays into the full 2160x2700 asset, sorted (cy, cx) -- each one a real printed
    petal or leaf mass, not a drawn shape (see module docstring)."""
    x0, y0, x1, y1 = field
    mask = flower_mask(rgb)
    sub = mask[y0:y1, x0:x1]
    labeled, n = label_components(sub)
    comps = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero(labeled == i)
        if len(ys) < MIN_AREA:
            continue
        ys, xs = ys + y0, xs + x0
        comps.append({"ys": ys, "xs": xs, "area": int(len(ys)),
                       "cy": float(ys.mean()), "cx": float(xs.mean())})
    comps.sort(key=lambda c: (c["cy"], c["cx"]))
    return comps


def flower_candidates(rgb: np.ndarray) -> list[dict]:
    """The 37 raw flower-ink components in FIELD (see module docstring) -- the list FLOWER_GROUPS
    indexes into, 1-based."""
    comps = _components_in(rgb, FIELD)
    assert len(comps) == 37, (
        f"flower candidate count changed ({len(comps)} != 37) -- FLOWER_GROUPS needs re-checking "
        "against a fresh debug overlay before this can be trusted"
    )
    return comps


def leaf_candidates(rgb: np.ndarray) -> list[dict]:
    """The 19 red-orange leaf components in SHRUB (see module docstring) -- the list LEAF_GROUPS
    indexes into, 1-based. 3 pale-yellow leaf components are detected but excluded by LEAF_GREEN_MAX
    before this count, so they never enter LEAF_GROUPS."""
    comps = _components_in(rgb, SHRUB)
    assert len(comps) == 22, (
        f"shrub candidate count changed ({len(comps)} != 22) -- re-run the colour check before "
        "trusting LEAF_GROUPS"
    )
    g = rgb[..., 1]
    red = [c for c in comps if float(g[c["ys"], c["xs"]].mean()) < LEAF_GREEN_MAX]
    assert len(red) == 19, (
        f"red-orange leaf count changed ({len(red)} != 19) -- LEAF_GROUPS needs re-checking against "
        "a fresh debug overlay before this can be trusted"
    )
    return red


def _merge_group(comps: list[dict], idxs: list[int]) -> dict:
    """One whole mark (a flower head or a leaf) built from one or more raw components that a visual
    check on the debug overlay confirmed belong to the same real printed element."""
    parts = [comps[i - 1] for i in idxs]
    ys = np.concatenate([p["ys"] for p in parts])
    xs = np.concatenate([p["xs"] for p in parts])
    return {"ys": ys, "xs": xs, "area": int(sum(p["area"] for p in parts)),
            "cy": float(ys.mean()), "cx": float(xs.mean())}


def choose_marks(rgb: np.ndarray) -> list[dict]:
    """The 30 hand-curated whole-element marks (13 flower heads + 17 leaves, FLOWER_GROUPS +
    LEAF_GROUPS), put in reading order -- the shrub's leaves first (top to bottom), then the flowers
    (top of the bush to the basket, left to right within a height band) -- so mark 0 is November's
    first day and mark 29 its last. See module docstring."""
    flowers = flower_candidates(rgb)
    leaves = leaf_candidates(rgb)
    flower_marks = [_merge_group(flowers, idxs) for idxs in FLOWER_GROUPS]
    leaf_marks = [_merge_group(leaves, idxs) for idxs in LEAF_GROUPS]
    assert len(flower_marks) == 13, f"expected 13 flower marks, got {len(flower_marks)}"
    assert len(leaf_marks) == 17, f"expected 17 leaf marks, got {len(leaf_marks)}"
    flower_marks.sort(key=lambda m: (m["cy"], m["cx"]))
    leaf_marks.sort(key=lambda m: (m["cy"], m["cx"]))
    marks = leaf_marks + flower_marks
    assert len(marks) == N_MARKS == 30, f"expected 30 marks, got {len(marks)}"
    return marks


# ---- render -----------------------------------------------------------------------------------------

def _dusk_grade(rgb: np.ndarray) -> np.ndarray:
    """The plate pushed toward a deep November dusk -- darker, not greyer: saturation is lifted a
    touch before the level drop (so warm hue survives in what light remains), the level drop and the
    gamma deepen harder than v1-v3 (level 0.58->0.40, gamma 1.22->1.45), and the vignette is a little
    stronger -- before any mark is relit, so the 30 lit marks read clearly against it even at
    thumbnail size, while the rest of the plate still shows Grasset's own colour, just dimmed into
    dusk rather than drained to grey."""
    h, w, _ = rgb.shape
    norm = np.clip(rgb / 255.0, 0, 1)
    lum = norm.mean(axis=2, keepdims=True)
    boosted = np.clip(lum + (norm - lum) * 1.22, 0, 1)        # +22% saturation, pre-darkening
    cooled = boosted.copy()
    cooled[..., 0] *= 0.80
    cooled[..., 1] *= 0.86
    cooled[..., 2] *= 0.98
    cooled = np.clip(cooled, 0, 1) ** 1.45
    graded = cooled * 0.30 * 255.0          # v6: 0.40 -> 0.30, the plate deeper into dusk

    yy = np.arange(h, dtype=np.float64) / h
    vign = 1.0 - 0.33 * np.exp(-((yy - 0.47) ** 2) / (2 * 0.48 ** 2))
    vign_edge = 1.0 - 0.30 * (np.exp(-(yy / 0.09) ** 2) + np.exp(-((1 - yy) / 0.12) ** 2))
    graded = graded * (vign * vign_edge)[:, None, None]
    return np.clip(graded, 0, 255)


def _relight(rgb: np.ndarray, night: np.ndarray, marks: list[dict], by_day: dict[str, int]) -> np.ndarray:
    """Each of the 30 chosen marks (flower head or leaf) recoloured from the night-dusk body colour
    toward a warm incandescent amber on its own pixels: brightness is the product of (a) that mark's
    own pixel luminance, percentile-stretched within its own box -- real printed shading kept, not
    flattened -- and (b) that day's own agent-call count divided by November's busiest day, LINEAR, no
    floor, no gamma on the ratio (design rule 5). Bloomed with a true Gaussian at three radii -- a
    tight core, a mid halo and a wide skirt that is what actually carries the glow down to thumbnail
    size -- and screen-blended with a highlight-knee tonemap pushed harder than v1-v3 so the warm/dusk
    contrast reads at a glance, not just at 100%."""
    days = sorted(by_day)
    assert len(days) == N_MARKS == len(marks)
    max_day = max(by_day.values())

    h, w, _ = rgb.shape
    lum = rgb.mean(axis=2) / 255.0
    core_amp = np.zeros((h, w), dtype=np.float64)
    core_col = np.zeros((h, w, 3), dtype=np.float64)

    hot = np.array([255, 197, 108], dtype=np.float64)
    fractions = []
    for mark, day in zip(marks, days):
        ys, xs = mark["ys"], mark["xs"]
        frac = by_day[day] / max_day              # linear, no floor, no gamma
        fractions.append(frac)
        patch = lum[ys, xs]
        lo, hi = np.percentile(patch, 3), np.percentile(patch, 97)
        pixel_amp = np.clip((patch - lo) / max(hi - lo, 1e-6), 0, 1) ** 1.2
        strength = pixel_amp * frac                # the day's own count, linearly, times own texture
        body = night[ys, xs] / 255.0 * 255.0
        col = body + (hot - body) * np.clip(strength, 0, 1)[:, None]
        core_amp[ys, xs] += strength
        core_col[ys, xs] += strength[:, None] * col

    soft = gaussian_blur(core_amp, 1.0)
    halo = gaussian_blur(core_amp, 11.0)
    wide = gaussian_blur(core_amp, 22.0)
    soft_col = np.zeros_like(core_col)
    for c in range(3):
        soft_col[..., c] = gaussian_blur(core_col[..., c], 1.0)
    halo_col = np.stack([gaussian_blur(core_col[..., c], 11.0) for c in range(3)], axis=-1)
    wide_col = np.stack([gaussian_blur(core_col[..., c], 22.0) for c in range(3)], axis=-1)

    env_core = 1 - np.exp(-soft * 3.1)
    env_halo = 1 - np.exp(-halo * 1.1)
    env_wide = 1 - np.exp(-wide * 0.65)
    avg_col = np.divide(soft_col, np.maximum(soft[..., None], 1e-6))
    halo_avg = np.divide(halo_col, np.maximum(halo[..., None], 1e-6))
    wide_avg = np.divide(wide_col, np.maximum(wide[..., None], 1e-6))
    glow = (avg_col * env_core[..., None]
            + halo_avg * env_halo[..., None] * 0.42
            + wide_avg * env_wide[..., None] * 0.20)

    bg_n = np.clip(night, 0, 255) / 255.0
    glow_n = np.clip(glow, 0, 255) / 255.0
    out = (1 - (1 - bg_n) * (1 - glow_n)) * 255.0
    return np.clip(out, 0, 255), fractions


WARM = np.array([1.22, 0.98, 0.60])       # v6: lit mark = its own printed colour x WARM + LIFT
LIFT = np.array([72.0, 40.0, 4.0])
BLOOM = ((4.0, 0.16), (22.0, 0.30))       # v6: (sigma, weight), added linearly


def _relight_v6(rgb: np.ndarray, night: np.ndarray, marks: list[dict], by_day: dict[str, int]):
    """v6 (coordinator): strictly linear. Each mark moves from its dusk colour towards its own printed
    colour under a warm light (rgb*WARM+LIFT: orange flowers to amber, red leaves to vermilion) by
    frac*g_i, where frac = day / busiest day and g_i normalises each mark to its own pixels (equal mean
    luminance lift at frac 1). Bloom = two Gaussians of the lit core, added linearly; a shared soft knee
    above 232 only touches near-white pixels. Returns the image and the per-mark lift/frac."""
    days = sorted(by_day)
    assert len(days) == N_MARKS == len(marks)
    peak = max(by_day.values())
    fracs = [by_day[d] / peak for d in days]
    target = np.clip(rgb * WARM + LIFT, 0, 255)
    diff = (target - night).mean(axis=2)
    lifts = np.array([diff[m["ys"], m["xs"]].mean() for m in marks])
    gains = np.median(lifts) / lifts
    out = night.copy()
    core = np.zeros_like(rgb)
    h, w, _ = rgb.shape
    for m, f, g in zip(marks, fracs, gains):
        mask = np.zeros((h, w))
        mask[m["ys"], m["xs"]] = 1.0
        a = np.clip(gaussian_blur(mask, 0.8) * f * g, 0, 1)
        out = out + (target - out) * a[..., None]
        core[m["ys"], m["xs"]] = target[m["ys"], m["xs"]] * min(f * g, 1.0)
    for sigma, wgt in BLOOM:
        out = out + np.stack([gaussian_blur(core[..., c], sigma) for c in range(3)], axis=-1) * wgt
    knee = 232.0
    over = np.clip(out - knee, 0, None)
    out = np.where(out > knee, knee + (255 - knee) * (1 - np.exp(-over / (255 - knee))), out)
    lum_lift = (np.clip(out, 0, 255) - night).mean(axis=2)
    ratios = [lum_lift[m["ys"], m["xs"]].mean() / f for m, f in zip(marks, fracs)]
    return np.clip(out, 0, 255), fracs, ratios


def _b64_jpeg(arr: np.ndarray) -> str:
    img = Image.fromarray(arr.astype("uint8"), "RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=93)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font_faces() -> str:
    def b64(path: Path) -> str:
        return base64.b64encode(path.read_bytes()).decode("ascii")

    return f"""
@font-face{{font-family:'Nov Display';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_ANTON)}) format('truetype')}}
@font-face{{font-family:'Nov Mono';font-weight:400;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_R)}) format('truetype')}}
@font-face{{font-family:'Nov Mono';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_MONO_SB)}) format('truetype')}}
@font-face{{font-family:'Nov Serif';font-weight:600;font-style:normal;font-display:block;
  src:url(data:font/ttf;base64,{b64(F_SPECTRAL)}) format('truetype')}}
"""


def _doc(css: str, body: str, lang: str) -> str:
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<style>*{{box-sizing:border-box;margin:0;padding:0}}html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{position:relative;font-variant-numeric:lining-nums tabular-nums;-webkit-font-smoothing:antialiased}}
{_font_faces()}
{css}</style></head><body>{body}</body></html>"""


def design(week: dict, lang: str) -> str:
    assert lang == "fr", "the Grasset Novembre poster is French-only"
    n_added = week["added"]
    usage = week["usage"]
    n_week_calls = usage["agent_calls"]
    nov = usage["november"]
    n_nov_calls = nov["agent_calls"]
    assert n_nov_calls == 2579892

    rgb = load_crop()
    marks = choose_marks(rgb)
    assert len(marks) == N_MARKS

    night = _dusk_grade(rgb)
    out, fractions, ratios = _relight_v6(rgb, night, marks, nov["by_day"])
    assert len(fractions) == N_MARKS
    r = np.array(ratios)
    print(f"novembre lift/frac: {r.min():.0f}-{r.max():.0f}, spread {(r.max() - r.min()) / r.mean():.0%} of mean")
    bg_b64 = _b64_jpeg(out)

    n_added_fmt = wp.fmt(n_added, lang)
    n_week_fmt = wp.fmt(n_week_calls, lang)
    n_nov_fmt = wp.fmt(n_nov_calls, lang)
    week_line = f"Semaine {week['week_no']} · 27.11.–3.12.2026"

    cx0, cy0, cx1, cy1 = (v / 2 for v in CARTOUCHE)   # Grasset's own pale border panel, design px
    # v6: the figures stand in the dark upper left (the bare tree against the dusk sky), answering
    # Grasset's own NOVEMBRE lettering in the upper right; 923 stands upright in the plate's own pale
    # border panel at left. The woman, the flowers and the shrub stay clear.
    css = f"""
body{{background:#0a0e14;color:#f3ece0}}
.bg{{position:absolute;inset:0;width:{W}px;height:{H}px;object-fit:cover}}
.figs{{position:absolute;left:46px;top:74px}}
.num{{font-family:'Nov Display',sans-serif;font-weight:400;line-height:.84;letter-spacing:.004em;
  color:#fff0d8;text-shadow:0 0 30px rgba(255,170,90,.45),0 0 90px rgba(255,140,60,.25),0 6px 20px rgba(0,0,0,.8)}}
.tag{{font-family:'Nov Mono',monospace;font-weight:600;letter-spacing:.13em;color:rgba(255,232,204,.9);
  text-shadow:0 2px 10px rgba(0,0,0,.85)}}
.n1{{font-size:150px;color:#ffd79a}} .t1{{font-size:16px;margin-top:10px}}
.n2{{font-size:104px;margin-top:34px}} .t2{{font-size:14px;margin-top:9px}}
.panel{{position:absolute;left:{cx0:.1f}px;top:{cy0:.1f}px;width:{cx1 - cx0:.1f}px;height:{cy1 - cy0:.1f}px;
  display:flex;flex-direction:column;align-items:center;justify-content:flex-start;padding-top:46px;text-align:center}}
.pnum{{font-family:'Nov Display',sans-serif;font-size:84px;line-height:.86;color:#fff0d8;
  text-shadow:0 0 24px rgba(255,170,90,.35),0 4px 14px rgba(0,0,0,.6)}}
.ptag{{margin-top:10px;font-family:'Nov Mono',monospace;font-weight:600;font-size:11px;line-height:1.35;
  letter-spacing:.1em;color:rgba(255,232,204,.92);text-shadow:0 1px 6px rgba(0,0,0,.6)}}
.scrim{{position:absolute;left:0;right:0;top:1230px;bottom:0;
  background:linear-gradient(to bottom, rgba(8,10,14,0) 0%, rgba(8,10,14,.75) 60%, rgba(8,10,14,.85) 100%)}}
.keyline{{position:absolute;left:40px;right:40px;top:1262px;text-align:center;
  font-family:'Nov Serif',serif;font-style:italic;font-weight:600;font-size:20px;line-height:1.3;
  color:rgba(255,222,172,.96);text-shadow:0 2px 14px rgba(0,0,0,.85)}}
.meta{{position:absolute;left:40px;right:40px;bottom:16px;text-align:center;
  font-family:'Nov Mono',monospace;font-weight:400;font-size:12px;letter-spacing:.02em;
  color:rgba(230,220,204,.84);text-shadow:0 1px 8px rgba(0,0,0,.8)}}
.meta .url{{font-weight:600;color:#ffcf96}}
"""
    body = f"""<img class="bg" src="data:image/jpeg;base64,{bg_b64}" alt="">
<div class="figs">
<div class="num n1">{esc(n_nov_fmt)}</div><div class="tag t1">{esc(TAG_BANNER)}</div>
<div class="num n2">{esc(n_week_fmt)}</div><div class="tag t2">{esc(LABEL_WEEK)}</div>
</div>
<div class="panel"><div class="pnum">{esc(n_added_fmt)}</div><div class="ptag">NOUVELLES<br>DÉCISIONS</div></div>
<div class="scrim"></div>
<div class="keyline">{esc(KEY_LINE)}</div>
<div class="meta">{esc(week_line)} · {esc(CREDIT)} · <span class="url">opencaselaw.ch</span></div>"""
    return _doc(css, body, lang)
