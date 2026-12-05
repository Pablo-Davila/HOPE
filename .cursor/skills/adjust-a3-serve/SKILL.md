---
name: adjust-a3-serve
description: >-
  Generate an A3 ping-pong serve timeline from the tested v14 clip by yawing
  the right arm. Use when the user asks to run serve_adjuster.py, adjust a
  serve CSV, set --rotation, --shift, --advance, or --smooth, or write
  pablo_rz= CSV files under a3_runtime/serve/motions.
---

# Adjust an A3 serve

`a3_deploy/a3_deploy_example/scripts/serve_adjuster.py` writes a Runner timeline from the hardware-tested clip `a3p_op3_serve025_smooth_center_v14.csv`. Only the right arm moves, and only during the swing. Waist, neck, left arm, legs, and the return to stand stay on that clip. Do not use `retarget_serve025.py` or `hope-a3-serve generate` for this. Those do not reproduce v14.

Do not use Distrobox. System `python3` does not have MuJoCo. Run from the repo root with the viewer virtualenv:

```bash
apps/a3_mujoco_serve/.venv/bin/python \
  a3_deploy/a3_deploy_example/scripts/serve_adjuster.py \
  --rotation 1
```

Create that environment only if `apps/a3_mujoco_serve/.venv` is missing: `python3 -m venv .venv` inside `apps/a3_mujoco_serve`, then `.venv/bin/python -m pip install -e '.[test]'`. MuJoCo loads only when `--shift` or `--rotation` is nonzero. The model default is `a3_deploy/A3_MuJoCo_Sim/aimrt_mujoco_sim/src/models/bin/cfg/model/a3_pingpong/a3_pingpong.xml`.

## What is kept

The source is a 468-frame, 100 Hz timeline (`time_s` 0 through 4.67, five `PREAMBLE` rows plus `FRAME` rows, joints in radians). Events stay put: `DETACH_TARGET` frame 52, `NOMINAL_CONTACT` frame 78, recovery frame 167. From frame 167 on, every joint is copied from the source. The script refuses to overwrite the source path.

With every adjustment at its default, the output matches the source, including the stored `qd` and `qdd` text. Edited samples recompute those derivatives. Unchanged joint cells keep the original text. Other joints than the seven right-arm joints must stay at a max change of 0.

## Rotation

`--rotation` is one number in [-1, 1]. World yaw about +Z still sends the ball to the robot's left when the degree value is positive. The command sign is the corner: negative is left, positive is right.

- `-1` is the left corner: +10°. The right-arm swing is also delayed 2 frames (20 ms), scaled by how far the command is toward -1, so `--rotation -0.5` delays 1 frame. The ball then meets a flatter part of the stroke, bounces once on the far side, and lands at nearly the same depth as the right corner. A larger leftward angle at the nominal contact lands short and bounces twice on the far side.
- `0` is 0°.
- `1` is the right corner: −17°. No extra timing shift. One bounce on the far side.
- Values in between scale linearly on each side. `--rotation -0.5` is +5°. `--rotation 0.5` is −8.5°.

The delay is added to `--advance`. Halfway between center and either corner, the face also gets a world-Y loft of `12 * |rotation| * (1 - |rotation|)` degrees (3° at ±0.5, 0° at 0 and at ±1). Without it, ±0.5 land short and bounce a second time on the far side. The loft does not change the corner commands. Do not pass a second rotation number. `--rotation 0 0 10` is an error.

## Other flags

- `--shift X Y Z`: racket translation in meters, world frame, faded out before the stand. Default `0 0 0`.
- `--advance N`: pull the right arm earlier by N frames. Negative delays it. The warp is full until frame 110, then fades by frame 167. The built-in left-corner delay is added to this.
- `--smooth S`: 0 keeps the tested right arm. 1 blends it toward a neighbor smooth, only while the swing weight is on. Must be in [0, 1].
- `--source`: defaults to the v14 CSV. The file must have 468 `FRAME` rows and every `q_rad::` column in `SDK_ORDER`.
- `--output`: defaults to `a3_deploy/a3_deploy_example/assets/a3_runtime/serve/motions/pablo_rz=<rotation>.csv`. `<rotation>` is the [-1, 1] value with two decimal places (`1.00`, `-1.00`, `0.50`), not the degree number. Pass a file path, not the motions directory.

The script prints the yaw in degrees, the max right-arm change in radians, the max change of every other joint (expect 0), and the max racket IK position error in meters.

## Check the ball

The CSV has no ball. Replay it with the visualize-a3-serve skill. The toss is computed by the viewer: the ball leaves `left_palm` at `DETACH_TARGET` and is aimed at the paddle 60 ms after `NOMINAL_CONTACT`. Restart the viewer after editing `visualize_serve.py`. A new CSV is picked up by starting a new process.
