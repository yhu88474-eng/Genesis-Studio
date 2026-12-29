"""Small generic SDF ray marcher used by GVL's `raycast3d` layer.

This is an original from-scratch numpy implementation. It supports a pinhole
camera, a small set of analytic SDF primitives, flat/emissive metals and Blinn
specular shading, directional/point lights, hard shadows and a sky gradient.
It never imports or calls any external renderer or model.
"""

from __future__ import annotations

import math

import numpy as np

from .color import linear_to_srgb, parse_color, parse_stops, srgb_to_linear


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v)
    if n < 1e-15:
        raise ValueError("zero-length vector")
    return v / n


def _rot_matrix(rotation):
    """Return a rotation matrix for an Euler-degrees [rx, ry, rz] triple (x then y then z)."""
    rx, ry, rz = [math.radians(float(v)) for v in (rotation or [0, 0, 0])]
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return mz @ my @ mx


class RayScene:
    def __init__(self, spec, width, height, palette):
        self.width = width
        self.height = height
        self.palette = palette or {}
        self.spec = spec
        cam = spec.get("camera") or {}
        self.cam_pos = np.asarray(cam.get("position", [0, 1.5, 4.0]), dtype=np.float64)
        self.look_at = np.asarray(cam.get("look_at", [0, 1.0, 0]), dtype=np.float64)
        up = np.asarray(cam.get("up", [0, 1, 0]), dtype=np.float64)
        self.forward = _unit(self.look_at - self.cam_pos)
        # right-handed camera: right = forward × up; screen x then grows to the
        # viewer's right. (The first draft swapped these and mirrored all X.)
        self.right = _unit(np.cross(self.forward, up))
        self.up = _unit(np.cross(self.right, self.forward))
        self.fov = float(cam.get("fov_deg", 45.0))
        self.tan_y = math.tan(math.radians(self.fov) / 2.0)
        self.tan_x = self.tan_y * (width / height)
        self.tmin = float(spec.get("tmin", 0.02))
        self.tmax = float(spec.get("tmax", 100.0))
        self.max_steps = int(spec.get("max_steps", 96))
        self.eps = float(spec.get("epsilon", 0.002))
        self.step_factor = float(spec.get("step_factor", 0.9))
        self.shadows = spec.get("shadows", True) is not False
        self.ao_strength = float(spec.get("ao", 0.0))
        fog = spec.get("fog")
        self.fog = None
        self.fog_density = 0.0
        if fog:
            self.fog = srgb_to_linear(parse_color(fog.get("color", "#d8d2c4"), self.palette))
            self.fog_density = float(fog.get("density", 0.01))

        self.materials = {}
        for name, mat in (spec.get("materials") or {}).items():
            self.materials[name] = {
                "albedo": parse_color(mat.get("albedo", "#888888"), self.palette),
                "albedo_lin": srgb_to_linear(parse_color(mat.get("albedo", "#888888"), self.palette)),
                "roughness": float(mat.get("roughness", 0.5)),
                "metal": float(mat.get("metal", 0.0)),
                "emissive": float(mat.get("emissive", 0.0)),
                "transmission": float(mat.get("transmission", 0.0)),
            }
        if not self.materials:
            self.materials["default"] = {
                "albedo": parse_color("#888888", self.palette),
                "albedo_lin": srgb_to_linear(parse_color("#888888", self.palette)),
                "roughness": 0.5, "metal": 0.0, "emissive": 0.0,
            }

        self.objects = []
        for obj in spec.get("objects") or []:
            entry = dict(obj)
            entry["_rot"] = _rot_matrix(entry.get("rotation")) if entry.get("rotation") else None
            entry["_mat"] = self.materials.get(entry.get("material", "default"), self.materials.get("default"))
            if entry["_mat"] is None:
                raise ValueError(f"unknown material {entry.get('material')!r}")
            self.objects.append(entry)
        if not self.objects:
            raise ValueError("raycast3d needs at least one object")

        self.lights = []
        for light in spec.get("lights") or []:
            kind = light.get("type", "directional")
            colour = parse_color(light.get("color", "#ffffff"), self.palette)
            self.lights.append({
                "type": kind,
                "dir": _unit(light.get("direction", [0, 1, 0])) if kind == "directional" else None,
                "pos": np.asarray(light.get("position", [0, 5, 0]), dtype=np.float64) if kind == "point" else None,
                "colour": srgb_to_linear(colour),
                "intensity": float(light.get("intensity", 1.0)),
                "shadows": light.get("shadows", True) is not False,
            })

        self.sky = None
        if spec.get("sky") is not None:
            sky = spec["sky"]
            stops = parse_stops(sky.get("stops", [[-1, "#0b1020"], [1, "#6f8fbd"]]), self.palette)
            self.sky = (stops[0], srgb_to_linear(stops[1]))
            self.sky_glow = None
            if sky.get("glow"):
                glow = sky["glow"]
                self.sky_glow = (
                    _unit(glow.get("direction", [0, 1, 0])),
                    srgb_to_linear(parse_color(glow.get("color", "#ffd090"), self.palette)),
                    float(glow.get("strength", 0.5)),
                    float(glow.get("width", 0.2)),
                )
        else:
            self.sky = None
            self.sky_glow = None
        self.ambient = float(spec.get("ambient", 0.12))
        self.exposure = float(spec.get("exposure", 1.0))

    # ---- geometry ---------------------------------------------------------
    def _sdf_object(self, obj, pos):
        shape = obj.get("shape", "sphere")
        if shape == "plane":
            p0 = np.asarray(obj.get("point", [0, 0, 0]), dtype=np.float64)
            n = _unit(obj.get("normal", [0, 1, 0]))
            return np.sum((pos - p0) * n, axis=-1)
        if shape == "sphere":
            c = np.asarray(obj.get("center", [0, 0, 0]), dtype=np.float64)
            return np.linalg.norm(pos - c, axis=-1) - float(obj.get("radius", 1.0))
        p = pos - np.asarray(obj.get("center", [0, 0, 0]), dtype=np.float64)
        if obj.get("_rot") is not None:
            p = p @ obj["_rot"]  # inverse = transpose for a rotation matrix
        if shape == "box":
            half = np.asarray(obj.get("half", [1, 1, 1]), dtype=np.float64)
            q = np.abs(p) - half
            outside = np.linalg.norm(np.maximum(q, 0.0), axis=-1)
            inside = np.minimum(np.max(q, axis=-1), 0.0)
            return outside + inside - float(obj.get("rounding", 0.0))
        if shape == "torus":
            R = float(obj.get("R", 1.0))
            r = float(obj.get("r", 0.25))
            q = np.stack([np.sqrt(p[:, 0] ** 2 + p[:, 2] ** 2) - R, p[:, 1]], axis=-1)
            return np.linalg.norm(q, axis=-1) - r
        if shape == "capsule" or shape == "cylinder":
            a = np.asarray(obj.get("a", [0, -1, 0]), dtype=np.float64)
            b = np.asarray(obj.get("b", [0, 1, 0]), dtype=np.float64)
            # p is world minus center; translate endpoints back to local coordinates
            pa = pos - a
            ba = b - a
            denom = float(np.dot(ba, ba))
            h = np.clip(np.sum(pa * ba, axis=-1) / max(denom, 1e-12), 0.0, 1.0)
            dist = np.linalg.norm(pa - ba[None, :] * h[:, None], axis=-1) - float(obj.get("radius", 0.2))
            # `cylinder` is a slightly flattened capsule (flat enough for poles)
            return dist
        if shape == "ellipsoid":
            r = np.asarray(obj.get("radii", [1, 1, 1]), dtype=np.float64)
            k0 = np.linalg.norm(p / r, axis=-1)
            k1 = np.linalg.norm(p / (r * r), axis=-1)
            return k0 * (k0 - 1.0) / np.maximum(k1, 1e-12)
        raise ValueError(f"unknown SDF shape {shape!r}")

    def scene_distance(self, pos):
        distances = [self._sdf_object(obj, pos) for obj in self.objects]
        stack = np.stack(distances, axis=-1)
        idx = np.argmin(stack, axis=-1)
        # the per-object distance already includes its exact shape; for the
        # common case idx is enough, but return the full list for material id.
        return stack[np.arange(pos.shape[0]), idx], idx

    def full_distance(self, pos):
        distances = [self._sdf_object(obj, pos) for obj in self.objects]
        return np.min(np.stack(distances, axis=-1), axis=-1)

    # ---- camera rays ------------------------------------------------------
    def make_rays(self):
        w, h = self.width, self.height
        yy, xx = np.mgrid[0:h, 0:w]
        ndc_x = ((xx + 0.5) / w * 2.0 - 1.0) * self.tan_x
        ndc_y = (1.0 - (yy + 0.5) / h * 2.0) * self.tan_y
        dirs = (self.forward[None, None, :] + ndc_x[..., None] * self.right[None, None, :]
                + ndc_y[..., None] * self.up[None, None, :])
        dirs = dirs / np.linalg.norm(dirs, axis=-1, keepdims=True)
        return self.cam_pos[None, :] + np.zeros((h * w, 3)), dirs.reshape(-1, 3)

    # ---- shading ----------------------------------------------------------
    def sky_color(self, dirs):
        if self.sky is None:
            return np.zeros((dirs.shape[0], 3), dtype=np.float64)
        e = np.clip(dirs[:, 1], -1.0, 1.0)
        out = np.empty((e.shape[0], 3), dtype=np.float64)
        for c in range(3):
            out[:, c] = np.interp(e, self.sky[0], self.sky[1][:, c])
        if self.sky_glow is not None:
            gd, gc, gs, gw = self.sky_glow
            ang = np.clip(dirs @ gd, -1.0, 1.0)
            g = np.exp(-((1.0 - ang) / max(gw, 1e-5)))
            out += g[:, None] * gc[None, :] * gs
        return out

    def shadow_visibility(self, p, n, light, vec, maxdist=40.0):
        """Hard shadow march for one sample. vec is direction *from p to light*."""
        if not (self.shadows and light.get("shadows", True)):
            return np.ones(p.shape[0], dtype=np.float64)
        count = p.shape[0]
        t = np.full(count, 0.025, dtype=np.float64)
        alive = np.ones(count, dtype=bool)
        vis = np.ones(count, dtype=np.float64)
        ro = p + n * 0.01
        for _ in range(28):
            if not alive.any():
                break
            idx = np.nonzero(alive)[0]
            d = self.full_distance(ro[idx] + vec[idx] * t[idx, None])
            hit = d < 0.003
            vis[idx[hit]] = 0.0
            t[idx] += np.maximum(d, 0.004)
            alive[idx[(t[idx] > maxdist) | hit]] = False
        return vis

    def soft_visibility(self, p, n, light, vec, maxdist=40.0):
        """IQ-style soft SDF shadow: nearest distance divided by distance travelled."""
        softness = float(light.get("softness", 0.0))
        if softness <= 0:
            return self.shadow_visibility(p, n, light, vec, maxdist)
        count = p.shape[0]
        if count == 0:
            return np.ones(0)
        t = np.full(count, 0.04, dtype=np.float64)
        alive = np.ones(count, dtype=bool)
        out = np.ones(count, dtype=np.float64)
        origin = p + n * 0.015
        for _ in range(24):
            if not alive.any():
                break
            idx = np.nonzero(alive)[0]
            d = self.full_distance(origin[idx] + vec[idx] * t[idx, None])
            out[idx] = np.minimum(out[idx], softness * np.maximum(d, 0.0) / np.maximum(t[idx], 1e-4))
            t[idx] += np.clip(d, 0.015, 0.6)
            alive[idx[(t[idx] > maxdist) | (out[idx] < 0.002) | (d > 20.0)]] = False
        return np.clip(out, 0.0, 1.0)

    def ambient_occlusion(self, p, n):
        if self.ao_strength <= 0:
            return np.ones(p.shape[0], dtype=np.float64)
        occ = np.zeros(p.shape[0], dtype=np.float64)
        for h in (0.055, 0.14, 0.3, 0.58):
            d = self.full_distance(p + n * h)
            occ += np.clip((h - d) / h, 0.0, 1.0)
        return np.clip(1.0 - self.ao_strength * occ / 4.0, 0.0, 1.0)

    def render(self, transparent=False):
        N = self.width * self.height
        ro, rd = self.make_rays()
        t = np.zeros(N, dtype=np.float64)
        active = np.arange(N)
        hit = np.zeros(N, dtype=bool)
        hit_idx = np.zeros(N, dtype=np.int64)
        for _ in range(self.max_steps):
            if active.size == 0:
                break
            p = ro[active] + rd[active] * t[active, None]
            d, idx = self.scene_distance(p)
            just_hit = d < self.eps
            hit[active[just_hit]] = True
            hit_idx[active[just_hit]] = idx[just_hit]
            tn = t[active] + np.maximum(d * self.step_factor, self.eps * 0.5)
            t[active] = tn
            keep = (~just_hit) & (tn < self.tmax)
            active = active[keep]
        missed = ~hit
        image = np.zeros((N, 3), dtype=np.float64)
        # Sky: if transparent, misses stay zero and alpha is 0.
        if not transparent:
            image[missed] = self.sky_color(rd[missed])
        alpha = hit.astype(np.float64)
        if hit.any():
            p = ro[hit] + rd[hit] * t[hit, None]
            n = np.zeros_like(p)
            epsn = 1e-3
            for axis in range(3):
                delta = np.zeros(3)
                delta[axis] = epsn
                n[:, axis] = self.full_distance(p + delta) - self.full_distance(p - delta)
            n = n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)
            v = -rd[hit]
            mats = np.array([self.objects[int(i)]["_mat"] for i in hit_idx[hit]], dtype=object)
            albedo = np.stack([m["albedo_lin"] for m in mats])
            rough = np.array([m["roughness"] for m in mats])
            metal = np.array([m["metal"] for m in mats])
            emissive = np.array([m["emissive"] for m in mats])
            transmission = np.array([m["transmission"] for m in mats])
            brdf_diff = albedo * (1.0 - 0.65 * metal)[:, None]
            # ambient: small sky hemisphere contribution
            amb_col = np.array([0.22, 0.25, 0.31]) * self.ambient
            lit = np.zeros_like(p) + amb_col[None, :] * brdf_diff
            spec_total = np.zeros_like(p)
            for light in self.lights:
                if light["type"] == "directional":
                    # GVL convention: `direction` points FROM the surface TO the light.
                    lvec = np.broadcast_to(light["dir"], p.shape)
                    ldist = None
                else:
                    lvec = light["pos"][None, :] - p
                    ldist = np.linalg.norm(lvec, axis=-1)
                    lvec = lvec / np.maximum(ldist[:, None], 1e-9)
                ndl = np.clip(np.sum(n * lvec, axis=-1), 0.0, None)
                if light["type"] == "point":
                    # soft 1/(1 + d^2/50) falloff, scaled to be visible at scene scale
                    ndl = ndl * (light["intensity"] / (1.0 + (ldist / 8.0) ** 2))
                else:
                    ndl = ndl * light["intensity"]
                if self.shadows and light.get("shadows", True):
                    vis = self.soft_visibility(p, n, light, lvec)
                else:
                    vis = np.ones(p.shape[0])
                lit += (brdf_diff * ndl[:, None] * vis[:, None]) * light["colour"][None, :]
                h = v + lvec
                h = h / np.maximum(np.linalg.norm(h, axis=-1, keepdims=True), 1e-12)
                ndh = np.clip(np.sum(n * h, axis=-1), 0.0, 1.0)
                shin = 2.0 + (1.0 - rough) ** 2 * 180.0
                spec_strength = (0.04 + 0.96 * metal) * (1.0 - rough) ** 2
                spec_total += (np.power(ndh, shin) * spec_strength * ndl)[:, None] * light["colour"][None, :]

            # cheap environment reflection for metals (looks decent, no recursion)
            rdir = 2.0 * np.sum(n * v, axis=-1, keepdims=True) * n - v
            env = self.sky_color(rdir)
            env_weight = (metal * 0.55 + 0.04 * (1.0 - rough)) * (1.0 - rough * 0.5)
            colour = lit + spec_total + env * env_weight[:, None]
            colour += albedo * emissive[:, None]
            ao = self.ambient_occlusion(p, n)
            colour = colour * (0.25 + 0.75 * ao[:, None])
            if self.fog is not None:
                fog_factor = 1.0 - np.exp(-self.fog_density * t[hit])
                colour = colour * (1.0 - fog_factor[:, None]) + self.fog[None, :] * fog_factor[:, None]
            image[hit] = colour

        # Tone map linear -> display sRGB (ACES fit, then sRGB encode)
        x = np.clip(image * self.exposure, 0.0, None)
        x = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)
        rgb = linear_to_srgb(np.clip(x, 0.0, 1.0))
        return rgb.reshape(self.height, self.width, 3), alpha.reshape(self.height, self.width)


def layer_raycast3d(spec, ctx):
    scene = RayScene(spec.get("scene", spec), ctx.width, ctx.height, ctx.palette)
    transparent = spec.get("transparent", False) is True
    rgb, alpha = scene.render(transparent=transparent)
    if not transparent:
        alpha = np.ones((ctx.height, ctx.width), dtype=np.float64)
    return rgb, alpha, str(spec.get("blend", "normal"))
