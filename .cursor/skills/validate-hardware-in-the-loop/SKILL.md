---
name: validate-hardware-in-the-loop
description: >-
  Run A3 hardware-in-the-loop checks without moving the robot: dry-run
  auto-dock soak on the MDU with synthetic mocap from the HDU, or a closed-loop
  MuJoCo plant when transport allows. Use when the user asks for hardware in
  the loop, HIL, a dock soak, shadow dock, dry-run auto-dock on the robot, or
  to prove the deployed Runner does not crash before attended walking.
---

# Validate hardware-in-the-loop

The robot must not move unless the user explicitly asks for an attended walk. The physical E-stop is the abort. Prefer shipped code over docs. Console connection is [run-hope-a3-console](../run-hope-a3-console/SKILL.md). MuJoCo-only dock acceptance is [test-auto-dock](../test-auto-dock/SKILL.md).

## Choose the check

| Goal | Path | Moves robot? |
| --- | --- | --- |
| Crash / mode / phase soak of the deployed ARM binary | Dry-run soak (default) | No |
| Closed-loop dock performance vs MuJoCo acceptance | Plant HIL on a low-latency host | No (commands go to sim only) |
| Walking, balance, done band on the floor | Attended hardware in [test-auto-dock](../test-auto-dock/SKILL.md) | Yes |

Do not treat a dry-run or plant pass as clearance to press Reposition.

## Hard rules

- No lifecycle start. Do not start, stop, or restart `agibot_pm`.
- No `--planner`. No teleop, Ready, Serve, or gripper release.
- Dry-run soak: pass `--dry-run` / `--no-publish` so joint-command publishers are never registered.
- Plant HIL: Runner config must omit `iceoryx_plugin`; body-drive is ROS 2 only on an isolated domain. Abort if any `/body_drive/*` AimRT row shows iceoryx.
- Launch the binary directly with an explicit `--aimrt-cfg`. `run_a3_pingpong.sh` injects the cfg before `"$@"` and can select iceoryx or start the gripper bridge.
- SSH from Windows OpenSSH, not WSL. Pipe LF scripts with `bash -s`. Reach the MDU by nesting `ssh agi@10.42.10.12` from the HDU. If host-key verification fails for the HDU Wi-Fi IP, use the stored alias (`HostKeyAlias` for the same key).

## Connectivity

Field domain is `232`. HDU↔MDU static peers that work: HDU `ROS_STATIC_PEERS=10.42.10.12`, MDU `ROS_STATIC_PEERS=10.42.10.10`. Export them after sourcing robot/ROS env; `env.sh` can clobber them.

Laptop Wi-Fi through the HDU is too slow for a 500 Hz joint loop (measured ~11 ms RTT vs a 2 ms period). Before any plant HIL:

1. Exchange a test topic on the chosen domain.
2. Measure round trip.
3. Stop and report if discovery fails or RTT cannot support 500 Hz. Do not retune `dock.yaml` to hide lag.

Put the MuJoCo plant on the HDU (or a host on `10.42.10.0/24`) when closed-loop physics is required. Keep the soak driver on the HDU even when the plant is elsewhere.

## Dry-run dock soak (default)

Slot example: `/agibot/a3_deploy_shadow_dock_20261114` (or the current auto-dock package). Needs the binary with `--auto-dock`, `dock/dock.yaml`, `teleop_humanlike`, and `config/a3_aimrt_config.pingpong_ros2body.yaml`.

### Preflight

- Slot binary and configs present.
- No `a3_deploy_onnx_ref_pingpong` already running from that slot.
- HDU↔MDU discovery on domain 232 with the static peers above.
- Exactly one `/a3/base_pose_flat` publisher once the soak driver starts (the driver itself).

### Runner on the MDU

Source `/agibot/software/v0/entry/env/env.sh` and `/opt/ros/jazzy/setup.bash`, then re-export domain and peers. Start with `nohup`, a pid file, and a log:

```text
./a3_deploy_onnx_ref_pingpong \
  --runtime-cfg <slot>/config/a3_runtime_config.pingpong.hitter_pingpong.yaml \
  --aimrt-cfg <slot>/config/a3_aimrt_config.pingpong_ros2body.yaml \
  --gripper-profiles <slot>/tools/gripper_profiles.json \
  --policy-dir <slot>/policy \
  --teleop-policy-dir <slot>/teleop_humanlike \
  --auto-dock --dock-config <slot>/dock/dock.yaml \
  --dry-run --start passive --official-stand
```

Confirm the log shows `publish_enabled=false`, `command publishers disabled`, `publish = DISABLED`, and subscribe success for `/a3/base_pose_flat`. Abort if publishing enables.

### Synthetic mocap and driver on the HDU

Publish schema-2 `/a3/base_pose_flat` (16 doubles): schema 2, valid 1, increasing sequence, source stamp, xyz, quat wxyz, quality in (0,1], flags **47** (bits 0,1,2,3,5), nonzero calibration and world-frame ids. QoS: RELIABLE, KEEP_LAST 10, VOLATILE. Optional 10 ms latency and 1 mm xy noise match the sim acceptance script.

Drive `/hope/runner/control_request_flat` as `[2, request_id, action, 0]` with increasing nonzero `request_id`. Actions: `ENTER_PD_STAND=3`, `ENTER_DOCK=14`. Enter DOCK only from `PD_STAND`.

The teleop entry blend is 2 s (`PpTeleopEntry::kSeconds`). Holds under ~2 s stay in phase `ENTRY` and do not exercise Align. For a real soak:

- Hold near the target `(-0.50, -0.7625, 0)` long enough for ENTRY → SETTLE → DONE.
- Hold ~1.5 m out (any yaw) long enough to leave ENTRY into ALIGN.
- Interpolate a walk-in that should reach DONE.
- Keep reject cases: bad flags, stale stream, start > 3 m.
- Stop mid-DOCK with `ENTER_PD_STAND` (`ACCEPTED_PENDING` / `DOCK_STOP_REQUESTED`).

Abort if any `/hope/runner/state_flat` sample has `publishing != 0`.

### Pass bar

- Runner process stays alive; no segfault/abort in the log.
- Status rate ≥ 495 Hz; `command_fault_latched=0`; `sync_miss=0`.
- At least one trajectory reaches dock result `DONE` after leaving `ENTRY`.
- Reject and stop cases match the shadow contract.
- `publishing` stays 0; joint `measR` / `baseZ` stay at noise.

Write `out/auto_dock_hardware_soak.json` (or the user-named path) with per-case mode/result/phase/elapsed, rate, halts, and process-alive. Example report: `out/auto_dock_hardware_soak.json`.

### Tear down

SIGTERM only the Runner pid and the HDU driver. Do not kill hope-elink, hope-hal, or agibot_roudi. Do not lifecycle-stop or kill-all.

## Plant HIL (closed-loop, no motors)

Use only after the connectivity gate passes.

- Plant: `a3_deploy/A3_MuJoCo_Sim/aimrt_mujoco_sim` with `a3_pingpong_ros2_cfg.yaml` (body-drive on ROS 2). Build in Distrobox `hope` on x86, or cross/native on the HDU if that is the plant host.
- Runner: `a3_aimrt_config.pingpong_hil_ros2.yaml` (ros2 plugin only, no iceoryx). Copy the yaml into the slot; do not rebuild the ARM binary for a config-only change.
- Isolated domain (for example 117), not 232. Before start: no foreign `/body_drive/*_joint_command` subscribers on that domain.
- Schema-2 base from `pp_gate3_sim_mocap.py --allow-uncalibrated-p1-sim` with 10 ms latency and 1 mm noise; frame and target must match `sim_auto_dock_mujoco.py`.
- Driver: `a3_deploy/a3_deploy_example/scripts/hil_auto_dock.py` (seeded resets via `/sim/a3/reset`, PD_STAND then ENTER_DOCK).
- Pass bar: no falls, ≥95% done within 45 s, rate ≥ 495 Hz, no command fault. Compare to the in-process MuJoCo baseline; report large gaps; do not retune `dock.yaml` in the HIL task.
- Watch real joints with the package's read-only iceoryx recorder (`a3_body_drive_debug_record`). Positions must stay at noise.

## What a pass shows

Dry-run soak: the deployed ARM binary on the MDU can enter DOCK, run the dock controller and HumanLike for a full attempt, publish telemetry, and exit without crashing, with motors uncommanded.

Plant HIL: the same binary docks a simulated A3 through real mode gates at MDU timing.

Neither shows real contact, real actuators, or real mocap. Walking remains a separate attended test.
