# Genesis Studio

**Created by [@yhu88474-eng](https://github.com/yhu88474-eng)** · Experimental 0.2.0 · [MIT](LICENSE)

[Install](dsh-genesis/README.md) · [Gallery](docs/GALLERY.md) · [Discussions](https://github.com/yhu88474-eng/Genesis-Studio/discussions) · [Contribute](CONTRIBUTING.md) · [Download ZIP](https://github.com/yhu88474-eng/Genesis-Studio/archive/refs/heads/main.zip)

Make an illustration you can edit after rendering. Genesis stores the canvas, layers, colors and random seed in a JSON scene called GVL. Use DeepSeek Harness to plan a scene from text, or open a preset and render locally with NumPy and Pillow.

[![Sunset at sea, with a sailboat](project-genesis/experiments/phase4/03_sunset_ocean/out_final.png)](project-genesis/experiments/phase4/03_sunset_ocean/scene.gvl.json)

*Sunset at sea · 960 × 540 · 20 layers. Select the image to open its scene file.*

Did you get a better result with Genesis Studio? [Share your artwork in Show and tell](https://github.com/yhu88474-eng/Genesis-Studio/discussions/categories/show-and-tell) and tell us what you changed. I'd love to see how you did it.

## Render locally

From the project root in a macOS or Linux shell, use Python 3.12. Installing dependencies usually requires internet access. Once installed, the eight presets work offline without a model account.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONPATH="$PWD/project-genesis/src"
mkdir -p output
scene="project-genesis/experiments/phase4/03_sunset_ocean/scene.gvl.json"
python -m genesis_engine "$scene" output/sunset.png
python -m genesis_engine "$scene" output/red-sail.png \
  --set 'layers[14].fill="#da4035"' \
  --set 'layers[10].fill="#da4035"'
```

Compare the main sail and its reflection. The second command leaves the source scene intact.

| [Misty forest](project-genesis/experiments/phase4/04_forest/scene.gvl.json) | [Rainy city](project-genesis/experiments/phase4/05_rain_city/scene.gvl.json) |
| --- | --- |
| ![Misty forest](project-genesis/experiments/phase4/04_forest/out_final.png) | ![Rainy city](project-genesis/experiments/phase4/05_rain_city/out_final.png) |

## Use the desktop plugin

Keep `dsh-genesis` and `project-genesis` together in a Harness workspace or point the plugin's `workspaceDir` at the repository root. Add the `dsh-genesis` directory as a local plugin. If the host cannot import NumPy and Pillow, set `pythonPath` to the absolute path of the virtual environment's Python executable and reload the plugin. Open Genesis, expand the advanced controls, load **Sunset sea**, and render the current GVL.

Text planning can send your description to the host model and incur charges. Direct scene rendering stays local. Keep the runtime folder `project-genesis/experiments/phase8/plugin-data/` private. See the [data inventory](docs/PROVENANCE.md).

See the [installation guide](dsh-genesis/README.md) and [first edit](dsh-genesis/docs/DETAIL.md). Need help? [Ask a question](https://github.com/yhu88474-eng/Genesis-Studio/discussions/categories/q-a) or [report a reproducible bug](https://github.com/yhu88474-eng/Genesis-Studio/issues/new/choose).

## Change the interface language

Open **Genesis Studio** and use **Language** at the top of the canvas. English is ready on first launch. Choose Simplified Chinese, Hindi, Spanish or French at any time. All five language packs ship with the plugin. The other four load locally on demand, so switching does not require a download, a model request or a new render.

The editor keeps your draft and remembers your selection on this device when local storage is available. The language setting changes the interface only. It leaves prompts and saved scenes untouched. Local voice input still uses Mandarin, and technical diagnostics are in English.

## Scope and verification

This experimental 0.2.0 release focuses on procedural illustration. Poses, contact, occlusion and perspective in unfamiliar scenes remain challenging. The [Blender garage study](project-genesis/experiments/round58/README.md) runs independently. The project does not ship general text-to-image model weights.

Run `python tools/verify.py` with Node.js 24 on PATH for engine and plugin checks. For a slower, serial RGB comparison of all eight presets through the plugin service, use `GENESIS_PYTHON="$(command -v python)" node tools/check-presets.mjs` in the activated environment. These tests do not call a paid model.

## License and credit

Copyright (c) 2026 yhu88474-eng and Genesis Studio contributors. When copying or distributing the software or substantial portions of it, keep the copyright and [MIT license notice](LICENSE).

Sharing your artwork? An optional credit is welcome. *Made with [Genesis Studio](https://github.com/yhu88474-eng/Genesis-Studio) by [@yhu88474-eng](https://github.com/yhu88474-eng).*
