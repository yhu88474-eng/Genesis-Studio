"""Reusable, interpretable craft corrections selected from paired exercises.

These are small threshold rules, not a learned model of DeepSeek weights.
They run only when a generic GVL explicitly opts in with `learnedCraft: true`
(the plugin adds that flag to fresh LLM plans; manual/legacy GVL is untouched).
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .styles import _f, _u8, _luma, _blur, _sobel

# Thresholds selected from paired positive / degraded practice images; see
# experiments/round4/study/selection.json and ROUND4_REPORT.md.
CRAFT_RULES = {
    "value_range_floor": 0.374,     # selected threshold: balanced acc .958 on paired exercises
    "value_target": 0.60,
    "value_max_gain": 1.6,
    "edge95_floor": 0.0918,         # selected threshold: balanced acc .917 on paired exercises
    "unsharp_amount": 1.4,
    "border_ratio_ceiling": 12.0,   # informational: composition hint, no auto crop
}


def measure(image):
    """Small interpretable measures used by both exercises and tests."""
    a = _f(image) if image.dtype == np.uint8 else np.asarray(image, dtype=np.float64)
    lum = _luma(a)
    lo, hi = np.quantile(lum, [0.02, 0.98])
    # raw Sobel magnitude (not the normalized style helper) so thresholds are
    # comparable across images and calibrated against the exercise pairs.
    gx = np.zeros_like(lum); gy = np.zeros_like(lum)
    gx[:, 1:-1] = (lum[:, 2:] - lum[:, :-2]) * .5
    gy[1:-1, :] = (lum[2:, :] - lum[:-2, :]) * .5
    mag = np.hypot(gx, gy)
    h, w = lum.shape
    k = max(2, int(round(min(h, w) * 0.025)))
    if h <= 2 * k or w <= 2 * k:
        border = mag.ravel(); center = border
    else:
        border = np.concatenate([mag[:k].ravel(), mag[-k:].ravel(), mag[:, :k].ravel(), mag[:, -k:].ravel()])
        center = mag[k:-k, k:-k].ravel()
    c90 = float(np.quantile(center, .9)); b90 = float(np.quantile(border, .9))
    sat = float((a.max(axis=2) - a.min(axis=2)).mean())
    return {
        "value_range": float(hi - lo),
        "edge95": float(np.quantile(mag, .95)),
        "border_ratio": float(c90 / (b90 + 1e-6)),
        "saturation_mean": sat,
    }


def _tone_features(image):
    """Match train_tone_model.py exactly: 64x64 luminance coarse statistics + saturation."""
    import json
    from pathlib import Path
    arr = np.asarray(image, dtype=np.float64)
    if arr.max() > 1.0: arr = arr / 255.0
    l = .2126 * arr[..., 0] + .7152 * arr[..., 1] + .0722 * arr[..., 2]
    q = np.percentile(l, [2, 10, 50, 90, 98])
    im = Image.fromarray(np.clip(arr * 255 + .5, 0, 255).astype(np.uint8), 'RGB')
    lo = np.asarray(Image.fromarray((l * 255).astype(np.uint8)).resize((64, 64), Image.Resampling.LANCZOS), float) / 255.0
    sat = np.asarray(im.convert('HSV'), float)[..., 1].mean() / 255.0
    feats = [float(lo.mean()), float(lo.std()), float(np.percentile(lo, 90) - np.percentile(lo, 10)),
             float(np.abs(np.diff(lo, axis=1)).mean()), float(np.abs(np.diff(lo, axis=0)).mean()), float(sat)]
    return feats


def predict_reference_tone(image, model_path=None):
    """Learned 6-feature ridge → predicted full-res luminance range; never reads reference pixels."""
    import json
    from pathlib import Path
    if model_path is None:
        model_path = Path(__file__).resolve().parents[2] / 'data' / 'round13_tone_model.json'
    m = json.loads(Path(model_path).read_text())
    x = np.asarray(_tone_features(image), float); mu = np.asarray(m['feature_mean']); sd = np.asarray(m['feature_sd']); w = np.asarray(m['weights_standardized'])
    return float(np.dot((x - mu) / sd, w[:-1]) + w[-1])


def apply_craft(image, rules=None, use_learned_tone=False):
    """Apply only the two learned image-level repairs; return (uint8, report).

    - value broadening when p2–p98 is extremely compressed (value grouping)
    - mild unsharp only when p95 edge energy is extremely low (edges and textures)
    It never crops, recolors hue, changes text, adds decoration or touches
    hand-authored GVLs unless the caller explicitly sets learnedCraft.
    `use_learned_tone` swaps the hand-set .60 range target for the frozen
    real-reference pixel model in data/round13_tone_model.json.
    """
    rules = {**CRAFT_RULES, **(rules or {})}
    before = measure(image)
    rgb = _f(image)
    out = rgb.copy()
    actions = []
    l = _luma(rgb)
    if before["value_range"] < rules["value_range_floor"]:
        mid = float(np.quantile(l, .5))
        target = float(rules["value_target"]); predicted_range = None
        if use_learned_tone:
            try:
                predicted_range = max(.45, min(.82, predict_reference_tone(image)))
                target = predicted_range
            except Exception:
                predicted_range = None
        gain = min(rules["value_max_gain"], target / max(before["value_range"], 1e-4))
        l2 = np.clip((l - mid) * gain + .5, 0, 1)
        ratio = l2 / np.maximum(l, .025)
        out = np.clip(out * ratio[..., None], 0, 1)
        actions.append({"rule": "value_range", "gain": round(gain, 3), "before": before["value_range"],
                        "target": round(target, 4), "predicted_range": None if predicted_range is None else round(predicted_range, 4), "learnedTone": bool(use_learned_tone and predicted_range is not None)})
    if before["edge95"] < rules["edge95_floor"]:
        # Guard: do not sharpen a noisy image. The noise median is calibrated
        # on training clean .0011 vs noise-defect .08; .008 is conservative.
        noise = float(np.median(np.abs(l - _blur(l, 1.2))))
        if noise > .008:
            actions.append({"rule": "edge_clarity_skipped_noise", "noise": round(noise, 5)})
        else:
            radius = max(1.5, min(rgb.shape[:2]) / 160.0)
            soft = _blur(out, radius)
            out = np.clip(out + (out - soft) * rules["unsharp_amount"], 0, 1)
            actions.append({"rule": "edge_clarity", "radius": round(radius, 2), "before": before["edge95"]})
    after = measure(_u8(out))
    report = {"before": before, "after": after, "actions": actions, "changed": len(actions) > 0}
    return _u8(out), report
