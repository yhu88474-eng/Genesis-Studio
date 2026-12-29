# Install Genesis Studio in DeepSeek Harness

[Home](../README.md) · [First edit](docs/DETAIL.md) · [Gallery](../docs/GALLERY.md)

You need the **DeepSeek Harness desktop host** with local plugin support. The regular DeepSeek web chat cannot load this folder. See [package.json](package.json) for the declared host versions. Menu labels may vary.

## 1. Keep the two folders together

Extract the whole repository. On macOS, you can copy the following folders into `~/Documents/deepseek-harness/default-workspace/`. If either folder already exists, keep the old copy and use a separate workspace.

| Folder | Purpose | Check for |
| --- | --- | --- |
| `dsh-genesis/` | Host plugin and sidebar | `package.json` and `cordis.patch.yml` |
| `project-genesis/` | Python renderer and scenes | `src/genesis_engine/__main__.py` and `experiments/phase4/` |

To use a separate checkout, set the plugin's `workspaceDir` to the absolute path of the repository root that contains both folders. Select the **dsh-genesis** subfolder when adding the plugin.

## 2. Check Python

The plugin checks the configured `pythonPath`, then `GENESIS_PYTHON`, the bundled Harness interpreter and `python3` on PATH. The first existing interpreter must import NumPy and Pillow. There is no npm build step.

If the check fails, create the virtual environment in the [quick start](../README.md) and run this command with it activated.

~~~bash
python -c 'import sys, numpy, PIL; print(sys.executable, numpy.__version__, PIL.__version__)'
~~~

Copy the first printed path to the plugin's `pythonPath` setting and reload it. A running desktop app may not inherit a terminal’s environment. Keep personal paths out of source control.

## 3. Verify the installation

1. Open **Plugins** in Harness, choose **Add plugin** and select the folder containing the plugin's `package.json`.
2. Enable the plugin and the `genesis` service if shown separately. Open **Genesis Studio** from the sidebar.
3. Under **Advanced & details**, choose the sunset preset. Keep its original frame and style, then select **Render current GVL**.
4. Check the [reference image](../project-genesis/experiments/phase4/03_sunset_ocean/out_final.png). Confirm that a new history entry appears and export both the PNG and GVL. The initial preview alone does not verify rendering.

## 4. Choose a language

In the studio header, open **Language**. Select English (default), Simplified Chinese, Hindi, Spanish or French. Even if the host uses another language, a fresh install starts in English. If local storage is disabled, choose a language again after reopening the studio.

Keep the entire [locale folder](locale/) when copying the plugin. The plugin loads additional packs from disk through its local route. If one cannot load, the interface returns to English. Restore the missing file from the same version and select the language again. The prompt vocabulary and artwork text also require the renderer’s [locale folder](../project-genesis/src/genesis_engine/locale/).

To check a pack without using model quota, type a draft, switch languages and reopen the studio. Check the language selector and the example label. Drafts survive a language switch, but unsaved text may be lost when closing the studio.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Sidebar entry missing | Check host compatibility, the selected folder and plugin status. |
| No presets | Confirm that the workspace root contains both folders. |
| Python import error | Set an explicit interpreter with the required packages. |
| Model service missing | Use presets or manual GVL. Prompt planning needs a host account service. |
| Voice unavailable | Check the local Mandarin recognition service. Typed input remains available. |

Back up personal work before upgrading. The default data folder is `project-genesis/experiments/phase8/plugin-data/`. Share a clean checkout only.
