# Genesis Studio · 画室

**作者 [@yhu88474-eng](https://github.com/yhu88474-eng)** · 实验版 0.1.0 · [MIT](LICENSE)

**把一幅画保存成可以继续修改的场景。** 在 DeepSeek Harness 里描述画面，或直接打开预设。改一面帆的颜色、保留海面和天空，再在自己的电脑上渲染一张 PNG。

[English](README.en.md) · [安装插件](dsh-genesis/README.md) · [八张作品与源码](docs/GALLERY.md) · [验证与贡献](CONTRIBUTING.md) · [MIT](LICENSE)

[![海上落日，帆船与海面的金色倒影。点击查看对应的场景文件。](project-genesis/experiments/phase4/03_sunset_ocean/out_final.png)](project-genesis/experiments/phase4/03_sunset_ocean/scene.gvl.json)

*海上落日 · 960 × 540 · 20 层。点击上图查看构成这幅画的 JSON。*

## 从哪里开始

| 想做什么 | 从这里开始 | 需要模型账号吗 |
| --- | --- | --- |
| 试一张图，看看效果 | 打开[作品集](docs/GALLERY.md)，或运行下面的命令 | 无需账号 |
| 在画室里改画、收藏和回滚 | [装入 DeepSeek Harness](dsh-genesis/README.md)，选预设，点「渲染当前 GVL」 | 本地渲染无需模型 |
| 让文字生成新场景 | 在画室输入描述并点「生成」 | 可能调用宿主的 DeepSeek 账号服务，按账号计费 |

GVL 是 Genesis Visual Language 的缩写。一份 GVL 文件记录画布、形状、颜色、图层、表达式和随机种子。语言模型可以规划这份文件，Python 引擎用 NumPy 和 Pillow 在本地绘制像素。你可以把 GVL 和 PNG 一起分享，让别人从同一个画面开始修改。

## 用终端画第一张图

以下命令适用于 macOS 或 Linux 的常用终端。打开解压后的项目根目录，确认能看到 `requirements.txt`。需要 Python 3.12，首次安装依赖需要联网。之后运行这组预设无需联网、API 密钥、Blender 或桌面客户端。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONPATH="$PWD/project-genesis/src"

mkdir -p output
scene="project-genesis/experiments/phase4/03_sunset_ocean/scene.gvl.json"
python -m genesis_engine "$scene" output/sunset.png
```

打开 `output/sunset.png`。接着在同一终端换成一面红帆，同时让倒影带上红色。

```bash
python -m genesis_engine "$scene" output/red-sail.png \
  --set 'layers[14].fill="#da4035"' \
  --set 'layers[10].fill="#da4035"'
```

两次渲染共用同一份场景。`--set` 只修改本次输出用到的参数。这里的下标从 0 开始，分别对应 `boat_main_sail` 和 `boat_sail_reflection`。换成其他场景时先查看相应的图层 ID。

| [薄雾森林](project-genesis/experiments/phase4/04_forest/scene.gvl.json) | [雨夜城市](project-genesis/experiments/phase4/05_rain_city/scene.gvl.json) |
| --- | --- |
| ![薄雾森林](project-genesis/experiments/phase4/04_forest/out_final.png) | ![雨夜城市](project-genesis/experiments/phase4/05_rain_city/out_final.png) |

## 画室里有什么

- **保存可以重画的版本。** 导出 PNG 看结果，导出 GVL 留下图层与种子。支持历史、收藏、评分和版本回滚。
- **试不同的画法。** 从原样切到水墨、木刻或像素等风格，可以继续沿用当前场景。对比效果时固定种子和画幅。
- **选择输入方式。** 可手写 GVL 或用文字规划。宿主提供兼容的本地语音服务时，可把中文语音插入输入框，由你决定何时提交。

## 当前边界

这是 `0.1.0` 实验版，面向程序化插画。随附示例使用设计好的场景。自由描述中的人体结构、手与物体接触、多物体遮挡和透视仍可能出错。项目没有打包通用文生图大模型权重。预设复现只检验渲染路径，无法代表新题材的首轮画质。

[地下车库与开门动作](project-genesis/experiments/round58/README.md)是一项独立的 Blender 实验，需要单独运行脚本。普通画室输入相似描述时不会自动调用该场景。

## 开发与许可

[插件](dsh-genesis/)负责界面和宿主通信，[绘图引擎](project-genesis/src/genesis_engine/)负责场景校验、渲染和风格处理。若已激活上面的 Python 环境且有 Node.js 24，运行 `python tools/verify.py` 可完成离线检查。详见[测试与贡献](CONTRIBUTING.md)。

Genesis Studio 是 [@yhu88474-eng](https://github.com/yhu88474-eng) 独立开发的 DeepSeek Harness 插件。项目自有代码采用 [MIT 许可](LICENSE)。复制或分发软件及其实质性部分时，请保留版权和许可声明。详见[文件来源与隐私说明](docs/PROVENANCE.md)。

欢迎分享用画室创作的作品。如果愿意，可以在作品说明中写上「使用 [Genesis Studio](https://github.com/yhu88474-eng/Genesis-Studio) 创作 · 工具作者 [@yhu88474-eng](https://github.com/yhu88474-eng)」。这项署名完全自愿。
