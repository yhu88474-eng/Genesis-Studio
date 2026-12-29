"""Subject-independent render styles for GVL output.

These operate on a finished RGB image, so they cannot change the composition.
Each style is a different algorithm (not a color filter): woodcut = quantised
spot colours + carved hatch/edge lines + paper grain; ink = diffused washes +
inked edges + reserved paper whites; papercut = separate flat layers with
cut shadows; pixel = a hard grid + small indexed palette.
"""

from __future__ import annotations

from .lexicon import ZH

import math
import numpy as np
from PIL import Image, ImageFilter, ImageDraw

from . import styles_v1 as _styles_v1

STYLE_IDS = ("none", "woodcut", "ink", "papercut", "pixel", "scifi", "abstract", "watercolor", "oil", "cel", "minimal")
STYLE_LABELS = {
    "none": (ZH["styles"]["none"], "Original"),
    "woodcut": (ZH["styles"]["woodcut"], "Woodcut"),
    "ink": (ZH["styles"]["ink"], "Ink wash"),
    "papercut": (ZH["styles"]["papercut"], "Papercut"),
    "pixel": (ZH["styles"]["pixel"], "Pixel art"),
    "scifi": (ZH["styles"]["scifi"], "Sci-fi concept"),
    "abstract": (ZH["styles"]["abstract"], "Abstract composition"),
    "watercolor": (ZH["styles"]["watercolor"], "Watercolor"),
    "oil": (ZH["styles"]["oil"], "Impasto oil"),
    "cel": (ZH["styles"]["cel"], "Cel comic"),
    "minimal": (ZH["styles"]["minimal"], "Minimal flat"),
}


def _f(img):
    return img.astype(np.float64) / 255.0


def _u8(a):
    return np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _luma(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def _blur(rgb, radius):
    if radius <= 0:
        return rgb.copy()
    im = Image.fromarray(_u8(rgb))
    return _f(np.asarray(im.filter(ImageFilter.GaussianBlur(float(radius)))))


def _sobel(gray):
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:-1] = (gray[:, 2:] - gray[:, :-2]) * 0.5
    gy[1:-1, :] = (gray[2:, :] - gray[:-2, :]) * 0.5
    mag = np.hypot(gx, gy)
    q = float(np.quantile(mag, 0.98)) or 1.0
    return np.clip(mag / q, 0, 1)


def _band_colors(rgb, band, k):
    colors = []
    for i in range(k):
        sel = band == i
        if sel.any():
            c = rgb[sel].mean(axis=0)
        else:
            c = np.repeat(float(i + 0.5) / k, 3)
        colors.append(np.clip(c, 0, 1))
    return np.stack(colors)


def _quantize_colors(rgb, k=5, smooth=0):
    """Colour-aware quantization: same-lightness different hues stay separate,
    and rare accents are kept by MedianCut instead of global luminous binning."""
    img = Image.fromarray(_u8(rgb), "RGB")
    q = img.quantize(colors=int(k), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    labels = np.asarray(q, dtype=np.int32)
    if smooth and int(smooth) >= 3:
        mf = int(smooth) | 1
        labels = np.asarray(Image.fromarray(labels.astype(np.uint8)).filter(ImageFilter.MedianFilter(mf)), dtype=np.int32)
    ids = np.unique(labels)
    relabel = np.zeros_like(labels)
    colors = []
    for j, uid in enumerate(ids):
        m = labels == uid
        relabel[m] = j
        colors.append(rgb[m].mean(axis=0))
    return relabel, np.stack(colors)


def _shift(mask, dy, dx):
    """Shift a mask down/right with zero fill (no wrap)."""
    out = np.zeros_like(mask)
    h, w = mask.shape
    if abs(dy) >= h or abs(dx) >= w:
        return out
    ys = slice(max(dy, 0), h + min(dy, 0))
    xs = slice(max(dx, 0), w + min(dx, 0))
    yr = slice(max(-dy, 0), h + min(-dy, 0))
    xr = slice(max(-dx, 0), w + min(-dx, 0))
    out[ys, xs] = mask[yr, xr]
    return out


def style_woodcut(img, seed=0):
    """Limited spot-colour relief print with carved hatching and edge cuts."""
    rgb = _f(img)
    h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 2201)
    lum = _luma(rgb)
    qs = np.quantile(lum, [0.25, 0.5, 0.75])
    # a little irregularity in the carved contour
    grain = _blur(rng.normal(0.0, 0.06, (h, w)), max(1, min(h, w) / 220))
    band = np.digitize(np.clip(lum + grain * 0.03, 0, 1), qs)
    k = 4
    colors = _band_colors(rgb, band, k)
    # normalise luminance of the spot colours; keep their hues
    targets = np.array([0.14, 0.34, 0.58, 0.84])
    for i in range(k):
        cur = _luma(colors[i])
        colors[i] = np.clip(colors[i] * ((targets[i] + 0.08) / max(cur, 0.05)), 0, 1)
    ink = np.array([0.055, 0.065, 0.07])
    out = colors[band]

    yy, xx = np.mgrid[0:h, 0:w]
    period = max(5.0, float(min(h, w)) / 52.0)
    n1 = _blur(rng.normal(0, 0.5, (h, w)), 1.4)
    ang1 = (xx * 0.72 + yy) * (2 * np.pi / period) + n1 * 1.7
    ang2 = (xx * 0.72 - yy) * (2 * np.pi / (period * 1.38)) - n1 * 1.2
    hatch1 = np.sin(ang1) > 0.48
    hatch2 = np.sin(ang2) > 0.58
    lines = ((band == 0) & (hatch1 | hatch2)) | ((band == 1) & hatch1) | ((band == 2) & hatch1 & (np.sin(ang2) > 0.86))
    edge = _sobel(lum) > 0.23
    lines |= edge
    out[lines] = ink

    # rough paper grain, a little fibre-like low-frequency variation
    coarse = _blur(rng.normal(0.0, 0.035, (h, w)), max(1, min(h, w) / 70))
    out = np.clip(out + coarse[..., None] * 0.5 + rng.normal(0, 0.012, (h, w, 1)), 0, 1)
    return _u8(out)


def style_ink(img, seed=0):
    """Ink-wash: diffused tonal pools, soft inked edges, paper left white."""
    rgb = _f(img)
    h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 3301)
    lum = _luma(rgb)
    ink = 1.0 - lum
    r = max(2.0, min(h, w) / 85.0)
    wash = _blur(ink, r)
    wash = np.clip(wash * 0.92 + ink * 0.30, 0, 1)
    edge = _sobel(lum)
    edge = _blur(edge, 0.75)
    line = np.clip((edge - 0.10) * 1.8, 0, 1)
    amt = np.clip(wash * 1.12 + line * 0.58, 0, 1)
    # explicit reserved whites: bright areas become paper, not grey
    amt = amt * np.where(lum > 0.76, 0.16, 1.0)
    amt = _blur(amt, 0.8)
    paper = np.array([0.955, 0.935, 0.89])
    inkcol = np.array([0.105, 0.125, 0.14])
    out = paper[None, None, :] * (1 - amt[..., None]) + inkcol[None, None, :] * amt[..., None]
    fibre = _blur(rng.normal(0, 0.035, (h, w)), max(1, min(h, w) / 80))
    grain = rng.normal(0, 0.013, (h, w))
    out = np.clip(out + (fibre * 0.35 + grain) [..., None], 0, 1)
    return _u8(out)


def style_papercut(img, seed=0):
    """Flat overlapping cut-paper bands, each with its own cut shadow."""
    rgb = _f(img)
    h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 4401)
    lum = _luma(rgb)
    qs = np.quantile(lum, [0.25, 0.52, 0.78])
    band = np.digitize(np.clip(lum + _blur(rng.normal(0, 0.04, (h, w)), 2) * 0.035, 0, 1), qs)
    k = 4
    colors = _band_colors(rgb, band, k)
    # soften the bands into print-paper colours (slightly lighter / matte)
    colors = np.clip(colors * 0.82 + 0.16, 0, 1)
    paper = np.array([0.945, 0.91, 0.84])
    out = np.broadcast_to(paper, (h, w, 3)).copy()
    off = max(2, int(round(min(h, w) * 0.011)))
    # Lightest band is the paper/sky layer; only the three ink layers are cut.
    for i in range(0, 3):
        mask = band == i
        if not mask.any():
            continue
        sh = _shift(mask, off, off)
        out[sh & ~mask] = out[sh & ~mask] * 0.70
        # thin pale cut edge around each layer
        dil = mask.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            dil |= _shift(mask, dy, dx)
        edge = dil & ~mask
        out[edge] = np.clip(out[edge] * 0.45 + paper * 0.55, 0, 1)
        out[mask] = colors[i]
    coarse = _blur(rng.normal(0, 0.045, (h, w)), max(1, min(h, w) / 55))
    out = np.clip(out + (coarse + rng.normal(0, 0.012, (h, w))) [..., None], 0, 1)
    return _u8(out)


def style_pixel(img, seed=0):
    """Hard pixel grid with a small indexed palette and slight ordered dither."""
    h, w = img.shape[:2]
    block = max(1, int(round(max(h, w) / 150.0)))
    sw, sh = max(1, w // block), max(1, h // block)
    src = Image.fromarray(img).resize((sw, sh), Image.Resampling.BOX)
    rng = np.random.default_rng(seed + 5501)
    arr = _f(np.asarray(src))
    # Bayer-style 4x4 ordered threshold: add a tiny stable amount before quantize
    bayer = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float64)
    thr = np.tile(bayer, ((sh + 3) // 4, (sw + 3) // 4))[:sh, :sw] / 16.0 - 0.5
    arr = np.clip(arr + thr[..., None] * 0.035, 0, 1)
    q = Image.fromarray(_u8(arr)).quantize(colors=18, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    pix = q.convert("RGB").resize((w, h), Image.Resampling.NEAREST)
    return np.asarray(pix, dtype=np.uint8)


# ─── Round 4: six new general style algorithms ──────────────────────────────
# All are subject-independent; each changes geometry/edges/value/space, not just hue.

def _clamp01(a):
    return np.clip(a, 0.0, 1.0)


def _saturation(rgb, mult):
    lum = _luma(rgb)
    return _clamp01(lum[..., None] + (rgb - lum[..., None]) * mult)


def _screen(a, b):
    return 1.0 - (1.0 - _clamp01(a)) * (1.0 - _clamp01(b))


def _to_pil(rgb):
    return Image.fromarray(_u8(rgb))


def _from_pil(im):
    return _f(np.asarray(im.convert("RGB"), dtype=np.uint8))


def style_scifi(img, seed=0):
    """Concept-art lighting: cold banded surfaces, edge light and compact
    light-source bloom only when the bright region is actually a small,
    high-contrast accent. High-key / low-contrast images are protected."""
    rgb = _f(img); h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 6601)
    lum = _luma(rgb)
    xx, yy = np.meshgrid(np.arange(w), np.arange(h))
    # 1) hue-preserving cool grade. Only low-saturation regions move toward a
    # cold blueprint tone; saturated subjects (red/yellow/cyan accents) keep
    # their local hue instead of being replaced by a luminance ramp.
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    neutral = _clamp01(1.0 - sat / .34)
    cold = np.stack([lum * .72 + .025, lum * .91 + .035, lum * 1.02 + .045], axis=-1)
    out = rgb * (1.0 - .42 * neutral[..., None]) + cold * (.42 * neutral[..., None])
    out = _saturation(out, 1.06)
    # 2) edge light; only where the source actually has contrast
    edge = _sobel(lum)
    edge = _blur(edge, max(.6, min(h, w) / 620.0))
    glow = _blur(np.clip(edge - 0.06, 0, 1) ** .85, max(1.2, min(h, w) / 150.0))
    out = _screen(out, glow[..., None] * np.array([0.14, 0.78, 0.90])[None, None, :] * .30)
    warm = _clamp01((rgb[..., 0] - rgb[..., 2]) * 1.8) * _clamp01(lum * 1.2 + .1)
    warm = _blur(warm, max(1.2, min(h, w) / 180.0))
    out = _screen(out, warm[..., None] * np.array([1.0, .44, .10])[None, None, :] * .30)
    # 3) high-key / low-contrast protection and compact bright-source detection
    std = float(lum.std()); bright_frac = float((lum > .82).mean())
    low_contrast = std < .17
    # coarse connected component of bright area (cheap, no external libs)
    small = Image.fromarray((lum > .82).astype(np.uint8) * 255).resize((max(2, w // 8), max(2, h // 8)), Image.Resampling.BOX)
    bm = np.asarray(small) > 127
    seen = np.zeros(bm.shape, bool); comps = []
    for by in range(bm.shape[0]):
        for bx in range(bm.shape[1]):
            if not bm[by, bx] or seen[by, bx]: continue
            st = [(by, bx)]; seen[by, bx] = True; pts = []
            while st:
                cy, cx = st.pop(); pts.append((cy, cx))
                for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < bm.shape[0] and 0 <= nx < bm.shape[1] and bm[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True; st.append((ny, nx))
            comps.append(pts)
    comps.sort(key=len, reverse=True)
    largest = len(comps[0]) / bm.size if comps else 0.0
    compact_light = (not low_contrast) and bright_frac < .18 and largest < .15 and len(comps) > 0
    if compact_light:
        pts = np.array(comps[0], dtype=float)
        cy = float(pts[:, 0].mean()) * 8 / max(1, h); cx = float(pts[:, 1].mean()) * 8 / max(1, w)
        src = np.exp(-(((xx - cx * w) / (.16 * w)) ** 2 + ((yy - cy * h) / (.14 * h)) ** 2))
        out = _screen(out, src[..., None] * np.array([.75, .82, .88])[None, None, :] * .24)
    # a very light upper-right atmosphere only when not high-key
    if not low_contrast and bright_frac < .35:
        light = np.exp(-(((xx - .77 * w) / (.32 * w)) ** 2 + ((yy - .20 * h) / (.26 * h)) ** 2))
        out = _screen(out, light[..., None] * np.array([.35, .65, .75])[None, None, :] * .13)
    # stars only in genuinely dark images and never over a bright whole field
    if float(lum.mean()) < .30 and bright_frac < .18:
        dark = lum < .22
        for _ in range(max(4, (w * h) // 33000)):
            sx = int(rng.integers(0, w)); sy = int(rng.integers(0, h))
            if dark[sy, sx]: out[sy, sx] = np.clip(out[sy, sx] + np.array([.42, .70, .74]) * .55, 0, 1)
    noise = .0010 if low_contrast else .0025
    out = _clamp01(out + rng.normal(0, noise, (h, w, 1)))
    return _u8(out)


def style_abstract(img, seed=0):
    """Colour-field abstraction: flat planes follow source colour regions and
    contours (no forced rectangles). Same-lightness hues remain separate,
    curved silhouettes survive, and outlines are derived from the same regions."""
    rgb = _f(img); h, w = rgb.shape[:2]
    sm = np.asarray(Image.fromarray(_u8(rgb)).filter(ImageFilter.MedianFilter(5)), dtype=np.float64) / 255.0
    labels, colors = _quantize_colors(sm, 6, smooth=max(3, (int(round(min(h, w) / 110.0)) | 1)))
    colors = np.clip(_saturation(colors[:, None, :], 1.25)[:, 0, :] * 1.04 + .01, 0, 1)
    out = colors[labels]
    bound = np.zeros((h, w), dtype=bool)
    bound[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    bound[1:, :] |= labels[1:, :] != labels[:-1, :]
    # keep the source's curve geometry: boundary follows colour-region contours
    out[bound] = np.clip(out[bound] * .62, 0, 1)
    return _u8(out)

def _bilinear(arr, xs, ys):
    h, w = arr.shape[:2]
    xs = np.clip(xs, 0, w - 1.001); ys = np.clip(ys, 0, h - 1.001)
    x0 = np.floor(xs).astype(int); y0 = np.floor(ys).astype(int)
    fx = (xs - x0)[..., None]; fy = (ys - y0)[..., None]
    a = arr[y0, x0]; b = arr[y0, np.minimum(x0 + 1, w - 1)]
    c = arr[np.minimum(y0 + 1, h - 1), x0]; d = arr[np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)]
    return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy


def style_watercolor(img, seed=0):
    """Wet washes that retain source pigment: soft edge drift, paper show-through
    limited by local saturation, darker wet rims and gentle granulation."""
    rgb = _f(img); h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 6801)
    xx, yy = np.meshgrid(np.arange(w), np.arange(h))
    paper = np.array([.974, .958, .925])
    r = max(1.2, min(h, w) / 230.0)
    soft = _blur(rgb, r)
    nlow = _blur(rng.normal(0, 1, (h, w)), max(2.0, min(h, w) / 36.0))
    xs = xx + nlow * (min(h, w) * .017)
    ys = yy + _blur(rng.normal(0, 1, (h, w)), max(2.0, min(h, w) / 32.0)) * (min(h, w) * .013)
    wash = _bilinear(soft, xs, ys)
    lumw = _luma(wash)
    sat = wash.max(axis=2) - wash.min(axis=2)
    accent = _clamp01((sat - .12) / .35)
    # lights lift to paper, but saturated accents keep at most a small lift
    lift = _clamp01(1.0 - lumw * .92)
    paper_amt = _clamp01(.08 + .30 * lift) * (1.0 - .72 * accent)
    out = paper[None, None, :] * paper_amt[..., None] + wash * (1.0 - paper_amt[..., None])
    out = _saturation(out, 1.16)
    rim = _sobel(lumw)
    rim = _blur(rim, max(.8, min(h, w) / 350.0))
    out *= (1 - .20 * _clamp01(rim * 1.6))[..., None]
    gran = _blur(rng.normal(0, 1, (h, w)), .75)
    out *= (1 + (gran * .018)[..., None] * (.4 + lift[..., None]))
    bloom = _blur(rng.normal(0, 1, (h, w)), max(5.0, min(h, w) / 14.0))
    boom = _clamp01(bloom - .34) * .16
    out = _clamp01(out * (1 - boom[..., None]) + paper[None, None, :] * boom[..., None])
    fibre = _blur(rng.normal(0, 1, (h, w)), 1.3)
    out = _clamp01(out + fibre[..., None] * .009)
    return _u8(out)

def _flow_line_mean(arr, theta, offsets, step):
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    acc = np.zeros_like(arr); n = 0
    for off in offsets:
        xs = xx + np.cos(theta) * (off * step)
        ys = yy + np.sin(theta) * (off * step)
        acc += _bilinear(arr, xs, ys); n += 1
    return acc / max(1, n)


def style_oil(img, seed=0):
    """Impasto oil: source-following directional strokes, thick relief and
    saturated colour. Brush direction comes from the image's structure tensor."""
    rgb = _f(img); h, w = rgb.shape[:2]
    rng = np.random.default_rng(seed + 6901)
    _, xx = np.mgrid[0:h, 0:w]
    yy, _ = np.mgrid[0:h, 0:w]
    lum = _luma(rgb)
    out = _saturation(rgb, 1.24)
    # source-driven stroke orientation from a smoothed structure tensor
    sm = _blur(lum, max(1.8, min(h, w) / 95.0))
    gy = np.zeros_like(sm); gx = np.zeros_like(sm)
    gx[:, 1:-1] = (sm[:, 2:] - sm[:, :-2]) * .5
    gy[1:-1, :] = (sm[2:, :] - sm[:-2, :]) * .5
    rg = max(2.0, min(h, w) / 45.0)
    sxx = _blur(gx * gx, rg); syy = _blur(gy * gy, rg); sxy = _blur(gx * gy, rg)
    theta = .5 * np.arctan2(2 * sxy, sxx - syy) + math.pi / 2
    # anisotropic paint pull along the tangent (round-trip along local flow)
    step = max(1.0, min(h, w) / 210.0)
    pull = _flow_line_mean(out, theta, (-3, -2, -1, 0, 1, 2, 3), step)
    out = out * .30 + pull * .70
    # bristle ridges: direction rotates with the source, phase is a smooth
    # source field rather than a screen-wide diagonal stripe.
    n0 = rng.normal(0, 1, (h, w))
    # flow-smoothed noise becomes irregular brush filaments that follow the
    # same source-driven field (no periodic diagonal screen texture).
    flow = _flow_line_mean(n0[..., None], theta, (-6, -4, -2, 0, 2, 4, 6), step * 1.25)[..., 0]
    flow = _flow_line_mean(flow[..., None], theta, (-2, -1, 0, 1, 2), step * .6)[..., 0]
    lo, hi = np.quantile(flow, [.04, .96])
    bristle = np.clip((flow - lo) / max(1e-6, hi - lo), 0, 1)
    detail = _blur(_sobel(lum), max(2.0, min(h, w) / 80.0))
    detail = _clamp01(detail / max(1e-5, float(np.quantile(detail, .90))))
    # flat background stays quiet; only source-detailed areas receive bristles
    bristle = .5 + (bristle - .5) * (.12 + .88 * detail)
    out = out * (.93 + .10 * bristle[..., None])
    out = _clamp01(out + (bristle[..., None] - .5) * .05 * detail[..., None])
    # relief: height combines source value, structure and bristle ridges;
    # light direction is from upper-left (consistent, not per-pixel random)
    hgt = _blur(lum, 2.2) * .35 + bristle * .42 + _blur(rng.normal(0, 1, (h, w)), 1.1) * .25
    hy, hx = np.gradient(hgt)
    shade = np.clip(1 + (hx * (-.72) + hy * (-.78)) * 1.35, .68, 1.35)
    shade = 1 + (shade - 1) * (.18 + .82 * detail)
    out = _clamp01(out * shade[..., None])
    # sparse palette-knife marks, oriented by the local structure field and
    # coloured from the pixels they cross (no fixed diagonal screen pattern)
    pimg = Image.fromarray(_u8(out)).convert("RGBA")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    for k in range(max(5, (w * h) // 15000)):
        bx = int(rng.integers(0, w)); by = int(rng.integers(0, h))
        ang = float(theta[by, bx]) + float(rng.normal(0, .12))
        ln = float(rng.uniform(.014, .042) * max(h, w))
        ex = bx + math.cos(ang) * ln; ey = by + math.sin(ang) * ln
        c = out[by, bx]
        c = np.clip(c * rng.uniform(.85, 1.14) + .025, 0, 1)
        d.line([(bx, by), (ex, ey)], fill=(int(c[0]*255), int(c[1]*255), int(c[2]*255), 115), width=max(2, int(min(h, w) / 160)))
    out = _clamp01(_from_pil(Image.alpha_composite(pimg, layer).convert("RGB")))
    weave = (np.sin(xx * (2 * math.pi / 3.8)) * np.sin(np.mgrid[0:h, 0:w][0] * (2 * math.pi / 4.2))) * .015
    out = _clamp01(out + weave[..., None] + rng.normal(0, .007, (h, w, 1)))
    return _u8(out)


def style_cel(img, seed=0):
    """Cel/anime: flat colour steps from source colour clusters (not luminance
    only), clean value/hue boundaries and a restrained contour."""
    rgb = _f(img); h, w = rgb.shape[:2]
    sm = np.asarray(Image.fromarray(_u8(rgb)).filter(ImageFilter.MedianFilter(5)), dtype=np.float64) / 255.0
    labels, colors = _quantize_colors(sm, 6, smooth=max(3, (int(round(min(h, w) / 120.0)) | 1)))
    colors = np.clip(_saturation(colors[:, None, :], 1.22)[:, 0, :] * 1.03 + .01, 0, 1)
    out = colors[labels]
    bound = np.zeros((h, w), dtype=bool)
    bound[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    bound[1:, :] |= labels[1:, :] != labels[:-1, :]
    thick = bound.copy()
    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
        thick |= _shift(bound, dy, dx)
    out[thick] = np.array([.045, .050, .065])
    # keep a small specular cue, but never derive shape from a global value bar
    lum = _luma(sm)
    hi = lum > np.quantile(lum, .997)
    out[hi] = np.clip(out[hi] * .55 + np.array([1, .98, .90]) * .45, 0, 1)
    return _u8(out)


def style_minimal(img, seed=0):
    """Minimal flat poster from a small colour palette; neutral planes are
    paper-lifted, while saturated hue accents remain visible as accents."""
    rgb = _f(img); h, w = rgb.shape[:2]
    labels, colors = _quantize_colors(rgb, 6, smooth=max(3, (int(round(min(h, w) / 100.0)) | 1)))
    paper = np.array([.972, .955, .918])
    out_colors = colors.copy()
    sat = colors.max(axis=1) - colors.min(axis=1)
    for i, c in enumerate(colors):
        if sat[i] < .14:
            out_colors[i] = np.clip(c * .78 + paper * .22, 0, 1)
        else:
            out_colors[i] = np.clip(_saturation(c[None, None, :], 1.18)[0, 0] * .94 + .02, 0, 1)
    out = out_colors[labels]
    out = _blur(out, max(.22, min(h, w) / 1800.0))
    return _u8(out)

def apply_style(image, style="none", seed=0, version="1.1"):
    """Apply a subject-independent style to a uint8 RGB image.

    GVL 1.0 keeps the previous style code (for exact re-render of old works);
    new 1.1 plans use the content-preserving colour-aware implementations.
    """
    if style in (None, "", "none"):
        return image
    if str(version).startswith("1.0"):
        return _styles_v1.apply_style(image, style, seed)
    if style == "woodcut":
        return style_woodcut(image, seed)
    if style == "ink":
        return style_ink(image, seed)
    if style == "papercut":
        return style_papercut(image, seed)
    if style == "pixel":
        return style_pixel(image, seed)
    if style == "scifi":
        return style_scifi(image, seed)
    if style == "abstract":
        return style_abstract(image, seed)
    if style == "watercolor":
        return style_watercolor(image, seed)
    if style == "oil":
        return style_oil(image, seed)
    if style == "cel":
        return style_cel(image, seed)
    if style == "minimal":
        return style_minimal(image, seed)
    raise ValueError(f"unknown style: {style!r}")
