# 在 DeepSeek Harness 里安装 Genesis 画室

[项目首页](../README.md) · [画室操作](docs/DETAIL.md) · [预设目录](../docs/GALLERY.md)

需要支持本地插件的 **DeepSeek Harness 桌面宿主**。普通 DeepSeek 网页对话框无法加载本目录。插件包版本为 `0.1.0`，[清单](package.json)声明的宿主范围为 `^0.3.0-rc.4 || ^0.4.0-rc.1`。不同版本的插件菜单可能有差异。

## 1 · 放好两个目录

解压完整仓库。默认 macOS 布局可以把下面两个文件夹一起复制到 `~/Documents/deepseek-harness/default-workspace/`。如果目标位置已有同名目录，先保留旧版，使用下方的独立路径方案，避免合并覆盖。

| 文件夹 | 包含内容 | 核对文件 |
| --- | --- | --- |
| `dsh-genesis/` | 宿主插件和侧边栏 | `package.json`、`cordis.patch.yml` |
| `project-genesis/` | Python 引擎与预设 | `src/genesis_engine/__main__.py`、`experiments/phase4/` |

**独立路径方案**　保留完整仓库，在宿主的 Genesis 插件配置中把 `workspaceDir` 设为同时包含上述两个目录的父目录绝对路径。若宿主使用工作区目录，也可将完整仓库根目录作为该工作区。实际载入的插件目录始终选 `dsh-genesis`。

## 2 · 检查 Python

插件优先使用 `pythonPath` 指向的解释器，其次查找 `GENESIS_PYTHON`、Harness 自带 Python 和 PATH 中的 `python3`。解释器要能导入 `numpy` 与 `PIL`。宿主已能加载这两个库时，可以直接继续，无需 npm 安装或打包。

如果引擎探测失败，在下载的仓库根目录按[首页](../README.md)建立虚拟环境并安装依赖。在已激活的终端运行以下命令。

```bash
python -c 'import sys, numpy, PIL; print(sys.executable, numpy.__version__, PIL.__version__)'
```

把第一项绝对路径填入插件配置的 `pythonPath`，然后重新加载插件。只在终端激活虚拟环境通常不会改变已经启动的桌面应用。不要把个人路径提交到仓库。

## 3 · 加载并验证

1. 在 Harness 的「插件」里选择「添加插件 / Add plugin」，选中含 `package.json` 的 **`dsh-genesis` 子目录**。
2. 启用插件。若宿主分开显示服务，确认 `genesis` 已启用。重新加载后从左侧栏进入「Genesis 画室」。
3. 展开「高级设置与详情」，载入「海上落日」，保持原样和预设画幅，点「渲染当前 GVL」。这条路径不需要模型规划。
4. 检查画面与[参考图](../project-genesis/experiments/phase4/03_sunset_ocean/out_final.png)，确认历史中出现新作品并能导出 PNG 和 GVL。只看到初始示例图还不能证明渲染成功。

## 遇到问题

| 现象 | 优先检查 |
| --- | --- |
| 看不到画室 | 宿主是否支持本地插件、选中的目录是否有清单、是否已启用侧边栏和服务 |
| 没有预设 | `workspaceDir` 是否指向两个目录的共同父目录，是否误选了上一级解压目录 |
| 找不到 NumPy 或 Pillow | 核对被探测的第一个现有解释器，修正 `pythonPath` 并重新加载 |
| 提示没有可用的 LLM | 选择预设或手写 GVL。文字规划另需宿主账号服务 |
| 找不到语音服务 | 检查宿主本地中文转写支持。键盘输入和预设仍可用 |

历史、描述、图像与版本默认写入 `project-genesis/experiments/phase8/plugin-data/`。换机或升级前单独备份个人作品。对外分享时只使用干净的项目副本。
