"""Genesis colour utilities — small, dependency-free (numpy only)."""

from __future__ import annotations

import numpy as np


def clamp01(value):
    return np.clip(value, 0.0, 1.0)


def smoothstep(edge0, edge1, x):
    x = np.asarray(x, dtype=np.float64)
    a = np.asarray(edge0, dtype=np.float64)
    b = np.asarray(edge1, dtype=np.float64)
    lo = np.minimum(a, b)
    hi = np.maximum(a, b)
    t = clamp01((x - lo) / np.maximum(hi - lo, 1e-12))
    v = t * t * (3.0 - 2.0 * t)
    # Descending edges are a common mask idiom (1 outside, 0 inside).
    # GLSL leaves this undefined, but GVL defines it as a mirrored ramp.
    return np.where(a <= b, v, 1.0 - v)


def mix(a, b, t):
    return a * (1.0 - t) + b * t


def step(edge, x):
    """Vectorized GLSL-style step: 1 where x >= edge, else 0."""
    return np.where(np.asarray(x) >= np.asarray(edge), 1.0, 0.0)


def parse_color_rgba(value, palette=None):
    """Parse #rgb/#rgba/#rrggbb/#rrggbbaa, a palette name or 3/4-number list.
    Returns float RGBA (straight colour, 0..1).  Invalid hex lengths/chars raise."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("#"):
            digits = text[1:]
            if len(digits) in (3, 4):
                digits = "".join(ch * 2 for ch in digits)
            if len(digits) not in (6, 8) or any(ch not in "0123456789abcdefABCDEF" for ch in digits):
                raise ValueError(f"invalid colour: {value!r}")
            try:
                rgb = [int(digits[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
                alpha = (int(digits[6:8], 16) / 255.0) if len(digits) == 8 else 1.0
            except ValueError as exc:
                raise ValueError(f"invalid colour: {value!r}") from exc
            return np.array(rgb + [alpha], dtype=np.float64)
        if palette and text in palette:
            return parse_color_rgba(palette[text], palette)
        raise ValueError(f"unknown palette colour: {value!r}")
    arr = np.asarray(value, dtype=np.float64)
    if arr.shape not in ((3,), (4,)):
        raise ValueError(f"colour must be 3 or 4 numbers or a hex/palette name: {value!r}")
    pad = np.array([1.0]) if arr.shape == (3,) else np.array([], dtype=np.float64)
    vals = np.concatenate([arr, pad]) if arr.shape == (3,) else arr.copy()
    if np.any(vals > 1.0):
        vals = vals / 255.0
    return np.clip(vals, 0.0, 1.0)


def parse_color(value, palette=None):
    """Legacy RGB view; rgba inputs are accepted and their alpha is handled by
    the color/alpha-aware layer code through parse_color_rgba."""
    return parse_color_rgba(value, palette)[:3]


def parse_stops(stops, palette=None, with_alpha=False):
    """Return (positions, colours) for [[position, colour], ...] stops."""
    if not stops:
        raise ValueError("a gradient needs at least one stop")
    positions, colours = [], []
    for entry in stops:
        if isinstance(entry, dict):
            pos = float(entry["at"])
            colour = entry["color"]
        else:
            pos, colour = float(entry[0]), entry[1]
        positions.append(pos)
        rgba = parse_color_rgba(colour, palette)
        colours.append(rgba if with_alpha else rgba[:3])
    order = np.argsort(positions)
    return np.asarray(positions, dtype=np.float64)[order], np.stack(colours)[order]


def interp_stops_rgba(values, positions, colours):
    """Premultiplied-alpha interpolation of RGBA stops; returns straight rgb, alpha.
    This avoids black fringes when a transparent stop's RGB is undefined/zero."""
    v = np.asarray(values, dtype=np.float64); cols = np.asarray(colours, dtype=np.float64)
    if len(positions) == 1:
        a = np.full(v.shape, float(cols[0, 3])); rgb = np.broadcast_to(cols[0, :3], v.shape + (3,)).copy()
        return np.clip(rgb, 0, 1), a
    alpha = np.interp(v, positions, cols[:, 3])
    prem = np.empty(v.shape + (3,), dtype=np.float64)
    for c in range(3):
        prem[..., c] = np.interp(v, positions, cols[:, c] * cols[:, 3])
    rgb = np.divide(prem, np.maximum(alpha[..., None], 1e-12))
    rgb = np.where(alpha[..., None] > 1e-12, rgb, 0.0)
    return np.clip(rgb, 0.0, 1.0), np.clip(alpha, 0.0, 1.0)


def interp_stops(values, positions, colours):
    """Evaluate colour stops for an array of scalar positions."""
    v = np.asarray(values, dtype=np.float64)
    if len(positions) == 1:
        outer = np.broadcast_to(colours[0], v.shape + (3,)).copy()
        return outer
    out = np.empty(v.shape + (3,), dtype=np.float64)
    for channel in range(3):
        out[..., channel] = np.interp(v, positions, colours[:, channel])
    return out


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def luminance(rgb):
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
