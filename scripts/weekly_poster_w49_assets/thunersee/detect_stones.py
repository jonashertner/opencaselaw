"""Pebble candidates for weekly_poster_w49_thunersee.py (v6 crop), written to candidates.npz.

Run from the worktree root:
    .venv/bin/python scripts/weekly_poster_w49_assets/thunersee/detect_stones.py [contact_sheet.jpg]

Hodler draws every pebble with a blue-black outline, so B-G above a threshold marks outline paint.
Those pixels plus the darkest 12 % of the shore band form a barrier. At thresholds 12/8/5 and barrier
dilations 2/4/6/8 (asset resolution, 0.61x the original) the free space is split into 4-connected
components; each component is grown back by its dilation radius (round, thresholded Gaussian) so it
reaches its outline but not over the outline paint, and small holes are closed. A component is a candidate if 900-45,000 px, filling >= 0.42 of its bbox,
aspect 0.33-3.4, not touching the band's top row. Overlapping candidates go to the tightest barrier
(smallest dilation, highest threshold). Masks are saved band-local at asset resolution.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent))
import weekly_poster_w49_thunersee as t  # noqa: E402

HALF_Y0 = t.BAND_Y0  # detection runs at full asset resolution (0.61x the original)


def dil(m, r):
    return m if r == 0 else t.box_blur(m.astype(np.float64), r) > 1e-6


def ero(m, r):
    return m if r == 0 else t.box_blur(m.astype(np.float64), r) > 1 - 1e-6


def dil_round(m, r):
    """Round dilation by ~r px (thresholded Gaussian), so grown masks have no square corners."""
    return t.gaussian_blur(m.astype(np.float64), r / 1.4) > 0.08


def ero_round(m, r):
    return t.gaussian_blur(m.astype(np.float64), r / 1.4) > 0.92


def label(free: np.ndarray) -> np.ndarray:
    """4-connected components: min-label propagation with pointer jumping (labels are flat indices)."""
    h, w = free.shape
    n = h * w
    idx = np.arange(n, dtype=np.int64).reshape(h, w)
    big = n
    lab = np.where(free, idx, big)
    for _ in range(10000):
        m = lab.copy()
        m[1:] = np.minimum(m[1:], lab[:-1]); m[:-1] = np.minimum(m[:-1], lab[1:])
        m[:, 1:] = np.minimum(m[:, 1:], lab[:, :-1]); m[:, :-1] = np.minimum(m[:, :-1], lab[:, 1:])
        m = np.where(free, m, big)
        flat = np.append(m.ravel(), big)
        for _ in range(6):                      # pointer jumping
            flat2 = flat[flat]
            if np.array_equal(flat2, flat):
                break
            flat = flat2
        new = flat[:-1].reshape(h, w)
        if np.array_equal(new, lab):
            break
        lab = new
    return np.where(free, lab + 1, 0)


def main() -> None:
    rgb = t.load_crop()
    half = rgb
    band = half[HALF_Y0:]
    H, W, _ = band.shape
    L = band.mean(-1)
    ridge = band[..., 2] - band[..., 1]
    Lp = np.percentile(L, 12)
    cands = []
    for thr in (12, 8, 5):
        for r in (2, 4, 6, 8):
            free = ~dil((ridge > thr) | (L < Lp), r)
            lab = label(free)
            ids, counts = np.unique(lab[lab > 0], return_counts=True)
            for i, c in zip(ids, counts):
                if not (900 < c < 45000):
                    continue
                ys, xs = np.nonzero(lab == i)
                y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
                if y0 == 0:
                    continue
                bw, bh = x1 - x0 + 1, y1 - y0 + 1
                comp = c / (bw * bh)
                if comp < 0.42 or not (0.33 < bw / bh < 3.4):
                    continue
                m = np.zeros((H, W), bool)
                m[ys, xs] = True
                m = dil_round(m, r) & ~(ridge > thr)      # grown back to, not over, the painted outline
                m = ero_round(dil_round(m, 6), 6) | m
                cands.append(dict(mask=m, area=int(m.sum()), r=r, thr=thr,
                                  cx=float(xs.mean()), cy=float(ys.mean())))
            print(thr, r, len(cands), flush=True)
    cands.sort(key=lambda c: (c["r"], -c["thr"]))
    keep = []
    for c in cands:
        if any((c["mask"] & k["mask"]).sum() > 0.3 * min(c["area"], k["area"]) for k in keep):
            continue
        keep.append(c)
    # a pixel claimed by two kept candidates goes to the earlier (tighter) one
    taken = np.zeros((H, W), bool)
    for k in keep:
        k["mask"] = k["mask"] & ~taken
        taken |= k["mask"]
    print("unique", len(keep))
    masks = np.array([k["mask"] for k in keep])
    np.savez_compressed(HERE / "candidates.npz", masks=np.packbits(masks, axis=-1),
                        shape=np.array([H, W]), half_y0=np.array(HALF_Y0))
    if len(sys.argv) > 1:
        tiles = []
        for i, k in enumerate(keep):
            ys, xs = np.nonzero(k["mask"])
            pad = 30
            Y0, Y1 = max(0, ys.min() - pad), min(H, ys.max() + pad)
            X0, X1 = max(0, xs.min() - pad), min(W, xs.max() + pad)
            crop = band[Y0:Y1, X0:X1].astype(np.uint8).copy()
            mm = k["mask"][Y0:Y1, X0:X1]
            edge = mm & ~(np.roll(mm, 1, 0) & np.roll(mm, -1, 0) & np.roll(mm, 1, 1) & np.roll(mm, -1, 1))
            crop[edge] = [255, 0, 255]
            im = Image.fromarray(crop)
            im.thumbnail((220, 220))
            tile = Image.new("RGB", (230, 250), (20, 20, 20))
            tile.paste(im, (5, 25))
            ImageDraw.Draw(tile).text((6, 5), f"#{i} a={k['area']}", fill=(255, 255, 255))
            tiles.append(tile)
        cols = 8
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 230, rows * 250))
        for j, tl in enumerate(tiles):
            sheet.paste(tl, ((j % cols) * 230, (j // cols) * 250))
        sheet.save(sys.argv[1], quality=88)
        ov = band.copy()
        rng = np.random.default_rng(5)
        for k in keep:
            ov[k["mask"]] = 0.4 * ov[k["mask"]] + 0.6 * rng.integers(80, 255, 3)
        im = Image.fromarray(ov.astype(np.uint8))
        d = ImageDraw.Draw(im)
        for i, k in enumerate(keep):
            d.text((k["cx"] - 6, k["cy"] - 6), str(i), fill=(0, 0, 0))
        im.save(sys.argv[1].replace(".jpg", "_overlay.jpg"), quality=88)


if __name__ == "__main__":
    main()
