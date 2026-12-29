# 文件来源与隐私说明

[项目首页](../README.md) · [许可](../LICENSE) · [如何贡献](../CONTRIBUTING.md)

## 这个源码包包含什么

| 内容 | 来源及用途 |
| --- | --- |
| [插件](../dsh-genesis/)与[引擎](../project-genesis/src/genesis_engine/) | Genesis 项目的 JavaScript 宿主扩展与 Python 绘制代码。项目自有源码和配套文档采用 MIT 许可。 |
| [八个预设](../project-genesis/experiments/phase4/) | 项目自带的 GVL 场景和对应的渲染图。每份 `scene.gvl.json` 对应同目录的 `out_final.png`。 |
| [风格缩略图](../dsh-genesis/docs/style_thumbs/) | 项目内置手表场景的风格预览，供画室选择画法。 |
| [数据文件](../project-genesis/data/) | `reference_pack.json` 保存绘画建议。`round7_quality_model.json`、`round13_tone_model.json` 和 `round14_stroke_prior.json` 保存评分参数、亮度回归参数及笔触方向统计。 |
| [Blender 实验](../project-genesis/experiments/round58/) | 项目脚本构建的车库、人物与车门场景，以及一张已有实验图。 |

此包未附训练参考原图、私人历史库或完整训练流水线，无法仅用这些文件重建历次训练或验证留出集独立性。未包含第三方模型权重、第三方软件安装包或账号凭据。NumPy、Pillow、Blender 和 DeepSeek Harness 分别遵循自身的许可及使用条款。

## 数据经过哪里

- **命令行和直接渲染预设**使用本机引擎。插件默认把图像、描述、版本和状态写入 `project-genesis/experiments/phase8/plugin-data/`，可用 `dataDir` 指向单独目录。
- **文字规划**可以把输入和规划上下文发送给宿主提供的模型服务，可能产生账号费用。机密内容请留在本地编辑流程中。
- **语音输入**依赖宿主提供的本地中文转写。插入的文字在你提交生成后可能进入文字规划流程。
- **问题反馈**请优先分享最小的可公开场景、软件版本和已脱敏的报错。不要上传未经检查的历史、配置、录音、日志、私有素材或含个人路径的指标文件。

## 分享前

[忽略规则](../.gitignore)覆盖默认运行目录和常见本地文件。手动拖拽上传时仍需检查文件清单。使用干净的源码副本，单独保存自己的作品。请保留现有版权与许可声明。若新增第三方内容，请注明来源、作者、许可及允许再分发的依据。
