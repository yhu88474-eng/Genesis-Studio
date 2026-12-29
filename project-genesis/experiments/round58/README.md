# Garage study · Reaching for a car door

[Home](../../../README.md) · [Entry point](render_round58.py) · [Scene](scripts/build_scene.py) · [Pose](scripts/pose3d.py)

![Figure opening a green sedan in an underground garage](renders/final/r58_main_1600x900.png)

This 1600 × 900 study runs separately from the eight Studio presets. The script places a car, hinge, handle and figure in one 3D coordinate system. It solves the arm pose from the handle position, renders the scene in Blender, then applies bloom, color grading and grain in Python. This script only handles this specific scene family.

## Preview

Use Blender 5.x and the [Python environment](../../../README.md). The default Blender path targets macOS. Set `--blender` to your executable elsewhere. Run this low-sample preview from the repository root.

~~~bash
mkdir -p output
python project-genesis/experiments/round58/render_round58.py \
  --width 800 --height 450 --samples 8 \
  --door-angle 80 --color green --side -1 \
  --out output/door.png --raw-out output/door-raw.png \
  --projection-out output/projection.json --metrics-out output/metrics.json
~~~

Change one parameter, such as the door angle, and use fresh filenames for all four outputs. Compare hand contact, foot placement and door visibility. The low-sample preview differs from the image above. Metrics may contain local paths.

Made a better pose? [Share your comparison](https://github.com/yhu88474-eng/Genesis-Studio/discussions/categories/show-and-tell) and the parameter you changed.
