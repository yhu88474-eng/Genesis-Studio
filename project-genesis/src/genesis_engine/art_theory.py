"""Round8 generic art-theory primitives used by both generic GVL and local landscapes.

Units: sRGB floats 0..1.  These are deliberately small composable laws, not
object templates: additive light colour, subtractive pigment mixing, HSV
harmony, Lambert-ish key/ambient shading, horizon perspective, aerial haze
and depth-of-field focus.  Optional top-level GVL `art` composes the light /
haze / focus parts; legacy specs without `art` are strictly untouched.
"""
from __future__ import annotations
import math
import numpy as np
from PIL import Image, ImageFilter


def _clip01(x): return np.clip(x, 0.0, 1.0)
def _smooth(a, b, x):
    t = _clip01((x - a) / (b - a + 1e-12)); return t * t * (3 - 2 * t)

def hex_rgb(value, fallback=(1, 1, 1)):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return np.array([float(v) / (255.0 if max(value) > 1 else 1.0) for v in value[:3]], dtype=np.float64)
    if isinstance(value, str) and value.startswith('#') and len(value) in (4, 7):
        h = value[1:]; h = ''.join(c * 2 for c in h) if len(h) == 3 else h
        try: return np.array([int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4)], dtype=np.float64)
        except Exception: pass
    return np.array(fallback, dtype=np.float64)

def to_linear(c): return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
def to_srgb(c): return np.where(c <= .0031308, c * 12.92, 1.055 * np.maximum(c, 0) ** (1 / 2.4) - .055)

def mix_light(a, b, t):
    """Physical (linear-light) mix: lights add in RGB; no pigment darkening."""
    a = np.asarray(a); b = np.asarray(b); t = np.asarray(t)
    if t.ndim == a.ndim - 1 and a.ndim >= 2: t = t[..., None]
    return _clip01(to_srgb(to_linear(a) * (1 - t) + to_linear(b) * t))

def mix_paint(a, b, t):
    """Simplified pigment absorption/reflection model: each layer multiplies
    reflected channels; not exact Kubelka-Munk.  Cyan+yellow=>green, cyan+magenta=>blue;
    endpoints equal a at t=0 and b at t=1."""
    a = np.asarray(a, dtype=np.float64); b = np.asarray(b, dtype=np.float64)
    return _clip01(np.power(a, 1 - t) * np.power(b, t))

def hsv_shift(rgb, hue_deg=0.0, sat=1.0, val=1.0):
    """Composable HSV adjustment; hue rotation expresses complementary/warm-cool relations."""
    import colorsys
    r, g, b = [float(_clip01(v)) for v in np.asarray(rgb)]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    h = (h + hue_deg / 360.0) % 1.0; s = float(_clip01(s * sat)); v = float(_clip01(v * val))
    return np.array(colorsys.hsv_to_rgb(h, s, v))

def complementary(rgb): return hsv_shift(rgb, 180.0)
def warm_key(cool_color): return hsv_shift(cool_color, 180.0)
def lambert(ndotl, ambient=.22, diffuse=.78): return ambient + diffuse * max(0.0, ndotl)
def perspective_scale(v, horizon=.45, far_scale=.35, near_scale=1.0):
    """Monocular depth proxy: camera scale from horizon to foreground."""
    t = _clip01((np.asarray(v) - horizon) / max(1e-6, 1 - horizon))
    return far_scale + (near_scale - far_scale) * (t ** 1.45)
def aerial_mix(rgb, haze_rgb, depth, max_amount=.85):
    """Depth-based aerial perspective; `depth` 0=near 1=far."""
    return mix_light(rgb, haze_rgb, _clip01(np.asarray(depth) * max_amount))

def focus_blur(img, amount=.4, center=(.5, .5), inner=.2, outer=.85, radius=None):
    """Soft-focus outside an elliptical focus region while keeping centre sharp."""
    if amount <= 0: return img
    h, w = img.shape[:2]; y, x = np.mgrid[0:h, 0:w]
    u = (x + .5) / w; v = (y + .5) / h
    d = np.sqrt(((u - center[0]) * (w / max(w, h))) ** 2 + ((v - center[1]) * (h / max(w, h))) ** 2)
    weight = _smooth(inner, outer, d) * float(amount)
    rad = radius if radius is not None else max(.7, min(w, h) * .006)
    blurred = np.asarray(Image.fromarray(np.uint8(_clip01(img) * 255 + .5), 'RGB').filter(ImageFilter.GaussianBlur(rad)), dtype=np.float64) / 255.0
    return img * (1 - weight[..., None]) + blurred * weight[..., None]

def apply_art_direction(image, art):
    """Apply optional top-level GVL `art` (light/ambient/haze/focus) to a float
    RGB image.  Preserves local colour; no global hue filter.  Returns image."""
    if not isinstance(art, dict): return image
    img = np.asarray(image, dtype=np.float64).copy(); h, w = img.shape[:2]
    y, x = np.mgrid[0:h, 0:w]; u = (x + .5) / w; v = (y + .5) / h
    lum = img[..., 0] * .2126 + img[..., 1] * .7152 + img[..., 2] * .0722
    # local-color-preserving light colour + ambient shadow colour (warm/cool is relative)
    light = art.get('light') if isinstance(art.get('light'), dict) else {}
    ambient = art.get('ambient') if isinstance(art.get('ambient'), dict) else {}
    if light or ambient:
        t = _smooth(.18, .82, lum)
        if light:
            kc = hex_rgb(light.get('color', '#ffd8a8')); ks = float(light.get('strength', .16) or 0)
            img = img + kc[None, None, :] * (ks * t)[..., None]
        if ambient:
            ac = hex_rgb(ambient.get('color', '#58728c')); ass = float(ambient.get('strength', .10) or 0)
            img = img + ac[None, None, :] * (ass * (1 - t))[..., None]
    # aerial/horizon haze is spatial, not a uniform filter
    haze = art.get('haze') if isinstance(art.get('haze'), dict) else {}
    if haze:
        hc = hex_rgb(haze.get('color', '#c9d7e2')); amt = float(haze.get('amount', .12) or 0)
        hz = float(haze.get('horizon', .43)); band = max(.02, float(haze.get('band', .18)))
        wgt = _clip01(amt * np.exp(-((v - hz) / band) ** 2))
        img = img * (1 - wgt[..., None]) + hc[None, None, :] * wgt[..., None]
    # spatial focus / depth cue
    focus = art.get('focus') if isinstance(art.get('focus'), dict) else {}
    if focus:
        ctr = focus.get('center', [.5, .5]); ctr = [float(ctr[0]), float(ctr[1])] if isinstance(ctr, (list, tuple)) and len(ctr) >= 2 else [.5, .5]
        img = focus_blur(img, amount=float(focus.get('amount', .3) or 0), center=ctr,
                         inner=float(focus.get('inner', .25)), outer=float(focus.get('outer', .85)))
    return _clip01(img)
