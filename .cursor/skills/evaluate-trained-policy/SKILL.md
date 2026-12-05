---
name: evaluate-trained-policy
description: >-
  Evaluate a newly trained A3 hitter policy in closed-loop simulation and
  report runner behavior, planner commands, racket contact, and legal
  landings. Use when the user asks to evaluate a new policy, evaluate a
  newly trained policy, test a checkpoint or export, see if a policy hits
  or lands the ball, or qualify a policy before the robot, even if they
  never say Gate 3.
---

# Evaluate a newly trained policy

This is the closed-loop qualification, also called Gate 3. Read this skill whenever the user wants a new or newly trained hitter policy evaluated, including when they do not say "Gate 3".

It runs in the `hope` distrobox: an exported policy inside the C++ runner, the C++ planner, and a MuJoCo ball. Each launched ball is a **serve** in the report. The robot is the hitter. This does not score the robot's own serve CSV (`apps/a3_mujoco_serve/`). Isaac training metrics are a different check and do not produce this result.

A training checkpoint is not an input. Export first. The pair is `params/deploy.yaml` and `exported/policy.onnx` from the same export. Supported ABIs are `ball_clock_110_v1`, `small_station_112_v1`, and `small_station_324_v1`.

Shipped entry wins over dated docs. Use `./run_gate3.sh`. Do not launch `pp_gate3_rally.sh` or a `pp_gate3_rally_v*.sh` wrapper. The entry clears inherited `PP_*` and `A3_*` variables, so scene YAML is the parameter file.

Run a full simulation only when the user asks to evaluate the policy or run this qualification. `--check` loads the policy and does not start the sim.

## Commands

From the repository root. The script enters `hope` when ROS Jazzy is not already sourced.

Configure install paths once per machine or worktree:

```bash
./run_gate3.sh --configure \
  --runner-dist "$HOPE_ROOT/a3_deploy/a3_deploy_example/dist/a3_deploy_x86_64" \
  --sim-install "$HOPE_ROOT/a3_deploy/A3_MuJoCo_Sim/aimrt_mujoco_sim/cmake-build-gate3-current/install" \
  --hope-ws "$HOPE_ROOT/hope_ws"
```

Load-only, then a headless fixed-home run:

```bash
./run_gate3.sh --policy-dir /absolute/path/to/policy --check
./run_gate3.sh --policy-dir /absolute/path/to/policy --scenario fixed-home --headless
```

`--deploy` and `--onnx` replace `--policy-dir` and must be passed together. `--balls` must be even and at least 26. `--viewer` and `--headless` are mutually exclusive; headless is the default. Installed scenes are `fixed-home` (26) and `fixed-home-100`. One run at a time; a second run is rejected while `/tmp/hope_gate3_unified.lock` is held.

## Scene

Scenes live in `a3_deploy/a3_deploy_example/config/gate3/scenarios/`. Copy one to change a test. Required: `schema_version: 1`, `family: fixed_home`, six `clean_serves`, and a nonempty `rapid_cycle`. Each serve row is table-surface `[x, y, z, vx, vy, vz]`. The planner chooses forehand or backhand.

`timing.flight_s` is the next-ball handoff. The previous ball keeps flying until it rests. `metrics` may set only the `PP_*` keys already present in `fixed-home.yaml`. The hit plane comes from the policy inspection, not the scene.

## Read the result

The run prints a new directory under `a3_deploy/a3_deploy_example/gate3/runs/`. A pass is `run.json` with `certification_pass: true` after a successful exit. That flag is `runner_gate_pass` and `planner_contract_pass` and `physical_ball_pass` in `pp_rally_report.json`.

| File | What to report |
|---|---|
| `pp_rally_report.json` | engages, completions, recovery rate, falls, station and yaw drift, x-lock violations, joint faults, clean vs rapid lanes |
| `pp_physical_ball_report.json` | per ball: racket contact, net contact, `contact_pass`, `landing_pass`, censored flights |
| `pp_planner_cpp_report.json` | planner contract for each flight |
| `pp_gate3_drain_report.json` | every launched ball finished after the last serve |

Contact count, zero falls, or a `--check` result of `prepared` is not a pass. A passing run certifies that policy on that scene in simulation. It does not qualify hardware.
