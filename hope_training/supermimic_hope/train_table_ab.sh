#!/usr/bin/env bash
# A/B of the whole-body table barrier (TaskCfg.table_penetration).
#
#   ./train_table_ab.sh off            # arm A: baseline, the barrier's weight set to 0 explicitly
#   ./train_table_ab.sh on             # arm B: the barrier at -10 (the TaskCfg default), set explicitly
#   ./train_table_ab.sh on max_iterations=20 save_interval=10   # extra key=value settings apply to the arm
#
# Both arms are the released ft48 recipe (train_ft48.sh: num_envs 4096, batch 2048; peaks at about 9.8 GB, so it
# fits a 12 GB RTX 3060), from scratch with the same seed and iteration count. Only table_penetration differs.
# Both arms log reward/table_penetration, task/table_penetration_tick_rate and task/table_penetration_depth_m to
# metrics.jsonl and TensorBoard (the depth metrics are measured in the off arm too).
# Compare them with evaluate.py under identical options: task/hit_rate, task/table_touch_rate,
# task/table_penetration_tick_rate and task/table_penetration_depth_m.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
arm="${1:?usage: train_table_ab.sh on|off [key=value ...]}"
shift
case "$arm" in
  on) weight=-10.0 ;;
  off) weight=0.0 ;;
  *) echo "arm must be on or off, got $arm" >&2; exit 2 ;;
esac
exec ./train_ft48.sh \
  run_name="table_ab_${arm}" seed=0 max_iterations=6000 \
  task.table_penetration="$weight" \
  "$@"
