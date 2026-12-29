import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
from genesis_engine.lexicon import ZH
from genesis_engine.landscape import parse_prompt, render_landscape, _peaks_ridge, layout_for_seed, LAYOUT_NAMES
from genesis_engine.core import render_gvl


def make_spec(prompt, width=240, height=135, seed=20261223):
    return {
        "gvl": "1.0", "name": "shanshui-test", "seed": seed,
        "canvas": {"width": width, "height": height, "supersample": 1},
        "render_style": "ink", "layers": [], "post": [],
        "landscape": {"prompt": prompt},
    }


class LandscapeTests(unittest.TestCase):
    def test_prompt_options_include_negation(self):
        self.assertTrue(parse_prompt(ZH["test_landscape"]["without_trees"])["tree"] is False)
        self.assertFalse(parse_prompt(ZH["test_landscape"]["omit_trees"])["tree"])
        self.assertFalse(parse_prompt(ZH["test_landscape"]["exclude_snow"])["snow"])
        self.assertTrue(parse_prompt(ZH["test_landscape"]["snow"])["snow"])
        self.assertTrue(parse_prompt(ZH["test_landscape"]["lake"])["lake"])
        self.assertTrue(parse_prompt(ZH["test_landscape"]["night"])["night"])
        self.assertTrue(parse_prompt(ZH["test_landscape"]["rain_mist"])["rain"] and parse_prompt(ZH["test_landscape"]["rain_mist"])["mist"])
        self.assertFalse(parse_prompt(ZH["test_landscape"]["without_birds"])["bird"])
        self.assertFalse(parse_prompt(ZH["test_landscape"]["omit_birds"])["bird"])
        self.assertTrue(parse_prompt(ZH["test_landscape"]["with_birds"])["bird"])

    def test_landscape_render_shape_determinism_and_seed_variation(self):
        a = render_landscape(make_spec(ZH["test_landscape"]["mountain"]))
        b = render_landscape(make_spec(ZH["test_landscape"]["mountain"]))
        c = render_landscape(make_spec(ZH["test_landscape"]["mountain"], seed=20261224))
        self.assertEqual(a.shape, (135, 240, 3))
        self.assertTrue(np.array_equal(a, b), "same seed must be deterministic")
        self.assertFalse(np.array_equal(a, c), "a different seed must change composition")
        # no oversized bright red seal remains
        self.assertLess(int(np.max(a[..., 0].astype(int) - a[..., 1].astype(int))), 120)

    def test_seed_changes_peak_count_or_positions(self):
        u = np.linspace(0.01, 0.99, 500)
        profiles = [_peaks_ridge(u, s, 640, 360, far=False) for s in (20261223, 20261224, 20261225, 20261226)]
        tops = [float(np.max(1.0 - p)) for p in profiles]
        self.assertEqual(len(set(round(t, 5) for t in tops)), 4)
        self.assertGreater(np.std([np.argmin(p) for p in profiles]), 0.0)

    def test_seed_selects_all_three_layout_families(self):
        seeds = (20261223, 20261224, 20261225, 20261226, 20261227, 20261228)
        got = {layout_for_seed(s) for s in seeds}
        self.assertEqual(got, {0, 1, 2})
        self.assertEqual(tuple(LAYOUT_NAMES), ("spire", "gorge", "plain"))
        imgs = [render_landscape(make_spec(ZH["test_landscape"]["mountain"], 240, 135, seed=s)) for s in seeds[:3]]
        for i in range(3):
            for j in range(i + 1, 3):
                self.assertFalse(np.array_equal(imgs[i], imgs[j]))

    def test_portrait_and_no_tree_no_bird_are_responsive(self):
        p = make_spec(ZH["test_landscape"]["mountain"], 135, 240, seed=20261224)
        img = render_landscape(p)
        self.assertEqual(img.shape, (240, 135, 3))
        # seed 20261224 selects the sparse-forest layout; tree exclusions must remove trees
        with_tree = render_landscape(make_spec(ZH["test_landscape"]["mountain"], 240, 135, seed=20261224))
        no_tree = render_landscape(make_spec(ZH["test_landscape"]["without_trees"], 240, 135, seed=20261224))
        self.assertFalse(np.array_equal(with_tree, no_tree))
        no_bird = render_landscape(make_spec(ZH["test_landscape"]["without_birds"], 240, 135, seed=20261224))
        self.assertFalse(np.array_equal(with_tree, no_bird))

    def test_landscape_gvl_branch_returns_image_without_layers(self):
        img, stats = render_gvl(make_spec(ZH["test_landscape"]["mountain"]))
        self.assertEqual(img.shape, (135, 240, 3))
        self.assertEqual(stats["layer_ids"], ["landscape"])


if __name__ == "__main__":
    unittest.main()
