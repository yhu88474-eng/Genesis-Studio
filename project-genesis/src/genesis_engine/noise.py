"""Small deterministic noise functions used by GVL expressions."""

from __future__ import annotations

import numpy as np


def _hash01(ix, iy, seed=0):
    """Integer lattice hash → pseudo-random uint32-derived float in [0, 1)."""
    with np.errstate(over="ignore"):
        x = ix.astype(np.int64) * np.int64(374761393)
        y = iy.astype(np.int64) * np.int64(668265263)
        h = (x + y + np.int64(seed) * np.int64(1442695041)) & np.int64(0xFFFFFFFF)
        h = (h ^ (h >> 13)) * np.int64(1274126177) & np.int64(0xFFFFFFFF)
        h = h ^ (h >> 16)
        h = h & np.int64(0xFFFFFFFF)
    return h.astype(np.float64) / 4294967296.0


def value_noise(x, y, seed=0):
    """Smooth 2D value noise in [0, 1]. x and y may be scalars or arrays."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    ix = np.floor(x)
    iy = np.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    uy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    ix = ix.astype(np.int64)
    iy = iy.astype(np.int64)
    a = _hash01(ix, iy, seed)
    b = _hash01(ix + 1, iy, seed)
    c = _hash01(ix, iy + 1, seed)
    d = _hash01(ix + 1, iy + 1, seed)
    top = a * (1.0 - ux) + b * ux
    bottom = c * (1.0 - ux) + d * ux
    return top * (1.0 - uy) + bottom * uy


def fbm(x, y, octaves=5, lacunarity=2.0, gain=0.5, seed=0):
    """Fractal Brownian motion over value noise; output in [0, 1]."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    total = np.zeros(np.broadcast_shapes(x.shape, y.shape), dtype=np.float64)
    norm = 0.0
    amp = 1.0
    freq = 1.0
    for i in range(max(1, int(octaves))):
        total += amp * value_noise(x * freq + 13.7 * i, y * freq - 7.3 * i, seed + 1013 * i)
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / max(norm, 1e-12)


def ridged_fbm(x, y, octaves=5, lacunarity=2.0, gain=0.5, seed=0):
    """Ridged multifractal (suitable for cloud edges / mountain ridges)."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    total = np.zeros(np.broadcast_shapes(x.shape, y.shape), dtype=np.float64)
    norm = 0.0
    amp = 1.0
    freq = 1.0
    for i in range(max(1, int(octaves))):
        n = value_noise(x * freq + 41.0 * i, y * freq + 17.0 * i, seed + 7919 * i)
        ridge = 1.0 - np.abs(2.0 * n - 1.0)
        total += amp * ridge * ridge
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / max(norm, 1e-12)


def turbulence(x, y, octaves=5, lacunarity=2.0, gain=0.5, seed=0):
    """Absolute-value turbulence."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    total = np.zeros(np.broadcast_shapes(x.shape, y.shape), dtype=np.float64)
    norm = 0.0
    amp = 1.0
    freq = 1.0
    for i in range(max(1, int(octaves))):
        n = value_noise(x * freq + 31.0 * i, y * freq + 13.0 * i, seed + 3571 * i)
        total += amp * np.abs(2.0 * n - 1.0)
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / max(norm, 1e-12)
