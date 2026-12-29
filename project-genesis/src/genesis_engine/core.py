"""Genesis Visual Language v1 runtime.

GVL is a compact JSON scene language for a language model: canvas, palette,
layer stack, normalized/pixel coordinates, SDF geometry, text, expressions,
seed and post. The renderer is deterministic, numpy + Pillow only, offline.
"""

from __future__ import annotations

import copy
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .color import clamp01, interp_stops, interp_stops_rgba, luminance, mix, parse_color, parse_color_rgba, parse_stops, smoothstep, step
from .noise import fbm, ridged_fbm, turbulence, value_noise
from .raycast import layer_raycast3d
from .safe_expr import evaluate_expression, ExpressionError, MAX_EXPRESSION_CHARS


class GvlError(ValueError):
    pass



def _ternary_skip_string(s, i):
    q = s[i]; i += 1
    while i < len(s):
        if s[i] == '\\': i += 2; continue
        if s[i] == q: return i + 1
        i += 1
    raise GvlError('conditional expression: unterminated string literal')


def _ternary_top_question(s):
    depth = 0; i = 0
    while i < len(s):
        c = s[i]
        if c in "'\"": i = _ternary_skip_string(s, i); continue
        if c in '([{': depth += 1
        elif c in ')]}':
            depth -= 1
            if depth < 0: raise GvlError('conditional expression: unbalanced brackets')
        elif depth == 0 and c == '?': return i
        i += 1
    if depth != 0: raise GvlError('conditional expression: unbalanced brackets')
    return -1


def _ternary_colon(s, qpos):
    depth = 0; pending = 0; i = qpos + 1
    while i < len(s):
        c = s[i]
        if c in "'\"": i = _ternary_skip_string(s, i); continue
        if c in '([{': depth += 1
        elif c in ')]}':
            depth -= 1
            if depth < 0: raise GvlError('conditional expression: unbalanced brackets')
        elif depth == 0:
            if c == '?': pending += 1
            elif c == ':':
                if pending == 0: return i
                pending -= 1
        i += 1
    raise GvlError('conditional expression: missing ":" (use cond ? a : b)')


def _ternary_matching(s, i):
    pairs = {'(':')','[':']','{':'}'}; stack = [pairs[s[i]]]; i += 1
    while i < len(s):
        c = s[i]
        if c in "'\"": i = _ternary_skip_string(s, i); continue
        if c in pairs: stack.append(pairs[c])
        elif c in ')]}':
            if not stack or stack[-1] != c: raise GvlError('conditional expression: mismatched brackets')
            stack.pop()
            if not stack: return i
        i += 1
    raise GvlError('conditional expression: unbalanced brackets')


def rewrite_ternary_expression(expression):
    """Rewrite restricted C-style `cond ? a : b` to elementwise np.where(...).
    Only the token structure is changed; evaluation stays in the same sandbox.
    Malformed conditionals raise GvlError instead of being passed ambiguously."""
    s = str(expression)
    q = _ternary_top_question(s)
    if q >= 0:
        c = _ternary_colon(s, q)
        cond, yes, no = s[:q].strip(), s[q+1:c].strip(), s[c+1:].strip()
        if not cond or not yes or not no: raise GvlError('conditional expression: empty condition/branch')
        return 'np.where((' + rewrite_ternary_expression(cond) + '), (' + rewrite_ternary_expression(yes) + '), (' + rewrite_ternary_expression(no) + '))'
    # No top-level conditional: recurse into bracketed sub-expressions, leaving
    # strings and all non-conditional Python syntax untouched.
    out = []; i = 0
    while i < len(s):
        c = s[i]
        if c in "'\"":
            j = _ternary_skip_string(s, i); out.append(s[i:j]); i = j; continue
        if c in '([{':
            j = _ternary_matching(s, i)
            inner = s[i+1:j]
            out.append(c + (rewrite_ternary_expression(inner) if '?' in inner else inner) + s[j])
            i = j + 1; continue
        out.append(c); i += 1
    return ''.join(out)
	
FONT_CANDIDATES = {
    "sans": [
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ],
    "serif": [
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/System/Library/Fonts/Times.ttc",
    ],
    "songti": [
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ],
    "arial": ["/System/Library/Fonts/Supplemental/Arial.ttf"],
}


def _first_font_path(name):
    candidates = FONT_CANDIDATES.get(str(name), None)
    if candidates is None:
        p = Path(str(name)).expanduser()
        if p.exists():
            return str(p)
        raise GvlError(f"unknown font {name!r}")
    for path in candidates:
        if Path(path).exists():
            return path
    raise GvlError(f"no font found for {name!r}")


def _font(name, size):
    return ImageFont.truetype(_first_font_path(name), int(max(1, round(size))))


def _grid(width, height):
    yy, xx = np.mgrid[0:height, 0:width]
    xx = xx.astype(np.float64)
    yy = yy.astype(np.float64)
    u = (xx + 0.5) / width
    v = (yy + 0.5) / height
    return xx, yy, u, v, width / height


def _sd_circle(x, y, cx, cy, r):
    return np.sqrt((x - cx) ** 2 + (y - cy) ** 2) - r


def _sd_box(x, y, cx, cy, hw, hh):
    qx = np.abs(x - cx) - hw
    qy = np.abs(y - cy) - hh
    return np.sqrt(np.maximum(qx, 0) ** 2 + np.maximum(qy, 0) ** 2) + np.minimum(np.maximum(qx, qy), 0)


def _sd_roundbox(x, y, cx, cy, hw, hh, r):
    return _sd_box(x, y, cx, cy, hw - r, hh - r) - r


def _sd_ring(x, y, cx, cy, r, width):
    return np.abs(np.sqrt((x - cx) ** 2 + (y - cy) ** 2) - r) - width / 2.0


def _sd_segment(x, y, ax, ay, bx, by):
    px, py = x - ax, y - ay
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    h = np.clip((px * dx + py * dy) / max(denom, 1e-12), 0.0, 1.0)
    return np.sqrt((px - dx * h) ** 2 + (py - dy * h) ** 2)


def _sd_ellipse(x, y, cx, cy, rx, ry):
    """Cheap scaled-circle approximation; intended for masks and soft shapes."""
    return (np.sqrt(((x - cx) / max(rx, 1e-6)) ** 2 + ((y - cy) / max(ry, 1e-6)) ** 2) - 1.0) * min(rx, ry)


def _sd_polygon(x, y, vertices):
    """Signed distance to an arbitrary simple polygon (vertex list of [x, y])."""
    px = np.asarray(x, dtype=np.float64)
    py = np.asarray(y, dtype=np.float64)
    shape = np.broadcast_shapes(px.shape, py.shape)
    px = np.broadcast_to(px, shape)
    py = np.broadcast_to(py, shape)
    verts = [(float(v[0]), float(v[1])) for v in vertices]
    if len(verts) < 3:
        raise GvlError("sd_polygon needs at least 3 vertices")
    inside = np.zeros(shape, dtype=bool)
    closest = np.full(shape, np.inf, dtype=np.float64)
    n = len(verts)
    for i in range(n):
        ax, ay = verts[i]
        bx, by = verts[(i + 1) % n]
        dist = _sd_segment(px, py, ax, ay, bx, by)
        closest = np.minimum(closest, dist)
        cond = ((ay > py) != (by > py))
        # Only evaluate this edge where the scanline actually crosses it. Using
        # max(by-ay, 0) here would corrupt downward edges (a real bug caught by
        # the v1 test render).
        denom = np.where(cond, by - ay, 1.0)
        intersect_x = (bx - ax) * (py - ay) / denom + ax
        inside ^= cond & (px < intersect_x)
    return np.where(inside, -closest, closest)


def _sd_triangle(x, y, ax, ay, bx, by, cx, cy):
    return _sd_polygon(x, y, [[ax, ay], [bx, by], [cx, cy]])


# ---- Round 5 reusable geometry helpers (all additive; no external APIs) ----
def _rot_x(x, y, cx, cy, deg):
    r = math.radians(float(deg)); c, s = math.cos(r), math.sin(r)
    return (x - cx) * c + (y - cy) * s


def _rot_y(x, y, cx, cy, deg):
    r = math.radians(float(deg)); c, s = math.cos(r), math.sin(r)
    return -(x - cx) * s + (y - cy) * c


def _polar_r(x, y, cx, cy):
    return np.hypot(x - cx, y - cy)


def _polar_a(x, y, cx, cy):
    return np.degrees(np.arctan2(y - cy, x - cx))


def _shape(x, y):
    px = np.asarray(x, dtype=np.float64); py = np.asarray(y, dtype=np.float64)
    return np.broadcast_to(px, np.broadcast_shapes(px.shape, py.shape)), np.broadcast_to(py, np.broadcast_shapes(px.shape, py.shape))


def _sd_polyline(x, y, points):
    """Unsigned distance to a connected polyline (for limbs, hair, stems, strokes)."""
    if len(points) < 2:
        raise GvlError("sd_polyline needs at least 2 points")
    px, py = _shape(x, y)
    pts = [(float(v[0]), float(v[1])) for v in points]
    closest = np.full(px.shape, np.inf, dtype=np.float64)
    for i in range(len(pts) - 1):
        ax, ay = pts[i]; bx, by = pts[i + 1]
        closest = np.minimum(closest, _sd_segment(px, py, ax, ay, bx, by))
    return closest


def _sd_capsule(x, y, ax, ay, bx, by, r):
    """Filled round-ended connector (limbs, handles, branches, stems)."""
    return _sd_segment(x, y, ax, ay, bx, by) - float(r)


def _bezier_points(x0, y0, x1, y1, x2, y2, x3, y3, steps=18):
    t = np.linspace(0.0, 1.0, max(3, int(steps)))[:, None]
    p0 = np.array([x0, y0], dtype=float); p1 = np.array([x1, y1], dtype=float)
    p2 = np.array([x2, y2], dtype=float); p3 = np.array([x3, y3], dtype=float)
    return ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)


def _sd_bezier(x, y, x0, y0, x1, y1, x2, y2, x3, y3, steps=18):
    """Unsigned distance to a cubic Bézier path. Use with stroke/outline or
    offset it to make a filled ribbon (e.g. sd_bezier(...) - thickness)."""
    pts = _bezier_points(x0, y0, x1, y1, x2, y2, x3, y3, steps)
    return _sd_polyline(x, y, pts)


def _sd_arc(x, y, cx, cy, r, a0, a1, steps=24):
    """Unsigned distance to a circular arc in degrees (screen coords)."""
    t = np.linspace(math.radians(float(a0)), math.radians(float(a1)), max(3, int(steps)))
    pts = np.stack([cx + r * np.cos(t), cy + r * np.sin(t)], axis=1)
    return _sd_polyline(x, y, pts)


def _sd_ellipse_rot(x, y, cx, cy, rx, ry, deg):
    return _sd_ellipse(_rot_x(x, y, cx, cy, deg), _rot_y(x, y, cx, cy, deg), 0, 0, rx, ry)


def _smin(a, b, k):
    h = clamp01(0.5 + 0.5 * (b - a) / max(float(k), 1e-9))
    return mix(b, a, h) - k * h * (1.0 - h)


class RenderContext:
    def __init__(self, spec, width, height, seed, logical_width=None, logical_height=None):
        self.spec = spec
        self.width = width
        self.height = height
        self.logical_width = int(logical_width if logical_width is not None else width)
        self.logical_height = int(logical_height if logical_height is not None else height)
        self.seed = int(seed)
        self.palette = spec.get("palette", {})
        self.figure_reports = []
        # Prior rendered layer alpha by explicit layer id. Used only when a mask
        # string names an existing earlier layer (including ids like 'floor' or
        # 'window' which would otherwise collide with math names); explicit
        # masks dict and ordinary expressions remain unchanged.
        self._layer_alpha_by_id = {}
        self._mask_layer_ids = _collect_mask_layer_ids(spec)
        self._hold_overlays = []
        self._hold_frames = []
        self.xx, self.yy, self.u, self.v, self.aspect = _grid(width, height)
        logical_x = self.xx * (self.logical_width / width)
        logical_y = self.yy * (self.logical_height / height)
        self.env = {
            "np": np,
            "x": logical_x,
            "y": logical_y,
            "u": self.u,
            "v": self.v,
            "aspect": self.aspect,
            "W": self.logical_width,
            "H": self.logical_height,
            "seed": self.seed,
            "pi": math.pi,
            "hipot": np.hypot,
            "abs": np.abs,
            "min": np.minimum,
            "max": np.maximum,
            "clip": np.clip,
            "sqrt": np.sqrt,
            "exp": np.exp,
            "log": np.log,
            "sin": np.sin,
            "cos": np.cos,
            "tan": np.tan,
            "floor": np.floor,
            "ceil": np.ceil,
            "round": np.round,
            "arctan2": np.arctan2,
            "hypot": np.hypot,
            "smoothstep": smoothstep,
            "step": step,
            "mirror_x": lambda v, axis: 2 * axis - v,
            "mirror_y": lambda v, axis: 2 * axis - v,
            "mix": mix,
            "noise": value_noise,
            "fbm": fbm,
            "ridge": ridged_fbm,
            "turbulence": turbulence,
            "sd_circle": _sd_circle,
            "sd_box": _sd_box,
            "sd_roundbox": _sd_roundbox,
            "sd_ring": _sd_ring,
            "sd_segment": _sd_segment,
            "sd_ellipse": _sd_ellipse,
            "sd_polygon": _sd_polygon,
            "sd_triangle": _sd_triangle,
            "sd_polyline": _sd_polyline,
            "sd_capsule": _sd_capsule,
            "sd_bezier": _sd_bezier,
            "sd_arc": _sd_arc,
            "sd_ellipse_rot": _sd_ellipse_rot,
            "rot_x": _rot_x,
            "rot_y": _rot_y,
            "polar_r": _polar_r,
            "polar_a": _polar_a,
            "smin": _smin,
            "luma": luminance,
        }
        self.env["pal"] = {name: parse_color(colour, self.palette) for name, colour in self.palette.items()}
        # Shared named points let a limb and its attached shoe/reflection use
        # the same joint/baseline number, independent of individual drawing code.
        anchors_raw = spec.get("anchors")
        if isinstance(anchors_raw, dict):
            anchor_values = {}
            for anchor_name, anchor_value in anchors_raw.items():
                if isinstance(anchor_value, (list, tuple)):
                    anchor_values[str(anchor_name)] = np.asarray(anchor_value, dtype=np.float64)
                elif isinstance(anchor_value, (int, float, np.integer, np.floating)):
                    anchor_values[str(anchor_name)] = float(anchor_value)
                elif isinstance(anchor_value, str):
                    anchor_values[str(anchor_name)] = self.eval(anchor_value)
            self.env["anchors"] = anchor_values
        for name, expression in (spec.get("vars") or {}).items():
            try:
                self.env[str(name)] = self.eval(expression) if isinstance(expression, str) else expression
            except GvlError as exc:
                raise GvlError(f"vars.{name}: {exc}") from exc

    def eval(self, expression):
        # R15: all expressions (preview, manual, model, re-render) go through the
        # explicit AST numeric interpreter below. No Python eval/exec/compile fallback.
        if isinstance(expression, (int, float, np.floating, np.integer)):
            return float(expression)
        if not isinstance(expression, str):
            raise GvlError(f"expression must be a string or number, got {type(expression).__name__}")
        if len(expression) > MAX_EXPRESSION_CHARS:
            raise GvlError(f"expression too long (> {MAX_EXPRESSION_CHARS} chars)")
        try:
            code = rewrite_ternary_expression(expression) if '?' in expression else expression
            return evaluate_expression(code, self.env)
        except ExpressionError as exc:
            raise GvlError(f"expression failed: {expression!r}: {exc}") from exc
        except Exception as exc:  # BLE001
            raise GvlError(f"expression failed: {expression!r}: {exc}") from exc


def _finite_layer(src, alpha):
    src = np.nan_to_num(np.asarray(src, dtype=np.float64), nan=0.0, posinf=1.0, neginf=0.0)
    a = np.nan_to_num(np.asarray(alpha, dtype=np.float64), nan=0.0, posinf=1.0, neginf=0.0)
    return src, a


def _blend(dst, src, alpha, mode):
    src, _a_guard = _finite_layer(src, alpha)
    if src.shape == (3,):
        src = np.broadcast_to(src, dst.shape)
    a = _a_guard
    if a.ndim == 0:
        a = np.full(dst.shape[:2], float(a), dtype=np.float64)
    a = clamp01(a)[..., None]
    if mode == "normal":
        return dst * (1.0 - a) + src * a
    if mode == "add":
        return clamp01(dst + src * a)
    if mode == "screen":
        return 1.0 - (1.0 - dst) * (1.0 - src * a)
    if mode == "multiply":
        return dst * (1.0 - a + src * a)
    if mode == "overlay":
        lo = 2 * dst * src
        hi = 1 - 2 * (1 - dst) * (1 - src)
        over = np.where(dst <= 0.5, lo, hi)
        return dst * (1.0 - a) + over * a
    raise GvlError(f"unknown blend mode: {mode!r}")


def _collect_mask_layer_ids(spec):
    """Only ids named by a later `mask: id`/`!id` need alpha retained. Keeps
    the Round13 memory use close to R12 instead of storing every layer alpha."""
    out = set()
    def add_ref(ref):
        if isinstance(ref, str):
            name = ref.strip();
            if name.startswith('!'): name = name[1:].strip()
            # bare layer id only; expressions stay expressions
            if name and not any(ch.isspace() or ch in '()+-*/<>=.,' for ch in name): out.add(name)
        elif isinstance(ref, dict) and isinstance(ref.get('ref'), str):
            add_ref(ref['ref'])
    def walk(layers):
        if not isinstance(layers, list): return
        for l in layers:
            if not isinstance(l, dict): continue
            if 'mask' in l: add_ref(l['mask'])
            if l.get('type') == 'group':
                if 'clip' in l: add_ref(l['clip'])
                walk(l.get('layers'))
    walk(spec.get('layers'))
    return out


def _remember_layer_alpha(ctx, layer, alpha):
    if not isinstance(layer, dict): return
    lid = layer.get('id')
    if isinstance(lid, str) and lid.strip() and lid.strip() in getattr(ctx, '_mask_layer_ids', set()):
        ctx._layer_alpha_by_id[lid.strip()] = np.clip(np.asarray(alpha, dtype=np.float64), 0.0, 1.0).copy()


def _mask_value(ref, ctx):
    """Resolve a mask: inline expression, inline {sdf:...}, named mask,
    inverted named mask, or {ref:name,invert:bool}. Named masks are cached so
    every layer that clips to an opening uses exactly the same array."""
    if isinstance(ref, dict):
        inv = bool(ref.get('invert', False))
        if 'ref' in ref:
            v = _mask_value(ref['ref'], ctx)
            return (1.0 - v) if inv else v
        if 'sdf' in ref:
            d = np.asarray(ctx.eval(ref['sdf']), dtype=np.float64)
            aa = float(ref.get('aa', 1.0))
            v = np.clip(0.5 - d / max(aa, 1e-6), 0.0, 1.0)
            return (1.0 - v) if inv else v
        if 'expr' in ref:
            v = np.clip(np.asarray(ctx.eval(ref['expr']), dtype=np.float64), 0.0, 1.0)
            return (1.0 - v) if inv else v
        raise GvlError('mask object needs ref, expr or sdf')
    if isinstance(ref, str):
        name = ref.strip()
        invert = False
        if name.startswith('!'):
            invert = True; name = name[1:].strip()
        masks = ctx.spec.get('masks') if isinstance(ctx.spec.get('masks'), dict) else {}
        if name in masks:
            cache = getattr(ctx, '_named_mask_cache', None)
            if cache is None: cache = {}; ctx._named_mask_cache = cache
            if name not in cache:
                definition = masks[name]
                if isinstance(definition, str):
                    cache[name] = np.clip(np.asarray(ctx.eval(definition), dtype=np.float64), 0.0, 1.0)
                elif isinstance(definition, dict) and 'sdf' in definition:
                    cache[name] = _mask_value({'sdf': definition['sdf'], 'aa': definition.get('aa', 1.0)}, ctx)
                elif isinstance(definition, dict) and 'expr' in definition:
                    cache[name] = _mask_value({'expr': definition['expr']}, ctx)
                elif isinstance(definition, dict) and 'ref' in definition:
                    cache[name] = _mask_value(definition, ctx)
                else:
                    raise GvlError(f"named mask {name!r} needs an expression or {{sdf:...}}")
                if isinstance(definition, dict) and definition.get('invert') is True:
                    cache[name] = 1.0 - cache[name]
            v = cache[name]
        elif name in getattr(ctx, '_layer_alpha_by_id', {}):
            # A model may write a prior layer id (or !id) as a mask. Exact-id
            # reference wins over math/env names (e.g. id 'floor', 'window').
            v = ctx._layer_alpha_by_id[name]
        else:
            v = np.clip(np.asarray(ctx.eval(name), dtype=np.float64), 0.0, 1.0)
        return (1.0 - v) if invert else v
    v = np.clip(np.asarray(ref, dtype=np.float64), 0.0, 1.0)
    return v


def _apply_group_priority(src, alpha, priority):
    """Focus priority is a real local visual weight, not metadata only."""
    if priority not in ('primary', 'secondary', 'background'):
        return src
    lum = luminance(src)[..., None]
    if priority == 'primary':
        out = lum + (src - lum) * 1.12
        out = (out - .5) * 1.10 + .5 + .018
        im = Image.fromarray((clamp01(out) * 255).astype(np.uint8), 'RGB').filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=2))
        return np.asarray(im, dtype=np.float64) / 255.0
    if priority == 'secondary':
        out = lum + (src - lum) * .86
        return np.clip(out * .92, 0, 1)
    return np.clip((lum + (src - lum) * .72) * .88, 0, 1)


def _opacity(spec):
    return float(spec.get("opacity", 1.0))


def _maybe_visible(spec):
    return spec.get("visible", True) is not False and spec.get("hidden", False) is not True


def _layer_gradient(spec, ctx):
    stops = parse_stops(spec.get("stops"), ctx.palette, with_alpha=True)
    kind = spec.get("kind", "linear")
    if spec.get("type") == "radial":
        kind = "radial"
    if kind == "radial":
        center = spec.get("center", [0.5, 0.5])
        cx, cy = float(center[0]), float(center[1])
        radius = float(spec.get("radius", 0.5)) * min(ctx.width, ctx.height)
        dist = np.sqrt(((ctx.u - cx) * ctx.width) ** 2 + ((ctx.v - cy) * ctx.height) ** 2)
        t = dist / max(radius, 1e-9)
    else:
        if "angle" in spec:
            angle = math.radians(float(spec["angle"]))
            raw = (ctx.u - 0.5) * math.sin(angle) + (ctx.v - 0.5) * math.cos(angle)
            lo, hi = float(raw.min()), float(raw.max())
            t = (raw - lo) / max(hi - lo, 1e-9)
        else:
            direction = str(spec.get("direction", "vertical"))
            if direction == "vertical":
                t = ctx.v
            elif direction == "horizontal":
                t = ctx.u
            elif direction == "diagonal":
                t = (ctx.u + ctx.v) / 2.0
            else:
                raise GvlError(f"unknown gradient direction: {direction!r}")
    if spec.get("reverse") is True:
        t = 1.0 - t
    src, stop_alpha = interp_stops_rgba(np.clip(t, 0.0, 1.0), stops[0], stops[1])
    if "alpha" in spec:
        alpha = np.asarray(ctx.eval(spec["alpha"]), dtype=np.float64)
    else:
        alpha = np.ones((ctx.height, ctx.width), dtype=np.float64)
    alpha = np.broadcast_to(alpha, (ctx.height, ctx.width)) * stop_alpha * _opacity(spec)
    return src, alpha, str(spec.get("blend", "normal"))


def _layer_solid(spec, ctx):
    rgba = parse_color_rgba(spec.get("color", "#000000"), ctx.palette)
    alpha = spec.get("alpha", 1.0)
    if isinstance(alpha, str):
        alpha = ctx.eval(alpha)
    a = np.broadcast_to(np.asarray(alpha, dtype=np.float64), (ctx.height, ctx.width)) * float(rgba[3]) * _opacity(spec)
    return np.broadcast_to(rgba[:3], (ctx.height, ctx.width, 3)).copy(), a, str(spec.get("blend", "normal"))


def _layer_field(spec, ctx):
    field = ctx.eval(spec["field"])
    field = np.asarray(field, dtype=np.float64)
    field = np.broadcast_to(field, (ctx.height, ctx.width)).copy()
    color_alpha = np.ones((ctx.height, ctx.width), dtype=np.float64)
    if "colors" in spec:
        positions, colours = parse_stops([(s[0], s[1]) for s in spec["colors"]], ctx.palette, with_alpha=True)
        src, color_alpha = interp_stops_rgba(field, positions, colours)
    elif "color_b" in spec:
        lo = float(spec.get("lo", 0.0))
        hi = float(spec.get("hi", 1.0))
        tt = clamp01((field - lo) / max(hi - lo, 1e-9))
        a = parse_color_rgba(spec.get("color_a", "#000000"), ctx.palette)
        b = parse_color_rgba(spec["color_b"], ctx.palette)
        src, color_alpha = interp_stops_rgba(tt, np.array([0.0, 1.0]), np.stack([a, b]))
    else:
        rgba = parse_color_rgba(spec.get("color", "#ffffff"), ctx.palette)
        src = np.broadcast_to(rgba[:3], (ctx.height, ctx.width, 3)).copy()
        color_alpha = np.full((ctx.height, ctx.width), float(rgba[3]), dtype=np.float64)
    if "alpha" in spec:
        alpha = np.asarray(ctx.eval(spec["alpha"]), dtype=np.float64)
    else:
        alpha = np.ones((ctx.height, ctx.width), dtype=np.float64)
    alpha = np.broadcast_to(alpha, (ctx.height, ctx.width)) * color_alpha * _opacity(spec)
    return src, alpha, str(spec.get("blend", "normal"))


def _layer_sdf(spec, ctx):
    if "sdf" in spec:
        distance = np.asarray(ctx.eval(spec["sdf"]), dtype=np.float64)
    elif "d" in spec:
        distance = np.asarray(ctx.eval(spec["d"]), dtype=np.float64)
    else:
        raise GvlError("sdf layer needs a 'sdf' expression")
    distance = np.broadcast_to(distance, (ctx.height, ctx.width)).copy()
    aa = float(spec.get("aa", 1.0))
    # Planner-generated SDFs often used a numeric `alpha` without `opacity`;
    # accept it for GVL1.1/1.0 as a compatibility opacity. Explicit `opacity`
    # always wins (do not multiply alpha on top of it).
    sdf_alpha = None
    if 'opacity' not in spec and 'alpha' in spec:
        try:
            av = ctx.eval(spec['alpha']) if isinstance(spec['alpha'], str) else spec['alpha']
            sdf_alpha = np.broadcast_to(np.asarray(av, dtype=np.float64), (ctx.height, ctx.width)).copy()
            if not np.isfinite(sdf_alpha).all(): raise GvlError('non-finite sdf alpha')
            sdf_alpha = np.clip(sdf_alpha, 0.0, 1.0)
        except Exception as exc:
            raise GvlError(f"sdf alpha failed: {exc}") from exc
    version = str(ctx.spec.get("gvl", "1.0"))
    # GVL 1.0 is preserved bit-for-bit: stroke meant an outline-only ring.
    if version.startswith("1.0"):
        if "stroke" in spec:
            half = float(spec["stroke"]) / 2.0
            coverage = np.clip(0.5 - (np.abs(distance) - half) / max(aa, 1e-6), 0.0, 1.0)
        else:
            coverage = np.clip(0.5 - distance / max(aa, 1e-6), 0.0, 1.0)
        colour = parse_color_rgba(spec.get("fill", "#ffffff"), ctx.palette)
        a0 = coverage * float(colour[3]) * _opacity(spec)
        if sdf_alpha is not None: a0 = a0 * sdf_alpha
        return np.broadcast_to(colour[:3], (ctx.height, ctx.width, 3)).copy(), a0, str(spec.get("blend", "normal"))

    # GVL 1.1 explicit semantics:
    #   fill only / stroke only / fill+stroke / neither -> default white fill.
    #   stroke:0 means NO stroke (not a zero-width hollow ring).
    raw_stroke = spec.get("stroke", None)
    try:
        stroke_w = 0.0 if raw_stroke is None or raw_stroke is False or (isinstance(raw_stroke, str) and raw_stroke.strip().lower() in ("", "none")) else float(raw_stroke)
    except (TypeError, ValueError) as exc:
        raise GvlError(f"stroke must be a numeric width in GVL 1.1, got {raw_stroke!r}") from exc
    if stroke_w < 0:
        raise GvlError("stroke width must be >= 0")
    fill_val = spec.get("fill", None)
    fill_off = ("fill" in spec and (fill_val is None or fill_val is False or (isinstance(fill_val, str) and fill_val.strip().lower() in ("", "none", "transparent"))))
    fill_on = (not fill_off) and ("fill" in spec or stroke_w <= 0)
    inside = np.clip(0.5 - distance / max(aa, 1e-6), 0.0, 1.0)
    if stroke_w > 0:
        half = stroke_w / 2.0
        ring = np.clip(0.5 - (np.abs(distance) - half) / max(aa, 1e-6), 0.0, 1.0)
    else:
        ring = np.zeros_like(inside)

    fill_color = None
    fill_alpha = 1.0
    auto_material = False
    material = ''
    if fill_on:
        fill_rgba = parse_color_rgba(spec.get("fill", "#ffffff"), ctx.palette)
        fill_color = np.broadcast_to(fill_rgba[:3], (ctx.height, ctx.width, 3)).copy()
        fill_alpha = float(fill_rgba[3])
        # Short scifi plans need not hand-enumerate every detail: a scene-level
        # styleKit adds material-aware lights only to unprotected solid SDFs.
        # Sky (gradient/field), skin, water and tagged protect:true stay untouched.
        style_kit = str(spec.get("styleKit", "")) == "scifi" or str(ctx.spec.get("styleKit", "")) == "scifi"
        material = str(spec.get("material", "")).lower()
        protected = spec.get("protect") is True or material in ("skin", "hair", "water", "sky", "foliage", "plant", "fur", "leaf", "wood", "paper", "cloth", "soft")
        auto_material = style_kit and not protected and fill_on
        if auto_material and material == "": material = "metal"
        shade = spec.get("shade")
        if auto_material and not isinstance(shade, dict) and material in ("metal", "glass", "rubber"):
            shade = {"metal": {"depth": min(ctx.logical_width, ctx.logical_height) * .075, "ambient": .44, "strength": .72, "specular": .55, "shininess": 34},
                     "glass": {"depth": min(ctx.logical_width, ctx.logical_height) * .06, "ambient": .55, "strength": .30, "specular": .80, "shininess": 64},
                     "rubber": {"depth": min(ctx.logical_width, ctx.logical_height) * .06, "ambient": .78, "strength": .18, "specular": 0.0}}[material]
        if isinstance(shade, dict):
            depth = max(1e-6, float(shade.get("depth", min(ctx.logical_width, ctx.logical_height) * .07)))
            hgt = np.sqrt(np.clip(-distance / depth, 0.0, 1.0))
            gy, gx = np.gradient(hgt)
            nx, ny = -gx, -gy
            nz = np.ones_like(hgt)
            inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
            nx *= inv; ny *= inv; nz *= inv
            lv = np.asarray(shade.get("light", [-0.55, -0.65, 0.52]), dtype=np.float64)
            ln = float(np.linalg.norm(lv)) or 1.0; lv = lv / ln
            ndl = np.clip(nx * lv[0] + ny * lv[1] + nz * lv[2], 0.0, 1.0)
            ambient = float(shade.get("ambient", .62)); strength = float(shade.get("strength", .52))
            tone = np.clip(ambient + strength * ndl, 0.0, 1.45)
            fill_color = np.clip(fill_color * tone[..., None], 0.0, 1.0)
            specular = float(shade.get("specular", 0.0))
            if specular > 0:
                hl = np.power(ndl, float(shade.get("shininess", 18.0)))
                fill_color = np.clip(fill_color + (hl * specular)[..., None], 0.0, 1.0)

    # Procedural mechanical surface details (local, clipped to this SDF):
    # bevel edge, panel seams, rivets and a controlled inner glow. These are
    # generated from the actual shape mask/metrics, not a screen-wide filter.
    detail = spec.get("detail")
    if auto_material and material == "metal" and not isinstance(detail, dict):
        detail = {"bevel": 2.4, "bevel_color": "#d6f1f6", "bevel_strength": .30,
                  "rivets": {"count": 2, "radius": 1.7, "side": "top", "inset": 6, "color": "#b1d0d6"}}
    if fill_on and isinstance(detail, dict):
        xx = np.asarray(ctx.env["x"], dtype=np.float64); yy = np.asarray(ctx.env["y"], dtype=np.float64)
        bw = float(detail.get("bevel", 0.0) or 0.0)
        if bw > 0:
            rim = np.clip(1.0 + distance / max(bw, 1e-6), 0.0, 1.0) ** 1.5
            bc = np.asarray(parse_color(detail.get("bevel_color", "#d9eff5"), ctx.palette), dtype=np.float64)
            bs = float(detail.get("bevel_strength", .34))
            fill_color = np.clip(fill_color * (1 - rim * bs)[..., None] + bc[None, None, :] * (rim * bs)[..., None], 0, 1)
        shape_mask = inside > .5
        if shape_mask.any():
            x0 = float(xx[shape_mask].min()); x1 = float(xx[shape_mask].max())
            y0 = float(yy[shape_mask].min()); y1 = float(yy[shape_mask].max())
            seams = detail.get("seams")
            if isinstance(seams, dict):
                sm = np.zeros_like(inside, dtype=bool)
                sw = float(seams.get("width", 1.2)); nx = int(seams.get("x", 0) or 0); ny = int(seams.get("y", 0) or 0)
                for i in range(1, nx + 1):
                    sm |= np.abs(xx - (x0 + (x1 - x0) * i / (nx + 1))) <= sw / 2
                for i in range(1, ny + 1):
                    sm |= np.abs(yy - (y0 + (y1 - y0) * i / (ny + 1))) <= sw / 2
                sm &= shape_mask
                sc = np.asarray(parse_color(seams.get("color", "#0c1a21"), ctx.palette), dtype=np.float64)
                sa = float(seams.get("strength", .72))
                fill_color = np.clip(fill_color * (1 - sm[..., None] * sa) + sc[None, None, :] * (sm[..., None] * sa), 0, 1)
            riv = detail.get("rivets")
            if isinstance(riv, dict):
                rc = np.asarray(parse_color(riv.get("color", "#c1d4db"), ctx.palette), dtype=np.float64)
                cnt = max(1, int(riv.get("count", 3))); rr = float(riv.get("radius", 1.7)); inset = float(riv.get("inset", 4.0))
                side = str(riv.get("side", "top")); ry = y0 + inset if side == "top" else y1 - inset
                for i in range(cnt):
                    rx = x0 + inset + (x1 - x0 - 2 * inset) * (i / max(1, cnt - 1) if cnt > 1 else .5)
                    d = np.sqrt((xx - rx) ** 2 + (yy - ry) ** 2)
                    a = np.clip(rr + .5 - d, 0.0, 1.0) * .9
                    fill_color = np.clip(fill_color * (1 - a[..., None]) + rc[None, None, :] * a[..., None], 0, 1)
            glow = detail.get("glow")
            if isinstance(glow, dict):
                gw = float(glow.get("width", 2.2)); gstr = float(glow.get("strength", .5))
                band = np.clip(1.0 - np.abs(distance + gw * .5) / max(gw * .5, 1e-6), 0.0, 1.0) ** 1.4
                gc = np.asarray(parse_color(glow.get("color", "#62e8ff"), ctx.palette), dtype=np.float64)
                fill_color = np.clip(fill_color + gc[None, None, :] * (band * gstr)[..., None], 0, 1)

    stroke_color = None
    stroke_alpha = 1.0
    if stroke_w > 0:
        raw_sc = spec.get("stroke_color", None)
        if raw_sc is None and fill_on:
            stroke_color = np.clip(np.asarray(fill_color) * .42, 0.0, 1.0)
            stroke_alpha = fill_alpha
        else:
            sc_rgba = parse_color_rgba(raw_sc if raw_sc is not None else "#1b1b1b", ctx.palette)
            stroke_color = np.broadcast_to(sc_rgba[:3], (ctx.height, ctx.width, 3)).copy()
            stroke_alpha = float(sc_rgba[3])
    if fill_on and stroke_w > 0:
        a_fill = np.clip(inside * (1.0 - ring), 0.0, 1.0) * fill_alpha
        a_stroke = np.clip(ring, 0.0, 1.0) * stroke_alpha
        total_a = np.clip(a_fill + a_stroke, 0.0, 1.0)
        src = (stroke_color * a_stroke[..., None] + fill_color * a_fill[..., None]) / np.maximum(total_a[..., None], 1e-9)
        coverage = total_a
    elif fill_on:
        src = fill_color; coverage = inside * fill_alpha
    elif stroke_w > 0:
        src = stroke_color; coverage = ring * stroke_alpha
    else:
        # Only an sdf with no fill/stroke: keep the old white fill default.
        src = np.broadcast_to(parse_color("#ffffff", ctx.palette), (ctx.height, ctx.width, 3)).copy(); coverage = inside
    alpha = coverage * _opacity(spec)
    if sdf_alpha is not None: alpha = alpha * sdf_alpha
    return np.clip(src, 0.0, 1.0), alpha, str(spec.get("blend", "normal"))

MAX_PATH_COMMANDS = 512
MAX_PATH_POINTS = 30000
MAX_PATH_SAMPLES = 40000

def _path_num(v, ctx, label):
    """Path coordinates are logical-canvas pixels. They can be finite numbers
    or numeric expressions evaluated by the safe AST interpreter (e.g. anchors)."""
    if isinstance(v, bool) or not isinstance(v, (int, float, str, np.integer, np.floating)):
        raise GvlError(f"path {label} must be a finite number or numeric expression, got {type(v).__name__}")
    try:
        val = ctx.eval(v) if isinstance(v, str) else v
        arr = np.asarray(val, dtype=np.float64)
    except Exception as exc:
        raise GvlError(f"bad path coordinate {label}: {exc}") from exc
    if arr.ndim != 0 or not np.isfinite(arr):
        raise GvlError(f"path {label} must be one finite scalar")
    f = float(arr)
    if abs(f) > 1e6: raise GvlError(f"path {label} is outside the finite path bound")
    return f

def _path_commands(spec, ctx):
    raw = spec.get("path")
    if not isinstance(raw, (list, tuple)) or len(raw) == 0:
        raise GvlError("path layer needs non-empty path commands: [['M',x,y],['C',...],['L',x,y],['Z']]")
    if len(raw) > MAX_PATH_COMMANDS: raise GvlError(f"path has too many commands ({len(raw)} > {MAX_PATH_COMMANDS})")
    subs=[]; cur=None; total=0
    for i,cmd in enumerate(raw):
        if not isinstance(cmd,(list,tuple)) or len(cmd)==0 or not isinstance(cmd[0],str):
            raise GvlError(f"path command #{i} must be [op, numbers...]")
        op=cmd[0].upper()
        if op=='M':
            if len(cmd)!=3: raise GvlError(f"path command #{i}: M needs x,y")
            cur={'start':(_path_num(cmd[1],ctx,f'[{i}].x'),_path_num(cmd[2],ctx,f'[{i}].y')),'segs':[],'closed':False}
            subs.append(cur); total+=1
        elif op in ('L','C'):
            if cur is None: raise GvlError(f"path command #{i}: {op} before M")
            if op=='L':
                if len(cmd)!=3: raise GvlError(f"path command #{i}: L needs x,y")
                p=(_path_num(cmd[1],ctx,f'[{i}].x'),_path_num(cmd[2],ctx,f'[{i}].y')); cur['segs'].append(('L',p)); total+=1
            else:
                if len(cmd)!=7: raise GvlError(f"path command #{i}: C needs x1,y1,x2,y2,x,y")
                c1=(_path_num(cmd[1],ctx,f'[{i}].x1'),_path_num(cmd[2],ctx,f'[{i}].y1'))
                c2=(_path_num(cmd[3],ctx,f'[{i}].x2'),_path_num(cmd[4],ctx,f'[{i}].y2'))
                to=(_path_num(cmd[5],ctx,f'[{i}].x'),_path_num(cmd[6],ctx,f'[{i}].y')); cur['segs'].append(('C',(c1,c2,to))); total+=1
        elif op=='Z':
            if len(cmd)!=1 or cur is None: raise GvlError(f"path command #{i}: Z needs an open started subpath")
            cur['closed']=True; cur=None
        else: raise GvlError(f"path command #{i}: unsupported op {cmd[0]!r}; allowed M,L,C,Z")
        if total > MAX_PATH_POINTS: raise GvlError('path has too many commands')
    if not subs: raise GvlError('path has no M subpath')
    return subs

def _path_sample(subs):
    """Sample every L/C with adaptive fixed count; return subpath point lists and total length."""
    all_sets=[]; total_len=0.0; total_pts=0
    for sp in subs:
        pts=[np.asarray(sp['start'],float)]; p0=np.asarray(sp['start'],float); acc=0.0
        for kind,data in sp['segs']:
            if kind=='L':
                p1=np.asarray(data,float); n=max(1,int(np.ceil(np.linalg.norm(p1-p0)/4.0)))
                for j in range(1,n+1): pts.append(p0+(p1-p0)*(j/n))
                acc+=float(np.linalg.norm(p1-p0)); p0=p1
            else:
                c1,c2,p1=[np.asarray(z,float) for z in data]
                # rough control polygon length; 10..36 samples per cubic, capped globally
                cl=float(np.linalg.norm(c1-p0)+np.linalg.norm(c2-c1)+np.linalg.norm(p1-c2))
                n=int(np.clip(np.ceil(cl/5.0),10,36))
                for j in range(1,n+1):
                    t=j/n; mt=1-t
                    pt=mt**3*p0+3*mt*mt*t*c1+3*mt*t*t*c2+t**3*p1
                    pts.append(pt); acc+=float(np.linalg.norm(pt-pts[-2]))
                p0=p1
        if sp['closed']:
            if np.linalg.norm(pts[-1]-pts[0])>1e-9:
                acc+=float(np.linalg.norm(pts[0]-pts[-1])); pts.append(pts[0].copy())
        total_pts+=len(pts)
        if total_pts>MAX_PATH_SAMPLES: raise GvlError(f"path has too many sampled points (> {MAX_PATH_SAMPLES}); reduce commands")
        total_len+=acc; all_sets.append((pts,acc,sp['closed']))
    return all_sets,total_len

def _layer_path(spec, ctx):
    """R15: restricted vector path. path commands M/L/C/Z in logical canvas px.
    closed subpaths may be filled; optional stroke supports constant width or a
    numeric width list interpolated over total path arclength (taper/pressure).
    Internally supersampled masks (2x when canvas not supersampled) => AA.
    """
    subs=_path_commands(spec, ctx); sets,total_len=_path_sample(subs)
    fill_spec=spec.get('fill','none'); fill_off=fill_spec is None or fill_spec is False or (isinstance(fill_spec,str) and fill_spec.strip().lower() in ('','none','transparent'))
    fill_on=not fill_off
    if fill_on and any(not s['closed'] for s in subs): raise GvlError('path fill needs every subpath closed with Z; otherwise use stroke only')
    stroke_spec=spec.get('stroke',None)
    if isinstance(stroke_spec,str) and not stroke_spec.strip().lower().startswith('#') and not stroke_spec.strip().lower() in ('none','transparent'):
        # palette color names are allowed; "none" means no stroke
        stroke_ok=stroke_spec.strip().lower() not in ('','none','transparent')
    else: stroke_ok=stroke_spec is not None and not (isinstance(stroke_spec,str) and stroke_spec.strip().lower() in ('','none','transparent'))
    raw_w=spec.get('stroke_width',1.0)
    if isinstance(raw_w,(list,tuple)):
        if not (2 <= len(raw_w) <= 64): raise GvlError('path stroke_width list needs 2..64 finite non-negative numbers')
        widths=[float(z) for z in raw_w]
    else:
        widths=[float(raw_w)]
    if any((not np.isfinite(w)) or w < 0 for w in widths): raise GvlError('path stroke_width must be finite and >= 0')
    if max(widths)>max(ctx.logical_width,ctx.logical_height)*.5: raise GvlError('path stroke_width is too large')
    stroke_on=stroke_ok and max(widths)>0
    if not fill_on and not stroke_on: raise GvlError('path needs visible fill or stroke')
    # Continuous anti-alias mask: 2x when the caller asked for ss=1; otherwise
    # the normal supersample resize supplies anti-aliasing.
    aaf=1 if ctx.width != ctx.logical_width else 2
    hw,hh=ctx.width*aaf,ctx.height*aaf
    sx=hw/float(ctx.logical_width); sy=hh/float(ctx.logical_height)
    def px(p): return (float(p[0])*sx,float(p[1])*sy)
    fill_img=Image.new('L',(hw,hh),0); fd=ImageDraw.Draw(fill_img)
    if fill_on:
        for pts,_,closed in sets: fd.polygon([px(p) for p in pts],fill=255)
    stroke_img=Image.new('L',(hw,hh),0)
    if stroke_on:
        sd=ImageDraw.Draw(stroke_img)
        # per sampled point width from global arclength progress; list maps start..end (full path)
        flat=[]; cum=0.0
        for pts,acc,closed in sets:
            for j,p in enumerate(pts):
                if j>0: cum+=float(np.linalg.norm(p-pts[j-1]))
                flat.append((p,cum))
        if len(widths)==1: wlist=[widths[0]]*len(flat)
        else: wlist=list(np.interp([c/max(total_len,1e-9) for _,c in flat], np.linspace(0,1,len(widths)), widths))
        k=0
        for pts,acc,closed in sets:
            n=len(pts)
            # each segment; round caps at every vertex, average width per span
            for j in range(n-1):
                w0=wlist[k+j]; w1=wlist[k+j+1]; w=(w0+w1)*.5*sx
                p0=px(pts[j]); p1=px(pts[j+1]); wpx=max(1,int(round(w)))
                sd.line([p0,p1],fill=255,width=wpx)
            for j,p in enumerate(pts):
                w=wlist[k+j]*sx
                rad=max(.5,w*.5); q=px(p); sd.ellipse((q[0]-rad,q[1]-rad,q[0]+rad,q[1]+rad),fill=255)
            k+=n
    if aaf>1:
        fill_img=fill_img.resize((ctx.width,ctx.height),Image.Resampling.BOX); stroke_img=stroke_img.resize((ctx.width,ctx.height),Image.Resampling.BOX)
    fm=np.asarray(fill_img,dtype=np.float64)/255.; sm=np.asarray(stroke_img,dtype=np.float64)/255.
    fill_rgba=parse_color_rgba(fill_spec,ctx.palette) if fill_on else None
    stroke_rgba=parse_color_rgba(stroke_spec,ctx.palette) if stroke_on else None
    fa=fm*(fill_rgba[3] if fill_rgba is not None else 0)*_opacity(spec)
    sa=sm*(stroke_rgba[3] if stroke_rgba is not None else 0)*_opacity(spec)
    if 'alpha' in spec:
        av=np.asarray(ctx.eval(spec['alpha']),dtype=np.float64); av=np.broadcast_to(av,(ctx.height,ctx.width)); fa=fa*av; sa=sa*av
    if fill_rgba is None: fa=np.zeros_like(sm)
    if stroke_rgba is None: sa=np.zeros_like(sm)
    total=np.clip(sa + fa*(1-sa),0,1)
    fc=(fill_rgba[:3] if fill_rgba is not None else np.zeros(3))
    sc=(stroke_rgba[:3] if stroke_rgba is not None else np.zeros(3))
    src=np.broadcast_to(fc,(ctx.height,ctx.width,3)).copy()
    if stroke_rgba is not None:
        src=np.where(total[...,None]>1e-12,(sc[None,None,:]*sa[...,None] + fc[None,None,:]*(fa*(1-sa))[...,None])/np.maximum(total[...,None],1e-12),src)
    return np.clip(src,0,1),total,str(spec.get('blend','normal'))

def _layer_stars(spec, ctx):
    rng = np.random.default_rng(ctx.seed + int(spec.get("seed", 0)))
    count = int(spec.get("count", 80))
    if count <= 0:
        return np.zeros((ctx.height, ctx.width, 3)), np.zeros((ctx.height, ctx.width)), "normal"
    xr = spec.get("x_range", [0.0, 1.0])
    yr = spec.get("y_range", [0.0, 0.65])
    xs = rng.uniform(float(xr[0]), float(xr[1]), count) * ctx.width
    ys = rng.uniform(float(yr[0]), float(yr[1]), count) * ctx.height
    rmin, rmax = spec.get("radius", [0.45, 1.15])
    radii = rng.uniform(float(rmin), float(rmax), count)
    bmin, bmax = spec.get("brightness", [0.35, 1.0])
    brightness = rng.uniform(float(bmin), float(bmax), count)
    rgba = parse_color_rgba(spec.get("color", "#ffffff"), ctx.palette)
    tile = np.zeros((ctx.height, ctx.width), dtype=np.float64)
    for sx, sy, radius, bright in zip(xs, ys, radii, brightness):
        rad = max(3.0, radius * 3.5)
        x0 = max(0, int(math.floor(sx - rad)))
        x1 = min(ctx.width, int(math.ceil(sx + rad)) + 1)
        y0 = max(0, int(math.floor(sy - rad)))
        y1 = min(ctx.height, int(math.ceil(sy + rad)) + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        dx = ctx.u[y0:y1, x0:x1] * ctx.width - sx
        dy = ctx.v[y0:y1, x0:x1] * ctx.height - sy
        tile[y0:y1, x0:x1] += bright * np.exp(-(dx * dx + dy * dy) / (2.0 * max(radius, 0.35) ** 2))
    tile = clamp01(tile)
    src = np.broadcast_to(rgba[:3], (ctx.height, ctx.width, 3)).copy()
    return src, tile * float(rgba[3]) * _opacity(spec), str(spec.get("blend", "screen"))


def _layer_text(spec, ctx):
    try:
        # GVL coordinates are logical canvas pixels. At supersample=2 the
        # raster layer is larger; multiply all typographic metrics so text is
        # positioned and sized identically at both resolutions.
        scale = ctx.width / ctx.logical_width
        fpath = _first_font_path(spec.get("font", "sans"))
        font = ImageFont.truetype(fpath, int(round(float(spec.get("size", 32)) * scale)))
    except Exception as exc:  # noqa: BLE001
        raise GvlError(f"text layer: {exc}") from exc
    image = Image.new("RGBA", (ctx.width, ctx.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    rgba = parse_color_rgba(spec.get("color", "#ffffff"), ctx.palette)
    fill = tuple(int(round(v * 255)) for v in rgba[:3]) + (int(round(float(rgba[3]) * 255)),)
    x = float(spec.get("x", ctx.logical_width / 2)) * scale
    y = float(spec.get("y", ctx.logical_height / 2)) * scale
    anchor = spec.get("anchor", "mm")
    spacing = float(spec.get("spacing", 4)) * scale
    align = spec.get("align", "center")
    text = str(spec.get("text", ""))
    if spec.get("text_key") == "sign.rain_city" and not text:
        from .lexicon import ZH
        text = ZH["sign"]["rain_city"]
    if "tracking" in spec:
        tracking = float(spec["tracking"]) * scale
        lines = text.split("\n")
        heights = [font.getbbox(line or " ") for line in lines]
        line_h = max(b[3] - b[1] for b in heights) + spacing
        for li, line in enumerate(lines):
            widths = [font.getlength(ch) for ch in line]
            total = sum(widths) + tracking * max(0, len(line) - 1)
            if anchor[0] == "m":
                cx = x - total / 2.0
            elif anchor[0] == "r":
                cx = x - total
            else:
                cx = x
            cy = y - line_h * (len(lines) - 1) / 2.0 + li * line_h
            for ch, wch in zip(line, widths):
                draw.text((cx, cy), ch, font=font, fill=fill, anchor="l" + ("m" if anchor[1] == "m" else anchor[1]))
                cx += wch + tracking
    elif "\n" in text:
        draw.multiline_text((x, y), text, font=font, fill=fill, anchor=anchor, spacing=spacing, align=align)
    else:
        draw.text((x, y), text, font=font, fill=fill, anchor=anchor)
    arr = np.asarray(image, dtype=np.float64) / 255.0
    rgb = arr[..., :3]
    alpha = arr[..., 3] * _opacity(spec)
    return rgb, alpha, str(spec.get("blend", "normal"))


def _layer_blur(spec, ctx):
    # Special layer: filters the canvas accumulated so far.
    raise NotImplementedError("blur layers are handled in render_gvl as a post-like operation")


def _transform_rgba(src, alpha, coeffs, width, height):
    """Apply a dest->source affine to a straight-alpha float layer."""
    arr = np.dstack([np.clip(src, 0, 1), np.clip(alpha, 0, 1)])
    im = Image.fromarray((np.clip(arr, 0, 1) * 255 + .5).astype(np.uint8), "RGBA")
    out = im.transform((width, height), Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BICUBIC, fillcolor=(0, 0, 0, 0))
    a = np.asarray(out, dtype=np.float64) / 255.0
    return a[..., :3].copy(), a[..., 3].copy()


def _hold_match(layer, target):
    return isinstance(layer, dict) and target in (str(layer.get('id', '')), str(layer.get('name', '')))


def _hold_contains(layers, target):
    for l in layers or []:
        if not isinstance(l, dict): continue
        if _hold_match(l, target): return True
        if isinstance(l.get('layers'), list) and _hold_contains(l['layers'], target): return True
    return False


def _hold_mark(o, status, reason=None, pixels=0, fallback=True):
    o['status'] = status; o['reason'] = reason; o['pixels'] = int(pixels)
    o['fallback'] = bool(fallback); o['_done'] = True


def _hold_support_ok(o, target_alpha):
    contacts = o.get('contacts') or []; radii = o.get('radii') or []
    if target_alpha is None or not contacts: return False
    H, W = target_alpha.shape[:2]
    for i, hand in enumerate(contacts):
        rad = int(max(1, round(float(radii[i]) if i < len(radii) else 2.0)))
        ok = False
        for x, y in hand:
            xi = int(round(x)); yi = int(round(y))
            x0 = max(0, xi - rad); x1 = min(W, xi + rad + 1); y0 = max(0, yi - rad); y1 = min(H, yi + rad + 1)
            if x0 < x1 and y0 < y1 and float(target_alpha[y0:y1, x0:x1].max()) >= .15:
                ok = True; break
        if not ok: return False
    return True


def _claim_top_hold(ctx, layers, ci, layer_spec, frame_ovs):
    new = []
    for o in getattr(ctx, '_hold_overlays', []):
        if o.get('_claimed'): continue
        o['_claimed'] = True; new.append(o)
        propagated = bool(o.get('_pass_up')); o['_pass_up'] = False
        target = str(o.get('after', '') or '')
        later = [j for j in range(ci + 1, len(layers)) if _hold_match(layers[j], target)]
        if len(later) == 1:
            o['_after_index'] = later[0]; o['status'] = 'pending'; o['fallback'] = False; o['pixels'] = 0
        else:
            earlier = [j for j in range(0, ci + 1) if _hold_match(layers[j], target)]
            if len(later) > 1: reason = 'target_ambiguous'
            elif earlier: reason = 'target_before_figure'
            elif _hold_contains(layers, target) or _hold_contains(ctx.spec.get('layers', []), target): reason = 'target_out_of_scope'
            else: reason = 'target_missing'
            _hold_mark(o, 'rejected', reason, 0, True)
        if not propagated and isinstance(layer_spec, dict) and 'mask' in layer_spec and o.get('alpha') is not None:
            try: o['alpha'] = o['alpha'] * _mask_value(layer_spec['mask'], ctx)
            except Exception: o['alpha'] = None; _hold_mark(o, 'rejected', 'mask_error', 0, True)
    frame_ovs.extend(new)
    return new


def _apply_top_hold(ctx, frame_ovs, ti, target_alpha, dst):
    for o in frame_ovs:
        if o.get('_done') or o.get('_after_index') != ti: continue
        if o.get('alpha') is None or float(o['alpha'].max()) <= 1e-6:
            _hold_mark(o, 'rejected', 'overlay_empty', 0, True); continue
        if not _hold_support_ok(o, target_alpha):
            _hold_mark(o, 'rejected', 'support_not_visible', 0, True); continue
        px = int((o['alpha'] > .05).sum())
        dst = _blend(dst, o['src'], o['alpha'], o.get('blend', 'normal'))
        _hold_mark(o, 'applied', None, px, False)
    return dst


def _claim_group_hold(ctx, layers, ci, layer_spec, frame_ovs, prop_ovs):
    new = []
    for o in getattr(ctx, '_hold_overlays', []):
        if o.get('_claimed') or o.get('_group_seen'): continue
        o['_group_seen'] = True; new.append(o)
        target = str(o.get('after', '') or '')
        later = [j for j in range(ci + 1, len(layers)) if _hold_match(layers[j], target)]
        earlier = [j for j in range(0, ci + 1) if _hold_match(layers[j], target)]
        if len(later) == 1:
            o['_claimed'] = True; o['_after_index'] = later[0]; o['status'] = 'pending'; o['fallback'] = False; o['pixels'] = 0
            frame_ovs.append(o)
        elif len(later) > 1:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'target_ambiguous', 0, True)
        elif earlier:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'target_before_figure', 0, True)
        else:
            o['_pass_up'] = True; prop_ovs.append(o)
        if isinstance(layer_spec, dict) and 'mask' in layer_spec and o.get('alpha') is not None:
            try: o['alpha'] = o['alpha'] * _mask_value(layer_spec['mask'], ctx)
            except Exception:
                o['alpha'] = None; o['_claimed'] = True; _hold_mark(o, 'rejected', 'mask_error', 0, True)
    return new


def _apply_group_hold(ctx, frame_ovs, ti, target_alpha, prem, alpha, group_visible):
    for o in frame_ovs:
        if o.get('_done') or o.get('_after_index') != ti: continue
        if not group_visible:
            _hold_mark(o, 'rejected', 'container_invisible', 0, True); continue
        if o.get('alpha') is None or float(o['alpha'].max()) <= 1e-6:
            _hold_mark(o, 'rejected', 'overlay_empty', 0, True); continue
        if not _hold_support_ok(o, target_alpha):
            _hold_mark(o, 'rejected', 'support_not_visible', 0, True); continue
        if o.get('blend', 'normal') != 'normal':
            _hold_mark(o, 'rejected', 'unsupported_blend', 0, True); continue
        a = np.clip(o['alpha'], 0, 1); src = o['src']; px = int((a > .05).sum())
        prem = src * a[..., None] + prem * (1.0 - a[..., None]); alpha = a + alpha * (1.0 - a)
        _hold_mark(o, 'applied', None, px, False)
    return prem, alpha


def _xf_hold_pts(o, mat, recenter):
    if mat is None and recenter is None: return
    def xf(pt, M):
        x, y = pt; a, b, c, d, e, f = M
        return (a * x + b * y + c, d * x + e * y + f)
    if mat is not None:
        o['contacts'] = [[xf(pt, mat) for pt in hand] for hand in (o.get('contacts') or [])]
    if recenter is not None:
        o['contacts'] = [[xf(pt, recenter) for pt in hand] for hand in (o.get('contacts') or [])]


def _propagate_group_hold(ctx, spec, prop_ovs, frame_ovs, mat, recenter, scale, group_visible, w, h):
    for o in frame_ovs:
        if o.get('status') == 'pending' and not o.get('_done'):
            _hold_mark(o, 'rejected', 'target_not_rendered', 0, True)
    for o in prop_ovs:
        if o.get('_claimed'): continue
        if not group_visible:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'container_invisible', 0, True); continue
        if o.get('alpha') is None or o.get('src') is None:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'overlay_empty', 0, True); continue
        src = o['src']; a = o['alpha']
        if mat is not None:
            src, a = _transform_rgba(src, a, mat, w, h)
            _xf_hold_pts(o, mat, None)
            o['radii'] = [float(r) * float(scale) for r in (o.get('radii') or [])]
        if recenter is not None:
            src, a = _transform_rgba(src, a, recenter, w, h)
            _xf_hold_pts(o, None, recenter)
        a = np.clip(a * _opacity(spec), 0, 1)
        try:
            if 'mask' in spec: a = a * _mask_value(spec['mask'], ctx)
            if 'clip' in spec: a = a * _mask_value(spec['clip'], ctx)
        except Exception:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'mask_error', 0, True); continue
        if float(a.max()) <= 1e-6:
            o['_claimed'] = True; _hold_mark(o, 'rejected', 'container_invisible', 0, True); continue
        o['src'] = src; o['alpha'] = a; o['status'] = 'pending'; o['_claimed'] = False


def _layer_group(spec, ctx):
    """A composable object group. Child layers are rendered on transparency,
    then the whole group can be uniformly positioned/scaled by `target`:
      width: fraction of canvas width (of the unrotated group bounding box)
      center: [u,v] canvas fraction; rotation: degrees; skew: horizontal shear degrees.
    These are absolute values (set once by directives).  Optional groundShadow
    draws an elliptical soft contact shadow behind the transformed group."""
    children = spec.get("layers")
    if not isinstance(children, list) or len(children) == 0:
        raise GvlError("group layer needs a non-empty layers array")
    h, w = ctx.height, ctx.width
    prem = np.zeros((h, w, 3), dtype=np.float64); alpha = np.zeros((h, w), dtype=np.float64)
    _child_alphas = [] if getattr(ctx, '_capture_parts', False) else None
    _child_parts = [] if getattr(ctx, '_capture_parts', False) else None
    frame_ovs = []; prop_ovs = []
    group_visible = float(spec.get('opacity', 1.0) or 0.0) > 1e-9
    _frames = getattr(ctx, '_hold_frames', None)
    if _frames is None: _frames = []; ctx._hold_frames = _frames
    for ci, ch in enumerate(children):
        if not isinstance(ch, dict): raise GvlError(f"group child #{ci} must be an object")
        if not _maybe_visible(ch): continue
        ct = ch.get("type")
        if ct == "group": raise GvlError("nested group layers are not supported (flat one level only)")
        if ct == "blur":
            im = Image.fromarray((clamp01(prem) * 255).astype(np.uint8), "RGB").filter(ImageFilter.GaussianBlur(float(ch.get("radius", 4.0)) * (ctx.width / max(1, ctx.logical_width))))
            prem = np.asarray(im, dtype=np.float64) / 255.0
            im2 = Image.fromarray((clamp01(alpha) * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(float(ch.get("radius", 4.0)) * (ctx.width / max(1, ctx.logical_width))))
            alpha = np.asarray(im2, dtype=np.float64) / 255.0
            continue
        handler = LAYER_HANDLERS.get(ct)
        if handler is None: raise GvlError(f"group child #{ci}: unknown layer type {ct!r}")
        _frames.append({'layers': children, 'index': ci, 'layer': ch})
        _num_before = len(ctx.part_masks) if _child_parts is not None else 0
        src, a, blend = handler(ch, ctx)
        if "mask" in ch: a = a * _mask_value(ch["mask"], ctx)
        src, a = _finite_layer(src, a)
        _remember_layer_alpha(ctx, ch, a)
        _child_name = str(ch.get('id') or ch.get('name') or f'child-{ci}')
        if _child_alphas is not None:
            _child_alphas.append((_child_name, np.clip(a,0,1).copy()))
            if len(ctx.part_masks) > _num_before:
                _rec = ctx.part_masks.pop()
                _pm = {k: (v * _mask_value(ch['mask'], ctx) if 'mask' in ch else v) for k,v in (_rec.get('parts') or {}).items()}
                _child_parts.append((_child_name, _pm))
        if blend == "normal":
            prem = src * a[..., None] + prem * (1.0 - a[..., None])
        else:
            prem = _blend(prem, src, a, blend)
        alpha = a + alpha * (1.0 - a)
        _claim_group_hold(ctx, children, ci, ch, frame_ovs, prop_ovs)
        prem, alpha = _apply_group_hold(ctx, frame_ovs, ci, a, prem, alpha, group_visible)
        _frames.pop()
    if float(alpha.max()) <= 1e-6:
        _propagate_group_hold(ctx, spec, prop_ovs, frame_ovs, None, None, 1.0, False, w, h)
        return np.zeros((h, w, 3)), np.zeros((h, w)), "normal"
    src = prem / np.maximum(alpha[..., None], 1e-6)

    target = spec.get("target")
    _recenter = None
    _prop_mat = None; _prop_scale = 1.0; _prop_recenter = None
    if isinstance(target, dict):
        ys, xs = np.where(alpha > .01)
        if len(xs) == 0:
            _propagate_group_hold(ctx, spec, prop_ovs, frame_ovs, None, None, 1.0, False, w, h)
            return np.zeros((h, w, 3)), np.zeros((h, w)), str(spec.get("blend", "normal"))
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
        bw, bh = x1 - x0, y1 - y0
        cx0, cy0 = x0 + bw / 2.0, y0 + bh / 2.0
        tw = target.get("width")
        th = target.get("height")
        scale = float(target.get("scale", 1.0) or 1.0)
        if tw is not None: scale = float(tw) * w / max(1.0, bw)
        elif th is not None: scale = float(th) * h / max(1.0, bh)
        center = target.get("center") or [cx0 / w, cy0 / h]
        tx, ty = float(center[0]) * w, float(center[1]) * h
        theta = math.radians(float(target.get("rotation", target.get("rotate", 0.0)) or 0.0))
        phi = math.radians(float(target.get("skew", 0.0) or 0.0))
        c, sn, tn = math.cos(theta), math.sin(theta), math.tan(phi)
        a0 = c / scale; b0 = (sn - c * tn) / scale
        d0 = -sn / scale; e0 = (c + sn * tn) / scale
        c0 = cx0 - a0 * tx - b0 * ty; f0 = cy0 - d0 * tx - e0 * ty
        _prop_mat = (a0, b0, c0, d0, e0, f0)
        _prop_scale = 1.0 / math.sqrt(max(1e-9, abs(a0 * e0 - b0 * d0)))
        src, alpha = _transform_rgba(prem / np.maximum(alpha[..., None], 1e-6), alpha, (a0, b0, c0, d0, e0, f0), w, h)
        # correct any bounding-box-centre drift after rotation (exact object centre).
        # If the silhouette touches the frame, do NOT recenter on the clipped
        # pixels: that would shrink the object further into a corner.
        ys, xs = np.where(alpha > .01)
        if len(xs) and xs.min() > 0 and xs.max() < w - 1 and ys.min() > 0 and ys.max() < h - 1:
            acx = (xs.min() + xs.max() + 1) / 2.0; acy = (ys.min() + ys.max() + 1) / 2.0
            dx, dy = tx - acx, ty - acy
            if abs(dx) > .25 or abs(dy) > .25:
                _recenter = (1, 0, -dx, 0, 1, -dy)
                _prop_recenter = _recenter
                src, alpha = _transform_rgba(src, alpha, _recenter, w, h)

    if getattr(ctx, '_capture_parts', False) and _child_alphas is not None:
        _zero = np.zeros((h, w, 3), dtype=np.float64)
        def _xf(_al):
            if isinstance(target, dict):
                _al = _transform_rgba(_zero, _al, (a0, b0, c0, d0, e0, f0), w, h)[1]
                if _recenter is not None: _al = _transform_rgba(_zero, _al, _recenter, w, h)[1]
            return np.clip(_al, 0, 1)
        _parts = {}
        for _nm, _a0 in _child_alphas:
            _parts[_nm] = _xf(_a0)
        _children_parts = []
        for _cn, _pm in (_child_parts or []):
            _ct = {}
            for _pn, _pv in _pm.items(): _ct[_pn] = _xf(_pv)
            _children_parts.append({'name': _cn, 'parts': _ct})
            for _pn, _pv in _ct.items(): _parts[_pn] = _pv
        ctx.part_masks.append({'kind': 'group', 'name': str(spec.get('name') or spec.get('id') or 'group'), 'parts': _parts, 'children': _children_parts})
    # optional soft contact shadow behind the transformed group
    gs = spec.get("groundShadow")
    if gs:
        cfg = gs if isinstance(gs, dict) else {}
        ys, xs = np.where(alpha > .05)
        if len(xs):
            ytop = float(ys.min()); ybottom = float(ys.max()); xl = float(xs.min()); xr = float(xs.max())
            # Contact footprint from the *lowest* silhouette band, not the whole
            # group bbox: arms, wings or a wide hat must not centre a giant ellipse.
            hgt = max(1.0, ybottom - ytop + 1.0)
            band_h = max(2.0, min(ctx.height * .055, hgt * .22))
            b0 = max(0, int(ybottom - band_h + 1)); b1 = min(ctx.height, int(ybottom) + 1)
            bxs = np.where((alpha[b0:b1] > .08).any(axis=0))[0] if b1 > b0 else xs
            if len(bxs):
                bx0 = float(bxs.min()); bx1 = float(bxs.max()); span = (bx1 - bx0 + 1.0)
            else:
                bx0, bx1, span = xl, xr, (xr - xl + 1.0)
            sxc = (bx0 + bx1) / 2.0
            off = max(0.0, min(float(cfg.get("offsetY", .012)), .05))
            syc = ybottom + ctx.height * off
            rx = max(2.0, min(span * float(cfg.get("widthScale", .62)), ctx.width * .34))
            ry = max(1.5, min(ctx.height * float(cfg.get("height", .024)), ctx.height * .06))
            yy, xx = np.mgrid[0:h, 0:w]
            dsh = np.sqrt(((xx - sxc) / rx) ** 2 + ((yy - syc) / ry) ** 2)
            sh = np.clip((1.04 - dsh) / .30, 0, 1) ** 1.3 * float(cfg.get("opacity", .28))
            scol = parse_color(cfg.get("color", "#000000"), ctx.palette)
            keep = (1.0 - alpha)
            # reconstruct current (transformed) premultiplied colour
            prem = src * alpha[..., None]
            prem = prem + scol[None, None, :] * (sh * keep)[..., None]
            alpha = alpha + sh * keep
            src = np.where(alpha[..., None] > 1e-6, prem / np.maximum(alpha[..., None], 1e-6), 0.0)
    if isinstance(target, dict):
        src = _apply_group_priority(src, alpha, target.get('priority'))
    _propagate_group_hold(ctx, spec, prop_ovs, frame_ovs, _prop_mat, _prop_recenter, _prop_scale, group_visible, w, h)
    return np.clip(src, 0, 1), alpha * _opacity(spec), str(spec.get("blend", "normal"))


from .figure import render_figure_layer  # Round10 local rig (no Blender dependency)

LAYER_HANDLERS = {
    "gradient": _layer_gradient,
    "radial": _layer_gradient,
    "solid": _layer_solid,
    "field": _layer_field,
    "sdf": _layer_sdf,
    "stars": _layer_stars,
    "path": _layer_path,
    "text": _layer_text,
    "raycast3d": layer_raycast3d,
    "group": _layer_group,
    "figure": render_figure_layer,
}


def _post_layer(dst, spec, ctx):
    """Apply a post effect to a float sRGB image in place and return it."""
    kind = spec.get("type")
    if kind == "vignette":
        strength = float(spec.get("strength", 0.35))
        power = float(spec.get("power", 2.0))
        dx = (ctx.u - 0.5) * 2.0
        dy = (ctx.v - 0.5) * 2.0
        dist = np.clip(np.sqrt(dx * dx + dy * dy) / math.sqrt(2.0), 0.0, 1.0)
        factor = 1.0 - strength * np.power(dist, power)
        if spec.get("color") is not None:
            tint = parse_color(spec["color"], ctx.palette)
            dark = dst * (0.0 if spec.get("black", True) else tint)
        else:
            dark = 0.0
        dst = dst * factor[..., None] + (1.0 - factor[..., None]) * (dark if not isinstance(dark, np.ndarray) else dark)
        return dst
    if kind == "saturation":
        amount = float(spec.get("amount", 1.0))
        lum = luminance(dst)[..., None]
        dst = lum + (dst - lum) * amount
        return clamp01(dst)
    if kind == "contrast":
        amount = float(spec.get("amount", 1.0))
        pivot = float(spec.get("pivot", 0.5))
        dst = (dst - pivot) * amount + pivot
        return clamp01(dst)
    if kind == "grain":
        amount = float(spec.get("amount", 0.015))
        rng = np.random.default_rng(ctx.seed + int(spec.get("seed", 0)))
        noise = rng.normal(0.0, 1.0, (ctx.height, ctx.width, 1 if spec.get("mono", True) else 3))
        return clamp01(dst + noise * amount)
    if kind == "bloom":
        strength = float(spec.get("strength", 0.18))
        threshold = float(spec.get("threshold", 0.72))
        radius = float(spec.get("radius", 16.0))
        bright = np.clip(dst - threshold, 0.0, None)
        im = Image.fromarray((clamp01(bright) * 255).astype(np.uint8), "RGB").filter(ImageFilter.GaussianBlur(radius))
        glow = np.asarray(im, dtype=np.float64) / 255.0
        return clamp01(dst + glow * strength)
    if kind == "tint":
        colour = parse_color(spec["color"], ctx.palette)
        amount = float(spec.get("amount", 0.1))
        return clamp01(mix(dst, dst * colour[None, None, :], amount))
    raise GvlError(f"unknown post effect: {kind!r}")


def _quantize(dst, ctx, dither=0.0):
    if dither <= 0:
        return (clamp01(dst) * 255.0 + 0.5).astype(np.uint8)
    rng = np.random.default_rng(ctx.seed + 9187)
    noise = rng.random((ctx.height, ctx.width, 3)) - 0.5
    # `dither` is in 8-bit levels (0.6 means +-0.3 of one code value), not a
    # percentage of full scale. Keep the quantization/hash deterministic.
    return np.clip((clamp01(dst) * 255.0 + 0.5 + noise * float(dither)), 0, 255).astype(np.uint8)


def render_gvl(spec, out_path=None, *, seed=None, dither=None, return_group_alpha=False, return_part_masks=False, return_layer_alpha=False, part_names=None, return_layer_visibility=False):
    """Render a GVL spec dict. Returns (uint8 array, stats dict).
    With return_group_alpha=True stats["_group_alpha"] holds the true post-mask/
    post-transform alpha arrays (not RGB/background/style/shadow)."""
    if not isinstance(spec, dict):
        raise GvlError("GVL top level must be an object")
    version = str(spec.get("gvl", "1.0"))
    if not version.startswith("1."):
        raise GvlError(f"unsupported GVL version: {version!r}")
    canvas = spec.get("canvas", {})
    width = int(canvas.get("width", 960))
    height = int(canvas.get("height", 540))
    if width <= 0 or height <= 0 or width > 4096 or height > 4096:
        raise GvlError("canvas width/height must be 1..4096")
    ss = int(canvas.get("supersample", 1))
    if ss not in (1, 2):
        raise GvlError("supersample must be 1 or 2")
    rw, rh = width * ss, height * ss
    chosen_seed = int(spec.get("seed", 0) if seed is None else seed)
    if isinstance(spec.get("landscape"), dict):
        # Dedicated parametric shanshui generator. It builds its own ink
        # washes, mist, cliffs and pines; it is not a filter over a generic scene.
        if spec.get('landscape', {}).get('algo') == 'theory-v2':
            from .landscape_theory import render_theory_landscape
            lw, lh = (width * ss, height * ss) if ss > 1 else (width, height)
            arr = render_theory_landscape(spec, lw, lh, chosen_seed)
        else:
            from .landscape import render_landscape
            lw, lh = (width * ss, height * ss) if ss > 1 else (width, height)
            arr = render_landscape(spec, lw, lh, chosen_seed)
        if ss > 1:
            arr = np.asarray(Image.fromarray(arr, "RGB").resize((width, height), Image.Resampling.LANCZOS))
        out_image = Image.fromarray(arr, "RGB")
        if out_path is not None:
            out_path = Path(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_image.save(out_path, "PNG")
        return np.asarray(out_image), {
            "gvl": version, "width": width, "height": height, "design_width": width,
            "design_height": height, "supersample": ss, "seed": chosen_seed,
            "layers": 1, "layer_ids": ["landscape"], "post": 0,
            "bytes": len(out_image.tobytes()), "output": str(out_path) if out_path is not None else None,
        }
    ctx = RenderContext(spec, rw, rh, chosen_seed, width, height)
    ctx._capture_parts = bool(return_part_masks)
    ctx._part_filter = set(str(x) for x in part_names) if part_names else None
    ctx.part_masks = []
    layer_alphas = []
    background = parse_color(canvas.get("background", "#000000"), ctx.palette)
    dst = np.broadcast_to(background, (rh, rw, 3)).copy()
    layer_count = 0
    layer_ids = []
    group_vis = []
    mask_vis = []
    layer_vis = [] if return_layer_visibility else None
    top_layers = spec.get("layers", [])
    top_ovs = []
    ctx._hold_frames = []
    for index, layer in enumerate(spec.get("layers", [])):
        if not isinstance(layer, dict):
            raise GvlError(f"layer #{index} must be an object")
        if not _maybe_visible(layer):
            continue
        layer_type = layer.get("type")
        if layer_type == "blur":
            im = Image.fromarray((clamp01(dst) * 255).astype(np.uint8), "RGB").filter(
                ImageFilter.GaussianBlur(float(layer.get("radius", 4.0)) * ss))
            dst = np.asarray(im, dtype=np.float64) / 255.0
            layer_count += 1
            layer_ids.append(str(layer.get("id", f"layer-{index}")))
            continue
        handler = LAYER_HANDLERS.get(layer_type)
        if handler is None:
            raise GvlError(f"unknown layer type at #{index}: {layer_type!r}")
        ctx._hold_frames = [{'layers': top_layers, 'index': index, 'layer': layer}]
        try:
            src, alpha, blend = handler(layer, ctx)
        except GvlError as exc:
            raise GvlError(f"layer #{index} (id={layer.get('id', f'layer-{index}')}, type={layer_type}): {exc}") from exc
        except Exception as exc:  # noqa: BLE001 - surface a helpful layer error
            raise GvlError(f"layer #{index} (id={layer.get('id', f'layer-{index}')}, type={layer_type}) failed: {exc}") from exc
        if "mask" in layer:
            try:
                alpha = alpha * _mask_value(layer["mask"], ctx)
            except Exception as exc:  # noqa: BLE001
                raise GvlError(f"layer #{index} (id={layer.get('id', f'layer-{index}')}) mask failed: {exc}") from exc
        if layer_type == "group" and "clip" in layer:
            try:
                alpha = alpha * _mask_value(layer["clip"], ctx)
            except Exception as exc:  # noqa: BLE001
                raise GvlError(f"layer #{index} (id={layer.get('id', f'layer-{index}')}) clip failed: {exc}") from exc
        if layer_type == 'group' and getattr(ctx, '_capture_parts', False) and ctx.part_masks:
            _prec = ctx.part_masks[-1]
            if isinstance(_prec, dict) and _prec.get('kind') == 'group':
                _parts = _prec.get('parts') or {}
                if 'mask' in layer:
                    _mm = _mask_value(layer['mask'], ctx); _prec['parts'] = {k: v * _mm for k, v in _parts.items()}
                    for _ch in _prec.get('children', []): _ch['parts'] = {k: v * _mm for k, v in (_ch.get('parts') or {}).items()}
                if 'clip' in layer:
                    _cm = _mask_value(layer['clip'], ctx); _prec['parts'] = {k: v * _cm for k, v in (_prec.get('parts') or {}).items()}
                    for _ch in _prec.get('children', []): _ch['parts'] = {k: v * _cm for k, v in (_ch.get('parts') or {}).items()}
        _remember_layer_alpha(ctx, layer, alpha)
        _claim_top_hold(ctx, top_layers, index, layer, top_ovs)
        # Visibility bookkeeping for object groups (exposed, not just a mask flag).
        for gv in group_vis:
            gv["remain"] = gv["remain"] * (1.0 - np.clip(alpha, 0.0, 1.0))
        for mv in mask_vis:
            mv["remain"] = mv["remain"] * (1.0 - np.clip(alpha, 0.0, 1.0))
        if layer_vis is not None:
            _a = np.clip(alpha, 0.0, 1.0)
            for _lv in layer_vis: _lv["remain"] = _lv["remain"] * (1.0 - _a)
            _tg = layer.get("target") if isinstance(layer.get("target"), dict) else {}
            layer_vis.append({"index": index, "name": str(layer.get("name") or layer.get("id") or f"layer-{index}"),
                              "type": layer_type, "priority": _tg.get("priority") or layer.get("priority"),
                              "initial": _a.copy(), "remain": _a.copy()})
        if layer_type == "group":
            gname = str(layer.get("name") or layer.get("id") or f"group-{index}")
            tgt = layer.get("target") if isinstance(layer.get("target"), dict) else {}
            group_vis.append({"name": gname, "initial": np.clip(alpha, 0.0, 1.0).copy(), "remain": np.clip(alpha, 0.0, 1.0).copy(),
                              "priority": tgt.get("priority"), "clip": bool(layer.get("clip"))})
        elif ("mask" in layer or "clip" in layer):
            mname = str(layer.get("id") or f"masked-{index}")
            mask_vis.append({"name": mname, "initial": np.clip(alpha, 0.0, 1.0).copy(), "remain": np.clip(alpha, 0.0, 1.0).copy(),
                             "expectVisible": layer.get("expectVisible", layer.get("mustShow", True)) is not False,
                             "allowOccluded": layer.get("allowOccluded") is True})
        if return_layer_alpha:
            layer_alphas.append(np.clip(alpha,0.0,1.0).copy())
        dst = _blend(dst, src, alpha, blend)
        layer_count += 1
        layer_ids.append(str(layer.get("id", f"layer-{index}")))
        dst = _apply_top_hold(ctx, top_ovs, index, alpha, dst)
    for _ov in getattr(ctx, '_hold_overlays', []):
        if _ov.get('status') == 'pending' and not _ov.get('_done'):
            _hold_mark(_ov, 'rejected', 'target_not_rendered', 0, True)

    post = spec.get("post", [])
    if isinstance(post, dict):
        post = [post]
    for post_index, step in enumerate(post):
        try:
            dst = _post_layer(dst, step, ctx)
        except Exception as exc:  # noqa: BLE001
            raise GvlError(f"post[{post_index}] ({step.get('type') if isinstance(step, dict) else '?'}): {exc}") from exc
    art_report = None
    if isinstance(spec.get("art"), dict):
        from .art_theory import apply_art_direction
        dst = apply_art_direction(dst, spec["art"])
        art_report = {"applied": True, "keys": sorted(k for k in spec["art"] if k in ("light", "ambient", "haze", "focus"))}
    image = Image.fromarray(_quantize(dst, ctx, float(spec.get("dither", 0.0) if dither is None else dither)), "RGB")
    if ss > 1:
        image = image.resize((width, height), Image.Resampling.LANCZOS)

    composition_report = None
    comp = spec.get("composition")
    if isinstance(comp, dict):
        qm = float(comp.get("quietMargin", 0) or 0)
        if .002 < qm < .25:
            # Prompt-triggered composition rule: shrink the whole planned scene
            # into a quiet paper margin BEFORE style/craft. This changes spatial
            # framing and shape scale, not just a colour filter.
            iw = max(1, int(round(width * (1 - 2 * qm)))); ih = max(1, int(round(height * (1 - 2 * qm))))
            scaled = image.resize((iw, ih), Image.Resampling.LANCZOS)
            plate = Image.new("RGB", (width, height), tuple(int(round(float(v) * 255.0)) for v in background[:3]))
            plate.paste(scaled, ((width - iw) // 2, (height - ih) // 2))
            image = plate
            composition_report = {"quietMargin": qm, "inner": [iw, ih]}

    craft_report = None
    if spec.get("learnedCraft") is True:
        # Opt-in reusable craft pass (selected from paired exercises). New LLM
        # plans carry this flag; hand-written/old GVLs are untouched.
        from .craft import apply_craft
        crafted, craft_report = apply_craft(np.asarray(image, dtype=np.uint8), use_learned_tone=spec.get("learnedTone") is True)
        craft_report["learnedTone"] = bool(spec.get("learnedTone") is True and any(a.get("learnedTone") for a in craft_report.get("actions", [])))
        image = Image.fromarray(crafted, "RGB")

    # Optional aspect-safe output box. The GVL canvas remains the design
    # coordinate system; `fit` only places the finished design into a target
    # frame, uniformly scaled and letterboxed -- never stretched or cropped.
    out_w, out_h = width, height
    fit = spec.get("fit")
    if fit is not None:
        if not isinstance(fit, dict):
            raise GvlError("fit must be an object")
        mode = fit.get("mode", "contain")
        if mode != "contain":
            raise GvlError(f"unsupported fit mode: {mode!r}")
        out_w = int(fit.get("width", width)); out_h = int(fit.get("height", height))
        if out_w <= 0 or out_h <= 0 or out_w > 4096 or out_h > 4096:
            raise GvlError("fit width/height must be 1..4096")
        if (out_w, out_h) != (width, height):
            scale = min(out_w / width, out_h / height)
            cw = max(1, int(round(width * scale))); ch = max(1, int(round(height * scale)))
            scaled = image.resize((cw, ch), Image.Resampling.LANCZOS)
            fill = parse_color(fit.get("background", canvas.get("background", "#000000")), ctx.palette)
            plate = Image.new("RGB", (out_w, out_h), tuple(int(round(float(v) * 255.0)) for v in fill))
            plate.paste(scaled, ((out_w - cw) // 2, (out_h - ch) // 2))
            image = plate

    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(out_path, "PNG")
    stats = {
        "gvl": version,
        "width": out_w,
        "height": out_h,
        "design_width": width,
        "design_height": height,
        "supersample": ss,
        "seed": chosen_seed,
        "layers": layer_count,
        "layer_ids": layer_ids,
        "post": len(post),
        "bytes": len(image.tobytes()),
        "output": str(out_path) if out_path is not None else None,
    }
    if craft_report is not None:
        stats["craft"] = craft_report
    if composition_report is not None:
        stats["composition"] = composition_report
    if group_vis:
        gs = []
        for gv in group_vis:
            ini = gv["initial"] > .05; rem = gv["remain"] > .05
            iarea = int(ini.sum()); varea = int(rem.sum())
            ys, xs = np.where(ini)
            if iarea == 0: bbox = None; border = False
            else:
                x0, x1, y0, y1 = int(xs.min()), int(xs.max())+1, int(ys.min()), int(ys.max())+1
                bbox = [round(x0 / rw, 4), round(y0 / rh, 4), round(x1 / rw, 4), round(y1 / rh, 4)]
                border = bool(x0 <= 0 or y0 <= 0 or x1 >= rw or y1 >= rh)
            gs.append({"name": gv["name"], "priority": gv.get("priority"), "initial_pixels": iarea,
                       "visible_pixels": varea, "visible_ratio": round(varea / max(1, iarea), 4),
                       "bbox": bbox, "touches_border": border, "has_clip": gv.get("clip")})
        stats["groups"] = gs
    if layer_vis is not None:
        lvs = []
        for lv in layer_vis:
            ini = lv["initial"] > .05; rem = lv["remain"] > .05
            iarea = int(ini.sum()); varea = int(rem.sum())
            ys, xs = np.where(ini)
            if iarea == 0: bbox = None; border = False
            else:
                x0, x1, y0, y1 = int(xs.min()), int(xs.max())+1, int(ys.min()), int(ys.max())+1
                bbox = [round(x0 / rw, 4), round(y0 / rh, 4), round(x1 / rw, 4), round(y1 / rh, 4)]
                border = bool(x0 <= 0 or y0 <= 0 or x1 >= rw or y1 >= rh)
            lvs.append({"index": lv["index"], "name": lv["name"], "type": lv["type"], "priority": lv["priority"],
                        "initial_pixels": iarea, "visible_pixels": varea, "visible_ratio": round(varea / max(1, iarea), 4),
                        "bbox": bbox, "touches_border": border})
        stats["layer_visibility"] = lvs
    if getattr(ctx, 'blender_used', None): stats['blender_used'] = ctx.blender_used
    if getattr(ctx, 'blender_failures', None): stats['blender_failures'] = ctx.blender_failures
    if getattr(ctx, 'figure_backends', None): stats['figure_backends'] = ctx.figure_backends
    if getattr(ctx, '_hold_overlays', None):
        stats['hold_overlays'] = [{'figure': o.get('figure'), 'after': o.get('after'),
                                    'status': o.get('status', 'rejected'), 'reason': o.get('reason'),
                                    'fallback': bool(o.get('fallback', True)), 'pixels': int(o.get('pixels', 0)),
                                    'alpha_max': round(float(np.max(o['alpha'])), 4) if o.get('status') == 'applied' and o.get('alpha') is not None else 0.0,
                                    **({'fit': o['fit']} if o.get('fit') else {}),
                                    **({'force': o['force']} if o.get('force') else {})}
                                   for o in ctx._hold_overlays]
    if return_group_alpha:
        stats['_group_alpha'] = [gv['initial'] for gv in group_vis]
    if art_report is not None:
        stats["art"] = art_report
    if ctx.figure_reports:
        stats["figures"] = ctx.figure_reports
    if return_part_masks:
        stats['_part_masks'] = ctx.part_masks
    if return_layer_alpha:
        stats['_layer_alpha'] = layer_alphas
    if mask_vis:
        ml = []
        for mv in mask_vis:
            ini = mv["initial"] > .05; rem = mv["remain"] > .05
            iarea = int(ini.sum()); varea = int(rem.sum())
            ml.append({"name": mv["name"], "initial_pixels": iarea, "visible_pixels": varea,
                       "visible_ratio": round(varea / max(1, iarea), 4),
                       "expected_visible": bool(mv.get("expectVisible")), "allow_occluded": bool(mv.get("allowOccluded"))})
        stats["masked_layers"] = ml
    return np.asarray(image), stats


def validate_gvl(spec, *, max_side=96, seed=None):
    """Compile/run every expression at a small probe canvas without saving.

    Returns compact stats, or raises GvlError with a layer id/index/expression
    context. The probe preserves aspect ratio but changes W/H and absolute
    pixel coordinates, so it diagnoses structure/syntax, not visual fidelity.
    """
    if not isinstance(spec, dict):
        raise GvlError("GVL top level must be an object")
    probe = copy.deepcopy(spec)
    canvas = probe.get("canvas", {})
    if not isinstance(canvas, dict):
        raise GvlError("GVL canvas must be an object")
    ow = int(canvas.get("width", 960)); oh = int(canvas.get("height", 540))
    if ow <= 0 or oh <= 0:
        raise GvlError("canvas width/height must be positive before validation")
    scale = min(1.0, float(max_side) / max(ow, oh))
    canvas["width"] = max(8, int(round(ow * scale)))
    canvas["height"] = max(8, int(round(oh * scale)))
    canvas["supersample"] = 1
    probe.pop("fit", None)
    probe["dither"] = 0
    probe["__validationProbe"] = True
    _, stats = render_gvl(probe, seed=seed)
    return {
        "ok": True, "layers": stats["layers"], "layer_ids": stats["layer_ids"],
        "probe": [stats["width"], stats["height"]],
    }


def load_gvl(path):
    with open(path, "r", encoding="utf-8") as handle:
        spec = json.load(handle)
    if not isinstance(spec, dict):
        raise GvlError("GVL file must contain a JSON object")
    return spec


def _set_path(obj, path, value):
    """Apply 'a.b[2].c = JSON value' to a nested spec."""
    import re
    tokens = re.findall(r"[^.\[\]]+|\[\d+\]", path)
    target = obj
    for token in tokens[:-1]:
        if token.startswith("["):
            target = target[int(token[1:-1])]
        else:
            target = target[token]
    last = tokens[-1]
    if last.startswith("["):
        target[int(last[1:-1])] = value
    else:
        target[last] = value
    return obj


def apply_overrides(spec, overrides):
    result = copy.deepcopy(spec)
    for item in overrides or []:
        if "=" not in item:
            raise GvlError(f"--set expects path=value, got {item!r}")
        path, raw = item.split("=", 1)
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        _set_path(result, path.strip(), value)
    return result
