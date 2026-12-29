# Contributing to Genesis Studio

[Home](README.md) · [Plugin setup](dsh-genesis/README.md) · [Data and privacy](docs/PROVENANCE.md)

Bring a scene that surprised you. A small GVL file and one screenshot often make a better bug report than a long description. Share creative experiments in [Show and tell](https://github.com/yhu88474-eng/Genesis-Studio/discussions/categories/show-and-tell), ask for help in [Q&A](https://github.com/yhu88474-eng/Genesis-Studio/discussions/categories/q-a), or [open an issue](https://github.com/yhu88474-eng/Genesis-Studio/issues/new/choose) for a reproducible problem.

## Run the offline checks

Start with a clean checkout. Follow the [Python setup](README.md) and make Node.js 24 available on your PATH. Run these commands one at a time from the repository root.

~~~bash
python tools/verify.py
GENESIS_PYTHON="$(command -v python)" node tools/check-presets.mjs
~~~

| Check | Coverage | Expected result |
| --- | --- | --- |
| [Basic verification](tools/verify.py) | Validate eight GVL scenes, check the PNGs, render the sunset in memory, run the Python and Node tests. The planner is mocked. | Check the failure and skip counts. |
| [Preset comparison](tools/check-presets.mjs) | Render each preset through the plugin service with the language model disabled. Compare dimensions and RGB pixels. | Each preset prints `RGB match`. |

Both checks use temporary history folders. If pixels differ, keep the old preview and compare the changed region. Report the platform, dependency versions and backend before updating a baseline.

## Show what changed

1. Record the input, version, seed, dimensions, style and backend. Change one variable at a time.
2. Reproduce the problem through the normal entry point, then reduce it to a small test case.
3. Compare the complete images before zooming in. Check weight distribution, hand contact, occlusion, perspective, light direction and shadows.
4. Try one new subject and keep the first result. Report it separately from presets and manually edited images.

## Before a pull request

- Parse scene expressions with the [restricted evaluator](project-genesis/src/genesis_engine/safe_expr.py). Add both accepted and rejected examples for grammar changes. Never run input as Python code.
- Include the creator, source and redistribution license of new material. Prefer original work or documented CC0 assets.
- Remove account information, credentials, personal paths, recordings, private history, caches and logs.
- State which checks you ran. Desktop installation, live planning, microphone capture and Blender require separate verification.
