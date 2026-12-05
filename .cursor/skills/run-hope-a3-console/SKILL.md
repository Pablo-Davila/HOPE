---
name: run-hope-a3-console
description: >-
  Connect the HOPE A3 Console to the physical robot and run an attended
  Kernel Mode serve. Use when the user asks to connect Foxglove to the HDU,
  open the console, clear the software E-stop, start the system, stand, or
  play a serve on the real robot.
---

# Run the HOPE A3 Console

Laptop setup is [setup-hope-a3-console](../setup-hope-a3-console/SKILL.md). This skill starts from a robot that is already on the network. Do not move the robot until the user asks for the next step. The physical E-stop stays the abort.

Attended serve is Kernel Mode with `a3p_op3_serve025_smooth_center_v14.csv` (468 frames, 100 Hz). Kernel Mode does not start the Planner. It starts Motive and the base-pose relay only when Auto-dock was confirmed on while stopped. After the swing the arms lower for 2.5 s and the robot returns to Stand.

## Reach the robot

Learn the HDU address from the user or the hotspot client list (`hdu`). Do not reuse an old address. WSL cannot route to a Windows Mobile Hotspot. Ping loss does not mean the bridge is down; check TCP `8766`.

SSH from Windows OpenSSH, not from WSL:

```text
ssh.exe -i C:\Users\<user>\.ssh\id_ed25519_hope -o BatchMode=yes agi@ROBOT_IP
```

Pipe remote bash with LF. CRLF makes `bash: $'\r': command not found`. PowerShell has no `<` redirection. On the HDU, ROS is Jazzy and `ROS_DOMAIN_ID=232`. Do not source `/etc/hope-foxglove/network.env`; bare IP lines execute as commands. Read `HOPE_*` from the service environment with `tr '\0' '\n'`.

## Foxglove

Control is `ws://127.0.0.1:8766` only. Port 8765 is the fleet monitor.

```bash
python3 .cursor/skills/run-hope-a3-console/scripts/wsl_foxglove_relay.py ROBOT_IP
```

```text
foxglove://open?ds=foxglove-websocket&ds.url=ws%3A%2F%2F127.0.0.1%3A8766
```

The relay listens in WSL. Windows Python dials back into WSL, then dials the robot. Do not bridge with a Windows process's stdin/stdout. That pipe stalls for about 9 seconds. The console then flips between brown Stand ("same as keyboard s") and orange Start to Serve, because `/hope/runner/alive` must arrive at least every 1.5 s. The robot publishes it every 200 ms. A stall is the laptop path.

A probe must use subprotocol `foxglove.sdk.v1`. `foxglove.websocket.v1` returns 400. After a healthy subscribe, alive gaps stay under 300 ms.

The console extension adds a 3D panel on mount. Close it. WebGL is unavailable. Leave the hardware-acceleration banner.

## Laptop callbacks

The HDU SSH config sends the saved laptop address to `127.0.0.1` port `22222`. Keep that redirect. Point the Host `User` at this laptop user and set:

```text
HOPE_LAPTOP_USER=<this user>
HOPE_LAPTOP_LIFECYCLE_HELPER=/usr/local/libexec/hope-lifecycle
```

in `/etc/hope-foxglove/network.env`. Back up the file first. Restart `hope-lifecycle-supervisor` only. Do not change `config.json` IPs or `ROS_STATIC_PEERS` for a Kernel session. Kernel start skips laptop SSH, the base relay, and the Planner unless Auto-dock is on, in which case it keeps laptop mocap and the base-pose relay and still skips the Planner. The MDU internal address stays `10.42.10.12`.

Forward WSL sshd through the HDU. If `22222` is already listening, test it before killing anything. `WSL_IP` changes.

```text
ssh.exe -i C:\Users\<user>\.ssh\id_ed25519_hope -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o BatchMode=yes -R 127.0.0.1:22222:WSL_IP:22 agi@ROBOT_IP
```

From the HDU, `ssh <user>@<saved-laptop-ip> echo HELPERS_OK` must print on this WSL machine, and both sim2real scripts must be executable in `/usr/local/libexec/`. Replace a stale `hope-mac-operator` host key with the WSL sshd key when it changes.

## Software E-stop

A latched software E-stop makes `/hope/runner` mode commands return without moving. `/hope/safety/reset_software_estop` clears only that latch. It does not move the robot and does not release a vendor or hardware stop. Clear it before Stand. The red button calls `/hope/safety/trigger_estop`. The UI gives up after 5 s, so it can say `service timeout` after the latch is already set. `estop_ready` is false while the latch is held; that text is the latch, not proof the vendor RPC failed.

## Kernel serve

Confirm the robot is supported and the physical E-stop is in reach before each motion step.

1. Lifecycle `STOPPED`, field mode `KERNEL`, v14 CSV selected, software E-stop clear, `agibot_pm` active.
2. `/hope/lifecycle/start`. Wait for `RUNNING` and `START_COMPLETE_RUNNER_PASSIVE`. The robot loses vendor support and starts in `PASSIVE`.
3. `/hope/runner/enter_pd_stand`. Wait for `PD_STAND`.
4. Optional, only after the user asks and only when Auto-dock is on: `/hope/runner/enter_dock` (Reposition). Wait for dock phase `DONE` and mode `PD_STAND`. Stand aborts the walk.
5. `/hope/runner/set_server`. Wait for role `SERVER`.
6. `/hope/runner/prepare_serve`. Wait until serve state is `WAIT_READY_TO_SERVE` and the loading hand has stopped.
7. Ball on the palm, hands clear. `/hope/runner/ready_to_serve`.
8. Wait for serve state `COMPLETE` and mode `PD_STAND`.

`Serve · Play` stays grey until `WAIT_READY_TO_SERVE`. `Ready` stays grey while the role is `SERVER`. Another cycle is Start to Serve again, not Serve · Play.

Do not bypass a capability check. Do not press Runner Passive or Kill All unless the user asks; both can drop support immediately.
