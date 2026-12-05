---
name: setup-hope-a3-console
description: >-
  Prepare an operator laptop for the HOPE A3 Console in Foxglove without
  moving the robot. Use when setting up Foxglove, the hope Distrobox, ROS 2
  Jazzy, lifecycle helpers, sshd, or the console extension on a new computer,
  or when the user asks for one-time Foxglove or console setup.
---

# Set up the HOPE A3 Console laptop

One-time operator-machine setup. Do not start motion, press console buttons, SSH to the robot, or install packages on the HDU or MDU unless the user asks. Connecting and running is [run-hope-a3-console](../run-hope-a3-console/SKILL.md).

The long command blocks live in [docs/DISTROBOX_SETUP.md](../../../docs/DISTROBOX_SETUP.md), [docs/operations/foxglove_first_hardware_test.md](../../../docs/operations/foxglove_first_hardware_test.md) section 2, and [docs/operations/foxglove_lifecycle.md](../../../docs/operations/foxglove_lifecycle.md). Follow those. This skill is the decisions those docs do not make for a WSL laptop.

## Machine

- Ubuntu on WSL2, Foxglove Desktop on WSLg (`DISPLAY=:0`). The console is a React panel. It does not need WebGL. A hardware-acceleration banner and a broken 3D panel are expected; do not chase WebGL.
- ROS 2 Jazzy only inside Distrobox `hope`. The host has no `/opt/ros/jazzy`.
- `sudo -n` from the agent usually fails. Give the user the install block and wait. Do not invent a Motive NIC address. Leave `HOPE_MOTIVE_INTERFACE_IP` empty until the user supplies one.

## Install

From the repo root, after Distrobox `hope` exists and section 2.2 of the hardware-test doc has built `hope_ws`:

```bash
cd "$HOPE_ROOT"
sudo apt-get install -y openssh-client openssh-server rsync tmux curl netcat-openbsd
sudo systemctl enable --now ssh.service
sudo loginctl enable-linger "$USER"

sudo install -D -o root -g root -m 0755 \
  foxglove/helpers/hope-lifecycle \
  foxglove/helpers/hope_sim2real_control.py \
  foxglove/helpers/hope_sim2real_capture.py \
  /usr/local/libexec/
```

`hope-lifecycle` execs the sim2real scripts from its own directory. All three must sit in `/usr/local/libexec/`. A missing `hope_sim2real_control.py` fails recording later with `python3: can't open file`.

```bash
install -d -m 0700 "$HOME/.config/hope-foxglove"
umask 077
cat > "$HOME/.config/hope-foxglove/lifecycle.env" << EOF
HOPE_ROOT=$HOPE_ROOT
HOPE_LAPTOP_USER=$USER
HOPE_ROBOT_USER=agi
HOPE_MOTIVE_INTERFACE_IP=
EOF
```

Install the marker files and `foxglove/laptop/hope-foxglove-assets.service` as the hardware-test doc says. The asset server listens on `127.0.0.1:8000`.

Install Foxglove Desktop. Build and install `foxglove/extensions/hope-a3-console`. The attended control layout is `foxglove/layouts/model21800_console.json`. Open only `ws://<HDU>:8766` (see the run skill). Do not use the fleet monitor on port 8765 for control.

## Console-only window

`BallYFilterControls` calls `context.layout.addPanel({ type: "3D" })` on mount, so a console-only layout grows a 3D panel. That panel errors with "Error creating WebGL context" on this GPU. Close the 3D panel in the UI. Foxglove cloud-sync overwrites layout JSON while the app is running.

Reinstalling the `.foxe` restores the `addPanel` call. To stop the respawn without editing the repo, replace that one `layout.addPanel` 3D call in the installed `dist/extension.js` with `void 0`. Leave the following state-save expression in place.

## SSH key for the robot

The robot user is `agi`. Install this laptop's ed25519 public key for `agi`. WSL `ssh` cannot reach a Windows Mobile Hotspot (`192.168.137.0/24`). Windows OpenSSH refuses a WSL private key until it is copied to `C:\Users\<user>\.ssh\` and the ACL is limited to the current user. Test with `ssh.exe -i <that-key> -o BatchMode=yes agi@<robot-ip>`.

Do not print passwords. `agi` has passwordless sudo. The agent does not.
