"""Parametric Chinese ink landscape (shanshui) generator.

This is a real scene generator, not a grayscale or recolour filter: it builds
paper, layered blue-grey ridges, rock texture, mist, cliffs, pines, water and
small scale marks from normalized coordinates and a seed. It is intentionally
independent of the generic GVL planner for short landscape prompts.

Public entry: render_landscape(spec) -> uint8 HxWx3.
"""
from __future__ import annotations

from .lexicon import ZH

import math
import re
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .noise import fbm, ridged_fbm, value_noise

PAPER_DAY = np.array([0.965, 0.952, 0.926])   # warm clean white
PAPER_NIGHT = np.array([0.10, 0.135, 0.175])
INK = np.array([0.13, 0.17, 0.17])
MID_INK = np.array([0.27, 0.35, 0.37])
FAR_INK = np.array([0.48, 0.57, 0.59])


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a + 1e-12), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _blur(a, radius):
    if radius <= 0.3:
        return a
    im = Image.fromarray(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8), "L")
    return np.asarray(im.filter(ImageFilter.GaussianBlur(float(radius))), dtype=np.float64) / 255.0


def _mix(img, rgb, alpha):
    a = np.clip(alpha, 0, 1)[..., None]
    return img * (1 - a) + rgb[None, None, :] * a


def parse_prompt(prompt, style="ink"):
    p = str(prompt or "")
    has = lambda *ws: any(w in p for w in ws)
    def neg(*ws):
        # A negation can precede a classifier and noun.
        pat = ZH["landscape"]["exclude"] + '|'.join(ws) + r')'
        return bool(re.search(pat, p))
    words = ZH["landscape"]
    snow = has(*words["snow"]) and not neg(*words["snow"])
    lake = has(*words["lake"]) and not neg(*words["lake_nouns"])
    rain = has(words["rain"]) and not neg(words["rain"])
    mist = has(*words["mist"]) and not neg(*words["mist_nouns"])
    night = has(*words["night"]) and not neg(*words["night_nouns"])
    tree = not (has(*words["exclude_trees"]) or neg(*words["tree_nouns"]))
    boat = not (has(*words["exclude_boats"]) or neg(*words["boat_nouns"]))
    sun = has(*words["sun"]) and not night and not neg(*words["sun_nouns"])
    return {
        "snow": snow, "lake": lake, "rain": rain, "mist": mist, "night": night,
        "tree": tree, "boat": boat, "sun": sun,
        "tree_explicit": tree and has(*words["tree_explicit"]) and not neg(*words["tree_nouns"][:2]),
        "bird": not neg(*words["bird"]),
        "bird_explicit": has(*words["bird"]) and not neg(*words["bird"]),
        "boat_explicit": boat and has(*words["boat_nouns"]),
        "autumn": has(*words["autumn"]), "spring": has(*words["spring"]),
        "style": style,
    }


# Three genuinely different compositions, selected only by the integer seed.
LAYOUT_NAMES = ("spire", "gorge", "plain")
GORGE_VH = .55


def layout_for_seed(seed):
    h = (int(seed) * 2654435761 + 0x9e3779b9) & 0xffffffff
    h ^= h >> 13
    return h % 3


def _peaks_ridge(u, seed, width, height, far=False):
    """Seed-dependent silhouette: varying peak count/positions and steep edges."""
    rng = np.random.default_rng((int(seed) * 2654435761 + (71 if far else 137)) & 0xffffffff)
    asp = width / max(height, 1.0)
    narrow = 1.0 if asp >= 1 else min(1.30, 1.0 + (1.0 - asp) * 0.45)
    terms = []
    if far:
        base = 0.565
        n = int(rng.integers(2, 4))  # 2-3 low, uneven ranges
        for i in range(n):
            c = float(rng.uniform(.05, .95))
            h = float(rng.uniform(.055, .14))
            w = float(rng.uniform(.11, .25))
            terms.append((c, h, w, float(rng.uniform(.75, 1.45))))
        sharp = 1.65
    else:
        base = 0.640
        # main peak definitely off-centre; seed chooses which side and where
        side = int(rng.integers(0, 2))
        if side == 0:
            c_main = float(rng.uniform(.215, .40))
        else:
            c_main = float(rng.uniform(.60, .785))
        terms.append((c_main, float(rng.uniform(.285, .36)), float(rng.uniform(.085, .135)) * narrow, float(rng.uniform(.62, 1.25))))
        # 1-3 different secondary peaks: number, placement and height change with seed
        for j in range(int(rng.integers(1, 4))):
            for attempt in range(20):
                c = float(rng.uniform(.08, .92))
                if all(abs(c - t[0]) > .095 for t in terms):
                    break
            terms.append((c, float(rng.uniform(.09, .235)), float(rng.uniform(.058, .115)) * narrow, float(rng.uniform(.65, 1.35))))
        # one close shoulder, always on the far side of the main peak
        c_sh = c_main + (1 if c_main < .5 else -1) * float(rng.uniform(.065, .125))
        terms.append((c_sh, float(rng.uniform(.14, .215)), float(rng.uniform(.045, .085)) * narrow, float(rng.uniform(.7, 1.3))))
        sharp = 1.38
    ridge = np.full_like(u, base)
    for c, h, w, skew in terms:
        dx = u - c
        ww = np.where(dx < 0, w, w * skew)
        ridge -= h * np.exp(-np.abs(dx / ww) ** sharp)
    # broad broken ridgeline, then finer chips; non-periodic and seed-driven
    jag = fbm(u * 6.5 + 2.1, u * 1.7 + 33.0, 4, 2.0, 0.5, int(seed) + 7) - 0.5
    fine = ridged_fbm(u * 16.0 + 1.3, 17.0, 4, 2.0, 0.55, int(seed) + 19) - 0.45
    envelope = np.clip((base - ridge) / 0.24, 0, 1)
    ridge += (0.060 * jag + 0.034 * fine) * envelope
    ridge += 0.018 * (u - 0.5) * (0.4 + abs(jag))
    return np.clip(ridge, 0.06, 0.93)


def _texture(u, v, seed, kind="rock"):
    rngseed = int(seed) + (11 if kind == "rock" else 29)
    n1 = fbm(u * 8.0 + 4.0, v * 12.0 + 1.0, 4, 2.05, 0.55, rngseed)
    n2 = fbm(u * 25.0 + 2.0, v * 39.0 + 7.0, 3, 2.0, 0.58, rngseed + 3)
    ridge = ridged_fbm(u * 26.0 + 1.0, v * 34.0, 4, 2.0, 0.55, rngseed + 8)
    return n1, n2, ridge


def _brush_strokes(mask, seed, count, length, width=(1.0, 2.4), spread=0.65, fill=(95, 220)):
    """Irregular dry-brush dashes inside `mask` (no periodic sine texture)."""
    H, W = mask.shape
    rng = np.random.default_rng(int(seed) & 0x7fffffff)
    ys, xs = np.nonzero(mask > 0.24)
    out = np.zeros((H, W), dtype=np.float64)
    if len(xs) < 8 or count <= 0:
        return out
    im = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(im)
    for _ in range(int(count)):
        i = int(rng.integers(0, len(xs)))
        x = float(xs[i]); y = float(ys[i])
        ln = float(rng.uniform(length[0], length[1]) * np.exp(rng.normal(0, .30)))
        ln = min(ln, length[1] * 2.2)
        ang = float(np.pi / 2 + rng.normal(0, spread))
        pts = [(x, y)]
        for step in range(4):
            ang += float(rng.normal(0, .16))
            x += math.cos(ang) * ln / 4.0
            y += math.sin(ang) * ln / 4.0
            pts.append((x, y))
        draw.line(pts, fill=int(rng.uniform(fill[0], fill[1])), width=max(1, int(round(rng.uniform(width[0], width[1])))), joint="curve")
    out = np.asarray(im, dtype=np.float64) / 255.0
    return out * mask


def _slope_brush(mask, ridge, u, v, seed, clusters, length, spread=.16, fill=(55, 135), blur=.75):
    """Bundled dry-brush strokes aligned down the local ridge fall-line.

    Unlike the old free short dashes, each bundle shares a slope direction and
    is then softened/blended with a noise breakup so it reads as dry-brush texture, not hair.
    """
    H, W = mask.shape
    rng = np.random.default_rng(int(seed) & 0x7fffffff)
    slope = np.gradient(ridge)
    eligible = mask > .24
    sloped = eligible & (np.abs(slope)[None, :] > .16)
    if np.count_nonzero(sloped) >= 24:
        eligible = sloped
    ys, xs = np.nonzero(eligible)
    if len(xs) < 10 or clusters <= 0:
        return np.zeros((H, W))
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im)
    sc = max(1.0, W / 640.0)
    for _ in range(int(clusters)):
        i = int(rng.integers(0, len(xs)))
        cx, cy = float(xs[i]), float(ys[i])
        sl = float(slope[int(np.clip(round(cx), 0, W - 1))])
        # tangent (1, slope) -> steepest descent is (-slope, 1); in image y is down
        ang = math.atan2(1.0, -sl) + float(rng.normal(0, .10))
        n = int(rng.integers(2, 5))
        for j in range(n):
            ln = float(rng.uniform(length[0], length[1]) * sc * np.exp(rng.normal(0, .28)))
            ox = cx + rng.normal(0, 4.5 * sc); oy = cy + rng.normal(0, 4.5 * sc)
            a = ang + rng.normal(0, spread)
            pts = [(ox, oy)]
            for k in range(3):
                a += rng.normal(0, .07)
                ox += math.cos(a) * ln / 3.0; oy += math.sin(a) * ln / 3.0
                pts.append((ox, oy))
            d.line(pts, fill=int(rng.uniform(fill[0], fill[1])), width=max(1, int(round(rng.uniform(3.0, 7.0)))), joint="curve")
    a = np.asarray(im, dtype=np.float64) / 255.0
    a = _blur(a, max(1.0, blur * sc * 1.35))
    return a * mask


def _draw_ridge(img, ridge, u, v, seed, strength=1.0, far=False, snow=False, night=False):
    H, W = img.shape[:2]
    ur = u[0]
    rough = ridge + 0.004 * (fbm(ur * 28.0, 4.2, 3, 2.0, 0.5, int(seed) + 31) - 0.5)
    d = v - rough[None, :]
    mask = _smooth(-0.002, 0.004, d)
    if not np.any(mask > 0.01):
        return img
    denom = np.maximum(0.28, 1.0 - ridge)
    depth = np.clip(d / denom[None, :], 0, 1)
    n1, n2, ridges = _texture(u, v, seed, "rock")
    # ink value: dark at crest/slope, luminous at the misty foot
    if far:
        lo, hi = np.array([0.61, 0.69, 0.70]), np.array([0.78, 0.83, 0.82])
        if night:
            lo, hi = np.array([0.13, 0.19, 0.23]), np.array([0.29, 0.38, 0.43])
        tone = lo[None, None, :] * (1 - depth[..., None]) + hi[None, None, :] * depth[..., None]
        alpha = mask * (0.33 + 0.26 * (1 - depth)) * strength
        alpha *= (0.80 + 0.35 * n1)
    else:
        main_ink = np.array([0.22, 0.29, 0.30]) if night else np.array([0.23, 0.30, 0.30])
        light = np.array([0.64, 0.71, 0.70]) if not night else np.array([0.27, 0.36, 0.39])
        # darker crest & upper slope, lighter down in the mist
        tone = main_ink[None, None, :] * (0.82 + 0.30 * (1 - depth[..., None])) + light[None, None, :] * (0.18 + 0.5 * depth[..., None])
        # dry-brush variation from noise, plus irregular stroke clusters
        dry = _smooth(0.56, 0.72, ridges * 0.6 + n2 * 0.6) * 0.42
        shade = 0.74 + 0.32 * n1 - 0.28 * dry
        # broken dark cliff faces on the left-facing flanks (non-periodic)
        slope = np.gradient(ridge)
        face = _smooth(0.12, 0.45, (-slope)[None, :] * 5.0 + n1 * 0.45)
        tone = tone * np.clip(shade - 0.18 * face, 0.30, 1.25)[..., None]
        alpha = mask * (0.70 + 0.22 * (1 - depth)) * strength
        alpha *= (0.88 + 0.15 * n2)
    img = img * (1 - alpha[..., None]) + tone * alpha[..., None]
    if not far:
        sc = max(1.0, W / 640.0)
        face_mask = mask * (1 - _smooth(.45, .78, depth))
        strokes = _slope_brush(face_mask, ridge, u, v, int(seed) + 880, int(17 * sc), (5.0, 22.0), spread=.22, fill=(95, 205), blur=.9)
        dry = _smooth(.30, .66, fbm(u * 9.0, v * 12.0, 3, 2.0, .5, int(seed) + 889))
        img = _mix(img, np.array([0.11, 0.16, 0.16]), strokes * (.045 + .075 * dry))
    if snow:
        top = np.clip((0.30 - (v - rough[None, :])) / 0.30, 0, 1)
        snownoise = fbm(u * 27.0 + 1.0, v * 31.0, 4, 2, .55, int(seed) + 47)
        sm = mask * _smooth(0.47, 0.67, top + 0.28 * (snownoise - .5)) * 0.88
        sm *= _smooth(0.22, 0.48, fbm(u * 10.0, v * 12.0, 3, 2, .5, int(seed) + 51))
        snowcol = np.array([0.945, 0.955, 0.945]) if not night else np.array([0.66, 0.74, 0.78])
        img = _mix(img, snowcol, sm * 0.90)
    return img


def _draw_near_cliff(img, u, v, seed, x0=0.0, x1=0.42, water=False):
    H, W = img.shape[:2]
    ur = u[0]
    j1 = fbm(ur * 13.0, 0.3, 3, 2.0, 0.5, int(seed) + 201)
    j2 = fbm(ur * 34.0, 0.8, 3, 2.0, 0.5, int(seed) + 202)
    # irregular crag mass, steep towards the lower left edge
    crag = 0.735 - 0.205 * np.exp(-((ur - 0.17) / 0.10) ** 2) - 0.075 * np.exp(-((ur - 0.035) / 0.055) ** 2)
    crag -= 0.08 * np.exp(-((ur - 0.295) / 0.045) ** 2)
    crag += 0.07 * j1 + 0.035 * (j2 - 0.5)
    crag = np.clip(crag, 0.48, 0.93)
    rough = crag + 0.011 * (fbm(ur * 33.0, 5.2, 3, 2.0, .5, int(seed) + 203) - 0.5)
    d = v - rough[None, :]
    mask = _smooth(-0.002, 0.004, d)
    # only the left portion; fade to the right with a jagged edge
    side = _smooth(0.45, 0.22, u + 0.04 * (j2[None, :] - .5))
    mask *= side
    depth = np.clip(d / 0.32, 0, 1)
    n1, n2, ridges = _texture(u, v, int(seed) + 54, "rock")
    dark = np.array([0.085, 0.115, 0.12])[None, None, :]
    soft = np.array([0.34, 0.41, 0.40])[None, None, :]
    tone = dark * (0.88 + 0.22 * (1 - depth[..., None])) + soft * (0.10 + 0.42 * depth[..., None])
    tone *= (0.74 + 0.36 * n2 - 0.12 * n1)[..., None]
    alpha = mask * (0.79 + 0.17 * (1 - depth)) * (0.87 + 0.15 * n2)
    img = img * (1 - alpha[..., None]) + tone * alpha[..., None]
    sc = max(1.0, W / 640.0)
    face_mask = mask * (1 - _smooth(.72, .96, depth))
    strokes = _slope_brush(face_mask, crag, u, v, int(seed) + 333, int(12 * sc), (10.0, 36.0), spread=.19, fill=(80, 175), blur=1.0)
    dry = _smooth(.32, .68, fbm(u * 8.0, v * 11.0, 3, 2.0, .5, int(seed) + 339))
    img = _mix(img, np.array([0.045, 0.065, 0.07]), strokes * (.30 + .26 * dry))
    return img, crag


def _pine_mask(W, H, seed, crag=None, water=False, anchor=None, tree_height=None, size_scale=1.0):
    """Ink pine: curved tapering trunk rooted in rock, forked boughs, ink-dot foliage."""
    seed = int(seed)
    rng = np.random.default_rng(seed + 8101)
    ss = 2
    im = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    s = min(W, H) * size_scale
    # base sits just inside the rock crest (root flared over the cliff edge)
    if anchor is not None:
        base_x = float(anchor[0]) * W
        base_y = float(anchor[1]) * H
    else:
        base_x = W * float(rng.uniform(.15, .25))
        if crag is not None:
            ix = int(np.clip(round(base_x / max(W - 1, 1) * (len(crag) - 1)), 0, len(crag) - 1))
            base_y = float(crag[ix]) * H + .012 * H
        else:
            base_y = H * .70
    tree_h = float(tree_height) if tree_height is not None else s * float(rng.uniform(.40, .49))
    lean_x = (rng.random() * 2 - 1) * .080 * W
    phase = rng.uniform(-1.0, 1.0)
    amp = W * rng.uniform(.030, .062)
    amp2 = W * rng.uniform(.008, .024)
    # twisted trunk centreline (two harmonics, not a straight mast)
    pts = []
    N = 26
    for i in range(N + 1):
        t = i / N
        x = base_x + lean_x * t + amp * np.sin(t * 3.0 + phase) * t + amp2 * np.sin(t * 7.2 + 1.7 * phase) * t
        y = base_y - tree_h * t - H * .012 * np.sin(t * 4.6 + phase) * t
        pts.append((x * ss, y * ss))
    # tapered trunk, thick at root, slender at crown
    for i in range(N):
        t = i / N
        wd = max(1, int(round((s * .036 * (1 - t) ** 1.25 + s * .0035) * ss)))
        d.line([pts[i], pts[i + 1]], fill=215, width=wd)

    def curve(a, b, bend, fill, w0, w1, steps=11):
        ax, ay = a; bx, by = b
        mx = (ax + bx) / 2 + bend[0]; my = (ay + by) / 2 + bend[1]
        last = (ax * ss, ay * ss)
        for j in range(1, steps + 1):
            t = j / steps
            x = (1 - t) ** 2 * ax + 2 * (1 - t) * t * mx + t * t * bx
            y = (1 - t) ** 2 * ay + 2 * (1 - t) * t * my + t * t * by
            wd = max(1, int(round((w0 * (1 - t) + w1 * t) * ss)))
            d.line([last, (x * ss, y * ss)], fill=fill, width=wd)
            last = (x * ss, y * ss)
        return (last[0] / ss, last[1] / ss)

    def fan(cx, cy, rad, darkness):
        # Dotted trees: many small irregular dots, no overlapping circular wash plates
        n = int(rng.integers(64, 114))
        for j in range(n):
            ang = rng.uniform(0, 2 * math.pi)
            rr = rad * math.sqrt(rng.random())
            ox = cx + math.cos(ang) * rr
            oy = cy + math.sin(ang) * rr * .62 - rad * .10
            r = rad * rng.uniform(.055, .18)
            ex = r * rng.uniform(.8, 1.55); ey = r * rng.uniform(.55, 1.05)
            d.ellipse([(ox - ex) * ss, (oy - ey) * ss, (ox + ex) * ss, (oy + ey) * ss],
                      fill=min(248, int(darkness * rng.uniform(.34, 1.02))))
        # sparse short needles only at the top edge, never a bristle fan
        for j in range(int(rng.integers(4, 9))):
            ang = -math.pi * rng.uniform(.10, .90)
            ox = cx + math.cos(ang) * rad * .65; oy = cy + math.sin(ang) * rad * .46 - rad * .08
            ln = rad * rng.uniform(.17, .38)
            d.line([(ox * ss, oy * ss), ((ox + math.cos(ang) * ln) * ss, (oy + math.sin(ang) * ln) * ss)],
                   fill=min(232, int(darkness * .72)), width=1)

    # branch levels chosen irregularly; count and side order change with seed
    n_branch = int(rng.integers(5, 8))
    ts = np.sort(np.clip(np.linspace(.30, .88, n_branch) + rng.normal(0, .025, n_branch), .24, .93))
    side0 = -1 if rng.random() < .5 else 1
    for bi, t in enumerate(ts):
        i = min(N - 1, max(1, int(t * N)))
        bx, by = pts[i][0] / ss, pts[i][1] / ss
        side = side0 if bi % 2 == 0 else -side0
        a = math.pi if side < 0 else 0.0
        a += side * rng.uniform(-.06, .24)  # mostly up-outward
        ln = s * float(rng.uniform(.14, .25)) * (1.0 - .30 * (t - .3))
        ex = bx + math.cos(a) * ln; ey = by + math.sin(a) * ln * .65 - ln * rng.uniform(.18, .36)
        wb = max(1, int(round(s * .0125 * (1 - t * .5))))
        bend = (-side * ln * .10, -ln * .22)
        tip = curve((bx, by), (ex, ey), bend, 205, wb * ss / ss, max(1, wb * .28), 9)
        # secondary forks: each bough splits into 2-3 twigs
        for k in range(int(rng.integers(1, 3))):
            f = float(rng.uniform(.52, .94))
            qx = bx + (ex - bx) * f + bend[0] * .4
            qy = by + (ey - by) * f + bend[1] * .5
            aa = a + side * rng.uniform(-.35, .82) + (rng.random() - .5) * .60
            l2 = ln * rng.uniform(.27, .46)
            ex2 = qx + math.cos(aa) * l2; ey2 = qy + math.sin(aa) * l2 - l2 * rng.uniform(.10, .30)
            w2 = max(1, int(round(wb * .46)))
            curve((qx, qy), (ex2, ey2), ((ex2 - qx) * .12, -l2 * .16), 195, w2, 1, 6)
            fan(ex2, ey2, s * rng.uniform(.036, .060), rng.uniform(160, 238))
            # a third level twig from some secondary boughs (readable fork)
            if rng.random() < .42:
                q2x = (qx + ex2) / 2; q2y = (qy + ey2) / 2
                a3 = aa + (rng.random() - .5) * 1.0
                l3 = l2 * rng.uniform(.35, .55)
                ex3 = q2x + math.cos(a3) * l3; ey3 = q2y + math.sin(a3) * l3 - l3 * .2
                curve((q2x, q2y), (ex3, ey3), (0, -l3 * .12), 185, 1, 1, 5)
                fan(ex3, ey3, s * rng.uniform(.026, .048), rng.uniform(150, 225))
        fan(tip[0], tip[1], s * rng.uniform(.046, .076), rng.uniform(180, 245))
        # foliage along the bough (breaks up isolated pom-poms)
        for frac in (.42, .68):
            if rng.random() < .75:
                fx = (bx + ex) / 2 + bend[0] * (1 - abs(frac - .5) * 2)
                fy = (by + ey) / 2 + bend[1] * (1 - abs(frac - .5) * 2)
                fan(fx, fy, s * rng.uniform(.028, .047), rng.uniform(135, 215))
    # a terminal crown tuft
    fan(pts[-1][0] / ss, pts[-1][1] / ss, s * rng.uniform(.053, .077), rng.uniform(170, 235))
    # flared roots: draw after trunk so they sit visibly over the rock surface
    for k in range(int(rng.integers(4, 8))):
        sgn = -1 if rng.random() < .5 else 1
        rx = base_x + sgn * rng.uniform(.020, .060) * W
        ry = base_y + rng.uniform(.008, .040) * H
        d.line([(base_x * ss, (base_y + .010 * H) * ss), (rx * ss, ry * ss)], fill=195, width=max(1, int(ss * rng.uniform(1.6, 4.2))))
    # a few grass blades by the root
    for k in range(9):
        gx = base_x + rng.uniform(-.05, .05) * W
        gy = base_y + rng.uniform(0, .04) * H
        d.line([(gx * ss, gy * ss), ((gx + rng.uniform(-.015, .015) * W) * ss, (gy - rng.uniform(.016, .050) * H) * ss)], fill=175, width=1)
    im = im.filter(ImageFilter.GaussianBlur(.55 * ss)).resize((W, H), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def _bird_mask(W, H, seed, count=4):
    """Curved gull silhouettes (two humped wings + small body), not bare V strokes."""
    rng = np.random.default_rng(int(seed) + 9103)
    ss = 2
    im = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    s = min(W, H)
    for k in range(count):
        cx = W * rng.uniform(.44, .84)
        cy = H * rng.uniform(.15, .37)
        w = s * rng.uniform(.020, .050)
        hgt = w * rng.uniform(.42, .70)
        bank = rng.uniform(-.22, .22)
        # two up-humped wing arcs joined at the body
        for sgn in (-1, 1):
            p0 = (cx, cy + bank * sgn * w * .25)
            p1 = (cx + sgn * w, cy + sgn * bank * w + hgt * .36)
            p2 = (cx + sgn * w * .48, cy - hgt)
            pts = []
            for j in range(11):
                t = j / 10
                x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p2[0] + t * t * p1[0]
                y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p2[1] + t * t * p1[1]
                pts.append((x * ss, y * ss))
            d.line(pts, fill=int(rng.uniform(140, 205)), width=max(1, int(ss * rng.uniform(1.0, 1.6))), joint="curve")
        # tiny dark body / tail so it reads as a bird rather than one broken line
        d.line([((cx - w * .10) * ss, (cy + .01 * hgt) * ss), ((cx + w * .14) * ss, (cy - .015 * hgt) * ss)], fill=160, width=max(1, int(ss * 1.2)))
    im = im.filter(ImageFilter.GaussianBlur(.45 * ss)).resize((W, H), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def _boat_mask(W, H, seed, cx_frac=0.63, cy_frac=0.82):
    """A tiny ink-filled pointed boat (no mast/cross line)."""
    ss = 2
    im = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    s = min(W, H)
    cx = W * cx_frac; cy = H * cy_frac
    ln = s * 0.052
    # leaf-shaped hull: top is slightly arched, bottom is a shallow belly,
    # both ends taper to a sharp point.
    pts = [
        ((cx - ln), (cy + ln * .012)),
        ((cx - ln * .60), (cy - ln * .085)),
        ((cx - ln * .20), (cy - ln * .105)),
        ((cx + ln * .22), (cy - ln * .090)),
        ((cx + ln * .62), (cy - ln * .065)),
        ((cx + ln), (cy + ln * .015)),
        ((cx + ln * .58), (cy + ln * .170)),
        ((cx + ln * .20), (cy + ln * .225)),
        ((cx - ln * .20), (cy + ln * .225)),
        ((cx - ln * .58), (cy + ln * .165)),
    ]
    d.polygon([(x * ss, y * ss) for x, y in pts], fill=206)
    # a tiny curved awning, one short arc, so it reads as a boat not a cross
    d.arc([(cx - ln * .26) * ss, (cy - ln * .26) * ss, (cx + ln * .28) * ss, (cy - ln * .03) * ss], 200, 340, fill=160, width=max(1, int(ss * 1.0)))
    im = im.filter(ImageFilter.GaussianBlur(0.45 * ss)).resize((W, H), Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def _paper_texture(u, v, seed):
    """Very quiet paper fibre variation (not full-screen speckle)."""
    rng = np.random.default_rng(int(seed) + 7707)
    n = fbm(u * 5.0 + 2.0, v * 4.0 + 1.0, 4, 2.0, .5, int(seed) + 3)
    fine = fbm(u * 32.0, v * 24.0, 2, 2.0, .5, int(seed) + 9)
    return 1.0 + (n - .5) * 0.028 + (fine - .5) * 0.012


def _sky(img, u, v, seed, flags):
    H, W = img.shape[:2]
    night = flags["night"]
    if night:
        top = np.array([0.055, 0.085, 0.12]); bot = np.array([0.19, 0.27, 0.32])
        t = np.clip(v / .68, 0, 1)[..., None]
        sky = top[None, None, :] * (1 - t) + bot[None, None, :] * t
        img[:] = sky * (0.92 + .12 * fbm(u * 4, v * 4, 3, 2, .5, int(seed) + 17)[..., None])
        # small pin stars, never a giant moon
        rng = np.random.default_rng(int(seed) + 917)
        for k in range(27):
            x = int(rng.integers(0, W)); y = int(rng.integers(0, max(1, int(H * .34))))
            a = 0.22 + rng.random() * 0.55
            img[y, x] = img[y, x] * (1 - a) + np.array([.86, .88, .82]) * a
        if ZH["landscape"]["moon"] in flags.get("prompt", ""):
            mx, my, rr = W * .77, H * .19, min(W, H) * .031
            yy, xx = np.mgrid[0:H, 0:W]
            disk = _smooth(rr + 1, rr - 1, np.hypot(xx - mx, yy - my))
            img = _mix(img, np.array([.86, .82, .68]), disk * .72)
        return img
    # day: a very faint cool sky wash near the top, leaving clean warm paper below
    wash = np.array([.80, .87, .88])
    a = (1 - _smooth(.02, .56, v)) * 0.18
    a *= .65 + .35 * fbm(u * 2.8, v * 4.5, 3, 2, .5, int(seed) + 20)
    img = _mix(img, wash, a)
    if flags.get("sun"):
        # tiny pale sun behind the far ridge; no oversized disc
        sx, sy, rr = W * .74, H * .23, min(W, H) * .045
        yy, xx = np.mgrid[0:H, 0:W]
        halo = np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / (rr * 3.2) ** 2) * 0.20
        img = _mix(img, np.array([1.0, .86, .62]), halo)
        img = _mix(img, np.array([.98, .78, .50]), _smooth(rr + 1, rr - 1, np.hypot(xx - sx, yy - sy)) * .76)
    return img


def _mist(img, u, v, seed, flags):
    H, W = img.shape[:2]
    # Undulating, torn valley cloud bands: the centreline follows a low-
    # frequency fbm (not fixed y), and both ends are broken by larger noise.
    low = fbm(u * 2.25 + .4, .7, 3, 2.0, .5, int(seed) + 431)
    warp = (low - .5) * (.115 if W >= H else .080)
    n = fbm(u * 2.8 + 1.2, v * 6.2, 4, 2.0, .56, int(seed) + 421)
    n2 = fbm(u * 7.5 + 2.0, v * 16.0, 3, 2.0, .5, int(seed) + 422)
    band = np.exp(-((v - (.590 + warp)) / (.030 + .030 * np.clip(n2, .15, .85))) ** 2)
    band += np.exp(-((v - (.635 - warp * .55)) / (.020 + .020 * n)) ** 2) * .40
    stretch = _smooth(.35, .60, fbm(u * 2.5 + .3, u * .9 + 1.8, 3, 2.0, .5, int(seed) + 432))
    a = band * stretch * _smooth(.33, .58, n * .72 + n2 * .36) * .93
    if flags["rain"] or flags["mist"]:
        a = a * (1.20 if flags["mist"] else 1.0) + np.exp(-((v - .50 - warp) / .12) ** 2) * .18
        a *= _smooth(.34, .58, fbm(u * 3.0, v * 6.0, 3, 2.0, .5, int(seed) + 425))
    a = np.clip(a, 0, .95)
    if flags["night"]:
        mcol = np.array([.39, .48, .50]); a *= .78
    else:
        mcol = np.array([.955, .95, .925])
    return _mix(img, mcol, a)


def _ripple_mask(mask, seed, count, length, width=(1.0, 2.2), fill=(45, 145)):
    """Sparse, broken, slightly curved horizontal lake marks (not parallel rules)."""
    H, W = mask.shape
    rng = np.random.default_rng(int(seed) + 4781)
    ys, xs = np.nonzero(mask > .25)
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im)
    if len(xs) < 4:
        return np.zeros((H, W))
    for _ in range(int(count)):
        i = int(rng.integers(0, len(xs)))
        x = float(xs[i]); y = float(ys[i])
        ln = float(rng.uniform(*length) * np.exp(rng.normal(0, .40)))
        ln = min(ln, length[1] * 2.4)
        ang = rng.normal(0, .035)
        pts = [(x, y)]
        for step in range(3):
            x += math.cos(ang) * ln / 3.0
            y += math.sin(ang) * ln / 3.0 + rng.normal(0, .6)
            ang += rng.normal(0, .02)
            pts.append((x, y))
        d.line(pts, fill=int(rng.uniform(fill[0], fill[1])), width=max(1, int(round(rng.uniform(width[0], width[1])))), joint="curve")
    return (np.asarray(im, dtype=np.float64) / 255.0) * mask


def _water(img, u, v, seed, flags):
    """Water is laid before foreground cliffs; reflection is soft, ripples broken."""
    H, W = img.shape[:2]
    hy = .70 if W >= H else .66
    below = _smooth(hy - .004, hy + .012, v)
    if np.max(below) <= 0.001:
        return img
    src_y = np.clip(np.round(2 * hy * H - 1 - np.arange(H)).astype(int), 0, H - 1)
    refl = img[src_y].copy()
    refl = np.stack([_blur(refl[..., c], max(2.0, W / 650.0 * 2.4)) for c in range(3)], -1)
    wcol_top = np.array([.80, .86, .86]) if not flags["night"] else np.array([.11, .17, .22])
    wcol_bot = np.array([.68, .77, .79]) if not flags["night"] else np.array([.06, .10, .14])
    # vertical gradient water wash
    t = np.clip((v - hy) / (1 - hy), 0, 1)
    waterbase = wcol_top[None, None, :] * (1 - t[..., None]) + wcol_bot[None, None, :] * t[..., None]
    water = refl * .30 + waterbase * .70
    # faint, warped horizontal wash (no row-sinusoid)
    wash = fbm(u * 2.0 + .4, v * 47.0, 3, 2.0, .55, int(seed) + 591)
    water = water * (0.93 + .12 * _smooth(.34, .72, wash)[..., None])
    # broken ripple marks at two scales
    sc = max(1.0, W / 640.0)
    rip1 = _ripple_mask(below, int(seed) + 31, int(90 * sc), (8.0 * sc, 70.0 * sc), (1.0, 2.0), (55, 140))
    rip2 = _ripple_mask(below, int(seed) + 32, int(65 * sc), (4.0 * sc, 30.0 * sc), (1.0, 1.8), (45, 115))
    rip = np.clip(rip1 + rip2, 0, 1)
    lightcol = np.array([.955, .945, .905]) if not flags["night"] else np.array([.46, .54, .56])
    water = _mix(water, lightcol, rip * .48)
    darkmark = _ripple_mask(below, int(seed) + 33, int(60 * sc), (8.0 * sc, 55.0 * sc), (1.0, 1.8), (35, 100))
    water = _mix(water, np.array([.45, .55, .57]) if not flags["night"] else np.array([.03, .07, .10]), darkmark * .28)
    img = img * (1 - below[..., None]) + water * below[..., None]
    return img


def _spire_ridge(ux, seed, width, height):
    """One tall off-centre peak, low shoulders; no symmetrical triangle band."""
    rng = np.random.default_rng((int(seed) * 1103515245 + 12345) & 0xffffffff)
    c = float(rng.uniform(.26, .40) if rng.random() < .5 else rng.uniform(.60, .74))
    base = .665
    h = float(rng.uniform(.41, .50)); w = float(rng.uniform(.065, .100)) * (1.0 if width >= height else 1.18)
    skew = float(rng.uniform(.72, 1.25))
    dx = ux - c
    ww = np.where(dx < 0, w, w * skew)
    ridge = base - h * np.exp(-np.abs(dx / ww) ** 1.30)
    c2 = c + (1 if c < .5 else -1) * rng.uniform(.10, .19)
    w2 = float(rng.uniform(.044, .075)); h2 = float(rng.uniform(.09, .17))
    ridge -= h2 * np.exp(-np.abs((ux - c2) / w2) ** 1.45)
    c3 = c - (1 if c < .5 else -1) * rng.uniform(.18, .30)
    ridge -= float(rng.uniform(.04, .10)) * np.exp(-np.abs((ux - c3) / rng.uniform(.08, .15)) ** 1.5)
    jag = fbm(ux * 5.6 + 1.1, ux * 1.4 + 23.0, 4, 2.0, .5, int(seed) + 7) - .5
    fine = ridged_fbm(ux * 16.0 + 1.3, 17.0, 4, 2.0, .55, int(seed) + 19) - .45
    env = np.clip((base - ridge) / .25, 0, 1)
    ridge += (.050 * jag + .028 * fine) * env
    return np.clip(ridge, .06, .93)


def _gorge_ridge(ux, seed, width, height):
    """Left and right bank masses leaving an open central valley."""
    rng = np.random.default_rng((int(seed) * 1103515245 + 54321) & 0xffffffff)
    base = .625
    terms = [
        (rng.uniform(.05, .16), rng.uniform(.29, .37), rng.uniform(.12, .19), rng.uniform(.72, 1.2)),
        (rng.uniform(.24, .34), rng.uniform(.16, .24), rng.uniform(.055, .085), rng.uniform(.7, 1.3)),
        (rng.uniform(.84, .96), rng.uniform(.26, .34), rng.uniform(.115, .18), rng.uniform(.75, 1.25)),
        (rng.uniform(.66, .77), rng.uniform(.14, .22), rng.uniform(.055, .085), rng.uniform(.7, 1.25)),
    ]
    ridge = np.full_like(ux, base)
    for c, h, w, sk in terms:
        dx = ux - c; ww = np.where(dx < 0, w, w * sk)
        ridge -= h * np.exp(-np.abs(dx / ww) ** 1.36)
    jag = fbm(ux * 6.5 + 2.4, ux * 1.7 + 17.0, 4, 2.0, .5, int(seed) + 37) - .5
    fine = ridged_fbm(ux * 15.0 + 1.1, 19.0, 4, 2.0, .55, int(seed) + 43) - .45
    env = np.clip((base - ridge) / .22, 0, 1)
    ridge += (.052 * jag + .030 * fine) * env
    return np.clip(ridge, .07, .93)


def _shore_ridge(ux, seed, width, height):
    """A low shoreline far below the plain ranges; keeps the bottom strip small."""
    rng = np.random.default_rng((int(seed) * 1103515245 + 24680) & 0xffffffff)
    base = .848
    ridge = np.full_like(ux, base)
    for _ in range(int(rng.integers(1, 3))):
        c = float(rng.uniform(.15, .85)); h = float(rng.uniform(.012, .030)); w = float(rng.uniform(.12, .28))
        ridge -= h * np.exp(-((ux - c) / w) ** 2)
    ridge += .012 * (fbm(ux * 5.2 + .3, 1.3, 3, 2.0, .5, int(seed) + 61) - .5)
    ridge += .008 * (fbm(ux * 14.0, 3.1, 3, 2.0, .5, int(seed) + 63) - .5)
    return np.clip(ridge, .78, .93)


def _cloud_sea(img, u, v, seed, flags, top_base=.585):
    """Large quiet sea of cloud covering the bottom: blank, undulating paper white."""
    H, W = img.shape[:2]
    low = fbm(u * 2.15 + .6, .8, 3, 2.0, .55, int(seed) + 701)
    mid = fbm(u * 5.0 + 1.7, .3, 3, 2.0, .5, int(seed) + 702)
    top = top_base + .042 * (low - .5) * 2 + .015 * (mid - .5) * 2
    a = _smooth(-.010, .035, v - top)
    tear = fbm(u * 4.2, v * 11.0, 3, 2.0, .5, int(seed) + 703)
    a *= .80 + .20 * _smooth(.2, .7, tear)
    col = np.array([.38, .46, .49]) if flags["night"] else np.array([.972, .966, .946])
    return _mix(img, col, np.clip(a * .97, 0, .97))


def _gorge_center(t, seed):
    ph = ((int(seed) * 2654435761) & 0xffff) / 65535.0 * 2 * math.pi
    return .50 + .140 * np.sin(t * 3.0 + ph) * np.clip(t * 1.5, 0, 1) + .040 * t


def _gorge_river(img, u, v, seed, flags):
    """A meandering river that tapers into valley mist; broken, eroded banks."""
    H, W = img.shape[:2]
    prior = img.copy()
    vh = GORGE_VH
    t = np.clip((v - vh) / (1 - vh), 0, 1)
    cx = _gorge_center(t, seed)
    reach = _smooth(.0, .24, t)
    wide = 1.16 if flags["lake"] else 1.0
    hw = (.011 + .135 * wide * (t ** 1.12)) * reach * (1.0 if W >= H else .82)
    n1 = fbm(u * 4.7 + 1.0, v * 4.2, 4, 2.0, .5, int(seed) + 712) - .5
    n2 = fbm(u * 15.0 + 2.3, v * 10.0, 3, 2.0, .55, int(seed) + 714) - .5
    d = np.abs(u - cx) - hw + .028 * n1 + .010 * n2
    inside = _smooth(.006, -.006, d) * _smooth(vh, vh + .010, v) * _smooth(.0, .17, t)
    if flags["night"]:
        wc_top = np.array([.15, .21, .25]); wc_bot = np.array([.085, .13, .17])
    else:
        wc_top = np.array([.875, .910, .912]); wc_bot = np.array([.942, .943, .924])
    water = wc_top[None, None, :] * (1 - t[..., None]) + wc_bot[None, None, :] * t[..., None]
    # faint soft reflection of the banks (blurred color of the pre-river scene)
    refl = np.stack([_blur(prior[..., c], max(2.2, W / 650.0 * 4.5)) for c in range(3)], -1)
    water = water * .87 + refl * .13
    aa = (inside * .94)[..., None]
    img = img * (1 - aa) + water * aa
    sc = max(1.0, W / 640.0)
    rip = _ripple_mask(inside, int(seed) + 713, int(55 * sc), (7.0 * sc, 44.0 * sc), (1.0, 1.6), (38, 105))
    img = _mix(img, np.array([.96, .955, .925]) if not flags["night"] else np.array([.46, .54, .56]), rip * .27)
    return img


def _place_trees(img, ridge, seed, anchors, W, H, size_fracs=None, sink=0.006):
    """Place small ink-dot pines rooted on a ridge; they never cover its summit."""
    for i, xf in enumerate(anchors):
        ix = int(np.clip(round(xf * (W - 1)), 0, W - 1))
        yf = float(ridge[ix]) + sink
        hh = min(W, H) * (size_fracs[i] if size_fracs is not None else .19)
        sc = hh / (min(W, H) * .45)
        pm = _pine_mask(W, H, int(seed) + 1000 + i, anchor=(xf, yf), tree_height=hh, size_scale=sc)
        img = _mix(img, np.array([.075, .105, .105]), pm * .93)
    return img


def render_landscape(spec, width=None, height=None, seed=None):
    """Render a full landscape from a GVL-like spec with a `landscape` object.

    `layout_for_seed(seed)` picks one of three clearly different compositions:
    0 = solitary high peak rising out of a big cloud sea;
    1 = deep gorge with two banks and a blank meandering waterway;
    2 = low layered ranges + sparse shoreline pines.
    """
    ls = spec.get("landscape", {}) if isinstance(spec, dict) else {}
    prompt = ls.get("prompt", "") if isinstance(ls, dict) else ""
    canvas = spec.get("canvas", {})
    W = int(width if width is not None else canvas.get("width", 1280))
    H = int(height if height is not None else canvas.get("height", 720))
    seed = int(seed if seed is not None else spec.get("seed", 0))
    flags = parse_prompt(prompt, spec.get("render_style", "ink"))
    flags["prompt"] = prompt
    yy, xx = np.mgrid[0:H, 0:W]
    u = (xx + .5) / W
    v = (yy + .5) / H
    ux = u[0]
    paper = PAPER_NIGHT if flags["night"] else PAPER_DAY
    img = np.broadcast_to(paper, (H, W, 3)).copy()
    img = _sky(img, u, v, seed, flags)

    layout = layout_for_seed(seed)
    if flags["lake"] or flags["boat_explicit"]:
        layout = 1
    if flags["tree_explicit"] and layout == 0:
        layout = 2  # the explicit pine/tree prompt still has ground to stand on

    if layout == 0:  # High peak above clouds
        rf = _peaks_ridge(ux, seed + 101, W, H, far=True) + .030
        img = _draw_ridge(img, rf, u, v, seed + 101, .68, far=True, snow=flags["snow"], night=flags["night"])
        r = _spire_ridge(ux, seed, W, H)
        img = _draw_ridge(img, r, u, v, seed + 13, 1.0, far=False, snow=flags["snow"], night=flags["night"])
        img = _cloud_sea(img, u, v, seed, flags, top_base=.585)
    elif layout == 1:  # Valley framing open water
        rf1 = _peaks_ridge(ux, seed + 101, W, H, far=True) + .025
        img = _draw_ridge(img, rf1, u, v, seed + 101, .70, far=True, snow=flags["snow"], night=flags["night"])
        rf2 = _peaks_ridge(ux, seed + 207, W, H, far=True) - .005
        img = _draw_ridge(img, rf2, u, v, seed + 207, .80, far=True, snow=flags["snow"], night=flags["night"])
        rg = _gorge_ridge(ux, seed, W, H)
        img = _draw_ridge(img, rg, u, v, seed + 13, 1.0, far=False, snow=flags["snow"], night=flags["night"])
        img = _mist(img, u, v, seed + 3, flags)
        # mountain grey fades into paper at its feet before the river is laid
        img = _mix(img, paper, _smooth(.72, .985, v) * .56)
        img = _gorge_river(img, u, v, seed, flags)
        if flags["tree"] and flags["tree_explicit"]:
            rng = np.random.default_rng(seed + 801)
            anchors = [float(rng.uniform(.22, .31)), float(rng.uniform(.69, .78))]
            img = _place_trees(img, rg, seed, anchors, W, H, [.145, .13])
    else:  # Layered hills and sparse trees
        for i, off in enumerate((.006, .022, .038)):
            rr = _peaks_ridge(ux, seed + 201 + i * 67, W, H, far=True) + off
            img = _draw_ridge(img, rr, u, v, seed + 201 + i * 67, .62 + i * .09, far=True,
                              snow=flags["snow"], night=flags["night"])
        img = _mist(img, u, v, seed + 3, flags)
        img = _cloud_sea(img, u, v, seed + 5, flags, top_base=.705)
        shore = _shore_ridge(ux, seed, W, H)
        if flags["tree"]:
            rng = np.random.default_rng(seed + 815)
            # two groups with different density (a few close, then a sparse one/two)
            centers = [float(rng.uniform(.17, .33)), float(rng.uniform(.63, .84))]
            counts = [int(rng.integers(2, 4)), int(rng.integers(1, 3))]
            if flags["tree_explicit"]:
                counts[0] += 1
            anchors = []
            for cc, nn in zip(centers, counts):
                for _ in range(nn):
                    anchors.append(float(np.clip(cc + rng.normal(0, .050), .07, .93)))
            anchors = sorted(anchors)
            hfs = [float(rng.uniform(.11, .19)) for _ in anchors]
            # planted first, then the dark shore is painted over their lower trunks
            # so the roots are buried in the bank (not floating root props).
            img = _place_trees(img, shore, seed, anchors, W, H, hfs, sink=.028)
        img = _draw_ridge(img, shore, u, v, seed + 333, .66, far=False, snow=False, night=flags["night"])

    # birds are sparse, layout/seed dependent; no mandatory four; bird exclusions respected
    rngb = np.random.default_rng(int(seed) + 777)
    if not flags.get("bird", True):
        nbird = 0
    elif flags["bird_explicit"]:
        nbird = int(rngb.integers(2, 5))
    else:
        nbird = int(rngb.integers(0, 3))
    if flags["night"]:
        nbird = min(nbird, 1)
    if nbird > 0:
        bm = _bird_mask(W, H, seed, nbird)
        img = _mix(img, np.array([.20, .25, .27]) if not flags["night"] else np.array([.55, .61, .62]), bm * .62)

    # one small scale boat only where there is an explicit waterway/lake prompt
    if layout == 1 and flags["boat"]:
        tboat = .80
        cx = float(_gorge_center(np.array([(tboat - GORGE_VH) / (1 - GORGE_VH)]), seed)[0])
        boat = _boat_mask(W, H, seed, cx_frac=cx, cy_frac=tboat)
        img = _mix(img, np.array([.14, .19, .20]), boat * .74)

    img *= _paper_texture(u, v, seed)[..., None]
    if flags["rain"]:
        rng = np.random.default_rng(int(seed) + 9001)
        rain = np.zeros((H, W))
        for _ in range(70):
            x = rng.uniform(0, W); y0 = rng.uniform(.03, .40) * H
            ln = rng.uniform(.025, .09) * H; x2 = x - .17 * ln
            for t in np.linspace(0, 1, 12):
                xi = int(round(x + (x2 - x) * t)); yi = int(round(y0 + ln * t))
                if 0 <= xi < W and 0 <= yi < H:
                    rain[yi, xi] += .25
        rain = _blur(rain, .55)
        img = _mix(img, np.array([.72, .78, .77]), np.clip(rain, 0, .55))
    return np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)
