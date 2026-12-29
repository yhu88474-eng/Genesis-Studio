# Sources and privacy

[Home](../README.md) · [License](../LICENSE) · [Contributing](../CONTRIBUTING.md)

## Included material

| Asset | Origin and purpose |
| --- | --- |
| [Plugin](../dsh-genesis/) and [renderer](../project-genesis/src/genesis_engine/) | Genesis Studio’s JavaScript extension and Python drawing engine. The project’s own code and documentation use the MIT license. |
| [Eight scenes](../project-genesis/experiments/phase4/) | A GVL file and corresponding rendered PNG in each preset directory. |
| [Style thumbnails](../dsh-genesis/docs/style_thumbs/) | Variants of the project’s steel watch illustration. |
| [Data](../project-genesis/data/) | Drawing tips, quality scoring parameters, luminance regression coefficients and stroke direction statistics. |
| [Blender study](../project-genesis/experiments/round58/) | Scripts for a garage, a car door and a figure, plus one existing render. |

The package excludes training reference images, private history, third-party model weights and installers. It lacks the full training pipeline needed to reconstruct earlier experiments or check their holdout splits. NumPy, Pillow, Blender and DeepSeek Harness each have their own terms.

## Data flow

- Command-line rendering and presets run on your computer. The plugin stores descriptions, images and revisions under `project-genesis/experiments/phase8/plugin-data/` by default. Set `dataDir` to use a separate folder.
- Prompt planning may send text and planning context to the host model and incur charges. Keep confidential material in local editing workflows.
- Dictation depends on a local Mandarin recognition service. Inserted text can be sent for planning if you later submit it.
- Redact paths and personal details from screenshots, logs and test results. Share only scenes you can publish.

Review the [ignore rules](../.gitignore) before distributing a copy. Check files manually when using drag-and-drop uploads. Retain copyright notices. For new third-party assets, document the creator, source, license and permission to redistribute them.
