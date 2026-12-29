# 地下车库 · 人与车门的接触实验

[返回 Genesis Studio](../../../README.md) · [渲染入口](render_round58.py) · [场景脚本](scripts/build_scene.py) · [姿态计算](scripts/pose3d.py)

![车库内的人物与绿色轿车，独立 Blender 实验](renders/final/r58_main_1600x900.png)

*项目保留的 1600 × 900 实验图。普通画室的八个预设不包含这个场景。*

这个脚本把车身、车门铰链、把手和人物放在同一个三维空间里，按把手的位置求解手臂姿态。Blender 生成图像和投影数据，Python 统一处理泛光、色调和颗粒。脚本只覆盖这一类场景，没有自然语言入口。

## 在本机尝试

需另备 Blender 5.x 和[首页](../../../README.md)的 Python 环境。默认使用 macOS 应用路径，其他安装位置通过 `--blender` 指向 Blender 可执行文件。以下命令从仓库根目录执行。首次检查建议降低采样数和分辨率。

```bash
mkdir -p output
python project-genesis/experiments/round58/render_round58.py \
  --width 800 --height 450 --samples 8 \
  --door-angle 80 --color green --side -1 \
  --out output/door.png --raw-out output/door-raw.png \
  --projection-out output/projection.json --metrics-out output/metrics.json
```

对比时只改一项，例如把开门角度调到 60 度，并给四个输出文件换名。观察手掌与把手是否真正接触、脚是否着地、人物是否挡住车门轮廓。姿态数值可以帮助定位问题，仍需检查成图。上面的低采样命令用于预览，画质会与保留图不同。

`output/` 默认不入库。指标中的文件路径可能包含本机信息。
