---
name: visualize-a3-serve
description: >-
  Replay an A3 ping-pong serve in the MuJoCo viewer. Use when the user asks to
  visualize, play, or replay a serve CSV, run visualize_serve.py, or open the
  a3_mujoco_serve viewer, including the validated SDK CSV and Runner timeline
  CSVs such as a3p_op3_serve025_smooth_center_v14.csv.
---

# Visualize an A3 serve

Host-Python MuJoCo viewer. Do not use Distrobox (`hope` or `grasping`). Those boxes are for Isaac and ROS. On WSL2 the window needs a display (WSLg or another working X server).

## Run

From `apps/a3_mujoco_serve`, with that app's virtual environment. System `python3` does not have `a3_serve` or `numpy`.

```bash
cd apps/a3_mujoco_serve
source .venv/bin/activate
python -m a3_serve.visualize_serve <csv>
python -m a3_serve.visualize_serve --visual <csv>
python -m a3_serve.visualize_serve --video <csv>
```

Create the environment only if `.venv` is missing:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
```

`--config` defaults to `config/serve.json`. The default run is headless: one serve, then exit. `--visual` opens the MuJoCo viewer and loops until the window closes, restarting when the ball touches the floor or at the end of the clip if it never does; that window needs a display. `--video` also saves that first serve as a real-time 720p mp4 through ffmpeg. The viewer and the video share one camera, whose vertical field of view is 60% of the model's default. Either way the path images are written once, from the first serve. Restart the process after editing `a3_serve/visualize_serve.py`; a running viewer keeps the old module.

## Which CSV

Pass the path the user named. Do not substitute the other file.

Validated SDK export (degrees, 37 columns, `MotionCsv`):

```bash
python -m a3_serve.visualize_serve assets/validated/serve_policy.csv
```

Plays the serve-config window only: `timing.source_hz` (200), from `stroke_start_frame`, for `0.5 * planner.flight_duration_s` (1.5 s, 300 frames). Strike index is `strike_frame - stroke_start_frame` (12). `MotionCsv.load` rejects any other header or any length other than the validated frame count.

Runner timeline (header starts with `sequence_index`). Current attended clip:

```bash
python -m a3_serve.visualize_serve ../../a3_deploy/a3_deploy_example/assets/a3_runtime/serve/motions/a3p_op3_serve025_smooth_center_v14.csv
```

`load_playback` keeps `row_kind == FRAME` rows and reads `q_rad::<joint>` in `JOINT_NAMES` order. Those values are already radians. Sample rate is `1 / median(diff(time_s))` (100 Hz). A headless run plays that clip once. `--visual` restarts when the ball touches the floor, or at the end of the clip if it never does. The first serve writes two path images at the repo root. `out/serve_<csv-stem>_vertical.png` is the top-down view (`+x` toward the far side, `+y` to the left). `out/serve_<csv-stem>_side.png` is the side view (`+x` toward the far side, `+z` up), with one meter the same length on both axes. `--video` writes `out/serve_<csv-stem>.mp4` from that same serve. The same serve also writes `out/serve_<csv-stem>.json` (4-space indent) with `errors`, `bounces`, `table_exit`, and `trajectory`, and prints each error. Later loops in `--visual` do not write again. A new process replaces those files. Skip the five `PREAMBLE` rows; they have no joint values. A timeline must have one `NOMINAL_CONTACT`, one `DETACH_TARGET` (or `RELEASE`), increasing `time_s`, and every `q_rad::` column.

## What the viewer shows

`a3_serve/visualize_serve.py` pins the robot to the CSV and simulates only the ball.

- The scene hides `gate3_table_visual`, `gate3_table_collision`, and `gate3_net_collision`. The ball hits the serve-scene table.
- `plant_behind_table` lowers the base if the feet are above the floor. An SDK export keeps the keyframe pelvis. A Runner timeline places the pelvis 0.5 m behind the near edge of the serve table (`near_edge_x - 0.5`). The palm toss moves with the robot.
- The ball is not stored in either CSV. An SDK export is a drop aimed at the strike with world velocity `(0, 0, -4)`. A Runner timeline holds the ball on `left_palm` until `DETACH_TARGET`, then tosses it at the paddle face 60 ms after `NOMINAL_CONTACT`. That is the same stroke moment for a centered swing and for either yaw. Aiming at whichever face points nearest the center line meets a negative yaw on the follow-through, where the face has turned back toward the center.
- Each frame is re-pinned (`_pin_robot`) and the base is rewritten after `reset`, because `reset` restores the keyframe.
