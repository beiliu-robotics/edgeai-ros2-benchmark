#!/bin/bash
# RPi5 stress trial (latency part; power later with the fixed harness) + 720p/1080p feasibility.
#   sudo P=pt1 bash trial_rpi5.sh      (≈ 60 min)
# Blocks: OP1 and OP2, governor performance, no stress / stress, yolov8s 640x480, 5 runs each;
# then feasibility: OP2 and OP1, ondemand, yolov8s 1280x720 + 1920x1080, 1 run each.
set -u
export LC_ALL=C
D=$(dirname "$(readlink -f "$0")")
P=${P:-pt1}
for spec in "OP2 0" "OP2 1" "OP1 0" "OP1 1"; do
  set -- $spec
  BLOCK=${P}_$1_perf_s$2 OP=$1 GOV=performance STRESS=$2 MODELS=yolov8s RES=640x480 REPS=5 bash "$D/runner_rpi5.sh" || echo "block $1 s$2 FAILED"
done
for op in OP2 OP1; do
  BLOCK=${P}_feas_${op}_ondemand OP=$op GOV=ondemand STRESS=0 MODELS=yolov8s RES="1280x720 1920x1080" REPS=1 SETTLE=20 IDLE=20 \
    bash "$D/runner_rpi5.sh" || echo "feas $op FAILED"
done
