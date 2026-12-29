import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
from genesis_engine import load_gvl, render_gvl
from genesis_engine.core import GvlError, apply_overrides, _sd_triangle
from genesis_engine.core import validate_gvl
from genesis_engine.color import smoothstep
from genesis_engine.styles import STYLE_IDS, apply_style


class GvlTests(unittest.TestCase):
    def test_smoothstep_descending_edges_mirror(self):
        x = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        up = smoothstep(0.0, 1.0, x)
        down = smoothstep(1.0, 0.0, x)
        self.assertTrue(np.allclose(down, 1.0 - up))
        self.assertAlmostEqual(float(down[0]), 1.0)
        self.assertAlmostEqual(float(down[4]), 0.0)

    def test_sunset_scene_renders_and_is_deterministic(self):
        spec = load_gvl(ROOT / "examples" / "sunset_sail.gvl.json")
        spec["canvas"]["supersample"] = 1
        a, stats = render_gvl(spec)
        b, _ = render_gvl(spec)
        self.assertEqual(a.shape, (540, 960, 3))
        self.assertEqual(a.dtype, np.uint8)
        self.assertEqual(stats["layers"], 20)
        self.assertTrue(np.array_equal(a, b))
        self.assertGreater(int(a.max()), 240)

    def test_seed_changes_stars_but_not_base_gradient(self):
        spec = {
            "gvl": "1.0", "canvas": {"width": 96, "height": 54, "background": "#000000"},
            "seed": 1,
            "layers": [
                {"type": "gradient", "direction": "vertical",
                 "stops": [[0, "#112233"], [1, "#8899aa"]]},
                {"type": "stars", "count": 25, "seed": 5,
                 "x_range": [0, 1], "y_range": [0, 1], "color": "#ffffff"},
            ],
        }
        a, _ = render_gvl(spec, seed=1)
        b, _ = render_gvl(spec, seed=1)
        c, _ = render_gvl(spec, seed=2)
        self.assertTrue(np.array_equal(a, b))
        self.assertFalse(np.array_equal(a, c))

    def test_sdf_triangle_inside_outside_and_flat_inside(self):
        self.assertLess(_sd_triangle(350, 250, 352, 193, 352, 292, 304, 292), 0)
        self.assertGreater(_sd_triangle(0, 200, 352, 193, 352, 292, 304, 292), 0)
        self.assertGreater(_sd_triangle(500, 250, 352, 193, 352, 292, 304, 292), 0)
        self.assertLess(_sd_triangle(380, 250, 358, 172, 442, 292, 358, 292), 0)
        self.assertLess(_sd_triangle(400, 290, 358, 172, 442, 292, 358, 292), 0)
        self.assertGreater(_sd_triangle(400, 300, 358, 172, 442, 292, 358, 292), 0)

    def test_override_and_layer_visibility(self):
        spec = {
            "gvl": "1.0", "canvas": {"width": 32, "height": 18, "background": "#101010"},
            "layers": [
                {"type": "solid", "color": "#ff0000"},
                {"type": "solid", "color": "#00ff00", "visible": False},
            ],
        }
        out, stats = render_gvl(apply_overrides(spec, ["layers[1].visible=true"]))
        self.assertEqual(stats["layers"], 2)
        self.assertEqual(tuple(out[0, 0]), (0, 255, 0))
        out2, stats2 = render_gvl(spec)
        self.assertEqual(stats2["layers"], 1)
        self.assertEqual(tuple(out2[0, 0]), (255, 0, 0))

    def test_field_alpha_and_solid_blend(self):
        spec = {
            "gvl": "1.0", "canvas": {"width": 8, "height": 4, "background": "#000000"},
            "vars": {"left": "u < 0.5"},
            "layers": [
                {"type": "field", "field": "np.where(left, 0.0, 1.0)",
                 "colors": [[0, "#ff0000"], [1, "#0000ff"]]},
                {"type": "solid", "color": "#00ff00", "alpha": "np.where(left, 1.0, 0.0)", "blend": "normal"},
            ],
        }
        out, _ = render_gvl(spec)
        self.assertEqual(tuple(out[0, 0]), (0, 255, 0))
        self.assertEqual(tuple(out[0, 7]), (0, 0, 255))

    def test_invalid_layer_reports_error(self):
        spec = {"gvl": "1.0", "canvas": {"width": 8, "height": 8}, "layers": [{"type": "unknown"}]}
        with self.assertRaises(GvlError):
            render_gvl(spec)

    def test_raycast3d_layer_renders_and_handles_visibility_override(self):
        spec = load_gvl(ROOT / "examples" / "3d_first_scene.gvl.json")
        spec["canvas"]["width"] = 96
        spec["canvas"]["height"] = 54
        a, stats = render_gvl(spec)
        self.assertEqual(a.shape, (54, 96, 3))
        self.assertEqual(stats["layer_ids"], ["world"])
        self.assertEqual(stats["layers"], 1)
        self.assertGreater(int(a.max()), 100)
        # hiding the only layer leaves the black background untouched
        hidden = copy.deepcopy(spec)
        hidden["layers"][0]["visible"] = False
        hidden["dither"] = 0
        hidden["post"] = []
        b, stats2 = render_gvl(hidden)
        self.assertEqual(stats2["layers"], 0)
        self.assertTrue(np.all(b == 0))

    def test_validate_gvl_reports_layer_context_without_rendering(self):
        spec = {"gvl": "1.0", "canvas": {"width": 96, "height": 64},
                "layers": [{"type": "field", "id": "bad-cloud", "field": "no_such_fn(x)"}]}
        with self.assertRaises(GvlError) as cm:
            validate_gvl(spec)
        self.assertIn("layer #0", str(cm.exception))
        self.assertIn("bad-cloud", str(cm.exception))

    def test_fit_contain_letterboxes_without_stretching(self):
        spec = {"gvl": "1.0", "seed": 4,
                "canvas": {"width": 96, "height": 64, "background": "#000000", "supersample": 1},
                "fit": {"width": 96, "height": 96, "mode": "contain"},
                "layers": [{"type": "solid", "color": "#ffffff"}]}
        image, stats = render_gvl(spec)
        self.assertEqual(image.shape, (96, 96, 3))
        self.assertEqual((stats["design_width"], stats["design_height"]), (96, 64))
        self.assertTrue(np.all(image[:16] == 0))
        self.assertTrue(np.all(image[80:] == 0))
        self.assertGreater(int(image[48, 48].max()), 200)

    def test_styles_are_subject_independent_non_identity_algorithms(self):
        image = np.zeros((64, 96, 3), dtype=np.uint8)
        image[:, :48] = [220, 80, 40]
        image[:, 48:] = [40, 80, 200]
        image[20:44, 30:66] = [245, 220, 120]
        for style in STYLE_IDS:
            out = apply_style(image, style, 123)
            self.assertEqual(out.shape, image.shape)
            self.assertEqual(out.dtype, np.uint8)
            if style != "none":
                self.assertFalse(np.array_equal(out, image), style)
        self.assertIn("scifi", STYLE_IDS); self.assertIn("abstract", STYLE_IDS)
        self.assertEqual(len(STYLE_IDS), 11)

    def test_new_styles_are_not_unconditional_decorations(self):
        # a flat source must stay flat: abstract/minimal may not add a fixed
        # circle/stripe/dot or invent a panel of unrelated decoration.
        flat = np.full((64, 96, 3), 128, dtype=np.uint8)
        for style in ("abstract", "minimal"):
            out = apply_style(flat, style, 3)
            uniq = len(np.unique(out.reshape(-1, 3), axis=0))
            self.assertLessEqual(uniq, 3, f"{style} adds unrelated marks to a flat source: {uniq}")

    def test_quiet_margin_composition_shrinks_the_whole_scene(self):
        spec = {
            "gvl": "1.0", "canvas": {"width": 240, "height": 135, "background": "#f6f2e8", "supersample": 1},
            "seed": 1, "layers": [{"type": "solid", "color": "#112233"}],
            "composition": {"quietMargin": 0.085},
        }
        img, stats = render_gvl(spec)
        self.assertEqual(img.shape, (135, 240, 3))
        self.assertIn("composition", stats)
        # corners are the paper background after shrinking; center is the scene
        self.assertTrue(np.array_equal(img[0, 0], np.array([246, 242, 232], dtype=np.uint8)))
        self.assertTrue(np.array_equal(img[67, 120], np.array([17, 34, 51], dtype=np.uint8)))


if __name__ == "__main__":
    unittest.main()
