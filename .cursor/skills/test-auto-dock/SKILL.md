---
name: test-auto-dock
description: >-
  Test, simulate, replay, or tune A3 auto-dock. Use when the user asks to run
  the MuJoCo dock trial, the headless acceptance sweep, a visual replay, a
  dock video, or to read dock JSON, including sim_auto_dock_mujoco.py and
  dock.yaml.
---

# Test auto-dock

The controller under test is `PpDockController` in `dock.yaml`. The MuJoCo script calls that same object through the runner probe. Console connection and the attended serve order are in [run-hope-a3-console](../run-hope-a3-console/SKILL.md). Do not move the robot until the user asks. The physical E-stop is the abort.

Run the simulator inside Distrobox `hope`, from the repository root. The probe build needs the pinned ONNX Runtime from `setup_a3_env.sh`.

## Build the probe

```bash
distrobox enter hope -- bash a3_deploy/a3_deploy_example/scripts/build_runner_transition_probe.sh /tmp/hope_runner_transition_probe.so
```

The dock controller is header-only. The probe already links yaml-cpp, so this script does not need another source file.

## Headless acceptance

Default spawn is a ±2 m box around the serve pose and a full turn. Poses with pelvis x ≥ 0, and stand poses that intersect the table, are redrawn. The pass bar is no falls and at least 95% inside the done tolerance within the 45 s budget. Time is reported, not capped at 15 s.

```bash
distrobox enter hope -- python3 a3_deploy/a3_deploy_example/scripts/sim_auto_dock_mujoco.py \
  --mode headless --trials 50 --seed 1 \
  --mocap-latency-ms 10 --mocap-noise-mm 1 \
  --json-out out/auto_dock_acceptance.json \
  --library /tmp/hope_runner_transition_probe.so
```

## Visual and video

```bash
distrobox enter hope -- python3 a3_deploy/a3_deploy_example/scripts/sim_auto_dock_mujoco.py \
  --mode visual --trials 1 --seed 1 --library /tmp/hope_runner_transition_probe.so
```

`--video` records with an offscreen renderer and ffmpeg in either mode. With no path, the file is `out/auto_dock_<seed>.mp4`. Headless recording expects `MUJOCO_GL=egl`, which the script sets. `ffmpeg` must be on `PATH` inside the `hope` container.

## Read the JSON

Each trial has `initial`, `target`, and `final` poses (`x`, `y`, `yaw_deg`). `final` is after the stand exit hold. `docked_position_error_m` and `docked_yaw_error_deg` are the controller error at `done` or `failed`, before that hold. The trial also has `position_error_m`, `yaw_error_deg`, `time_s`, `attempts`, `fell`, `max_tilt_rad`, `min_pelvis_height_m`, `result`, and `reason`. `success` means it did not fall and the controller reported `done`.

The summary has `success_rate`, `falls`, `time_s_p50`, `time_s_p95`, and the p95 position and yaw error of the successful trials. Exit code 1 means a fall or a success rate below `--min-success` (default 0.95).

Gains and the yaw-priority gate are in `dock.yaml`. Change that file and rerun the same command. Do not treat a passing sweep as hardware qualification.

## Attended hardware

Short moves first: about 10 cm and 5 deg, then wider. Keep the physical E-stop in reach. Auto-dock must already be confirmed `on` while stopped, so Kernel start brings up mocap and the base relay. Press Reposition only when asked. Stand aborts the walk and waits for the feet. After Start to Serve, log the pelvis pose at `WAIT_READY_TO_SERVE` and update `dock.yaml` if that stance moved the pelvis.
