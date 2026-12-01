#!/bin/bash
# Domain 3 stress trial on the Jetson (plan §12.2) + 1080p/720p feasibility check. ≈ 50 min.
#   sudo bash trial_jetson.sh            (from ~/work/pipeline)
# Blocks: OP4 25W locked no-stress / stress, OP3 15W locked no-stress / stress: yolov8s, 640x480, 5 runs each.
# Then feasibility: 25W unlocked, yolov8s, 1280x720 and 1920x1080, 1 run each, no stress.
set -u
D=$(dirname "$(readlink -f "$0")")
P=${P:-tr1}
for spec in "25W 0" "25W 1" "15W 0" "15W 1"; do
  set -- $spec
  BLOCK=${P}_$1_locked_s$2 PM=$1 CLOCKS=locked STRESS=$2 MODELS=yolov8s RES=640x480 REPS=5 bash "$D/runner_jetson.sh" || exit 1
done
BLOCK=${P}_feas_25W_unlocked PM=25W CLOCKS=unlocked STRESS=0 MODELS=yolov8s RES="1280x720 1920x1080" REPS=1 SETTLE=20 IDLE=20 bash "$D/runner_jetson.sh"
