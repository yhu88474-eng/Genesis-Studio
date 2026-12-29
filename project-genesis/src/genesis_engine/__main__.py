"""CLI: python -m genesis_engine scene.gvl.json out.png [--set path=value ...]"""

from __future__ import annotations

import argparse
import json
import sys
import time

from PIL import Image

from .core import GvlError, apply_overrides, load_gvl, render_gvl, validate_gvl
from .styles import STYLE_IDS, apply_style


def main(argv=None):
    parser = argparse.ArgumentParser(prog="genesis_engine")
    parser.add_argument("spec")
    parser.add_argument("out", nargs="?")
    parser.add_argument("--set", action="append", default=[], help="override a path, json value")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--no-dither", action="store_true")
    parser.add_argument("--style", choices=list(STYLE_IDS), default=None,
                        help="subject-independent style; defaults to spec.render_style or none")
    parser.add_argument("--validate", action="store_true",
                        help="preflight: run expressions at a tiny probe size; do not write an image")
    args = parser.parse_args(argv)
    start = time.perf_counter()
    try:
        spec = apply_overrides(load_gvl(args.spec), args.set)
        if args.validate:
            stats = validate_gvl(spec, seed=args.seed)
            print(json.dumps(stats, ensure_ascii=False))
            return 0
        if args.out is None:
            parser.error("out path is required unless --validate is used")
        style = args.style if args.style is not None else spec.get("render_style", "none")
        if style not in STYLE_IDS:
            raise GvlError(f"unknown render_style: {style!r}; choose one of {', '.join(STYLE_IDS)}")
        if style == "ink" and isinstance(spec.get("landscape"), dict) and spec.get("landscape", {}).get("algo") != "theory-v2":
            # shanshui is painted in ink natively; do not apply the generic
            # grayscale-ish ink filter a second time.
            style = "none"
        image, stats = render_gvl(
            spec, None, seed=args.seed,
            dither=0.0 if args.no_dither else None,
        )
        image = apply_style(image, style, stats["seed"], version=str(spec.get("gvl", "1.0")))
        Image.fromarray(image, "RGB").save(args.out, "PNG")
    except GvlError as exc:
        print(f"GVL error: {exc}", file=sys.stderr)
        return 2
    elapsed = time.perf_counter() - start
    if stats.get('figure_backends'): print('GENESIS_FIGURE_BACKENDS ' + json.dumps(stats['figure_backends'], ensure_ascii=False, separators=(',',':')))
    if stats.get('blender_used'): print('blender_figures=' + json.dumps(stats['blender_used'], ensure_ascii=False))
    if stats.get('blender_failures'): print('BLENDER_FIGURE_FALLBACK: ' + '; '.join(str(x) for x in stats['blender_failures'])[:300])
    print(f"rendered {args.out}: {stats['width']}×{stats['height']} "
          f"layers={stats['layers']} seed={stats['seed']} in {elapsed:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
