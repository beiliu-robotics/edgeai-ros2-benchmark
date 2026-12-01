#!/bin/bash
# Unattended repeatability batch on the Jetson (test mode: static image, 15 FPS, 250 frames, no camera, no power meter).
#   sudo bash batch_jetson.sh [REPS=5]          (DRY=1 sudo -E bash batch_jetson.sh  -> only prints what it would do)
# Configs: model {yolov8s, yolov8n} x power mode {25W, 15W} x clocks {unlocked, locked}, REPS runs each, models
# interleaved inside a block. Tags: b1_<model>_<pm>_<state>_r<rep>. On exit (also Ctrl+C): clocks restored, 25 W set.
# Needs: image edge-bench:jp6, ~/work/{yolov8s,yolov8n}_fp16.engine, ~/work/bus_480p.jpg, ~/work/pipeline (v1g).
set -u
REPS=${1:-5}
DRY=${DRY:-0}
FAILS=0
HOME_DIR=$(getent passwd "${SUDO_USER:-${USER:-root}}" | cut -d: -f6)
WORK=${WORK:-$HOME_DIR/work}
IMG=${IMG:-edge-bench:jp6}
mkdir -p "$WORK/runs"
BLOG="$WORK/runs/batch_jetson_$(date +%Y%m%d_%H%M).log"
say() { echo "$(date +%T) $*" | tee -a "$BLOG"; }
run() { if [ "$DRY" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }

restore() {
  say "restoring clocks and 25W"
  run jetson_clocks --restore
  run nvpmodel -m 1
  [ "$DRY" = 1 ] || chown -R "${SUDO_USER:-${USER:-root}}" "$WORK/runs" 2>/dev/null
  say "done, log: $BLOG"
}
trap restore EXIT
trap 'exit 130' INT TERM

tj_c() {   # junction temperature in C (integer), 0 if unknown
  for z in /sys/class/thermal/thermal_zone*; do
    if [ "$(cat $z/type 2>/dev/null)" = "tj-thermal" ]; then echo $(( $(cat $z/temp) / 1000 )); return; fi
  done
  echo 0
}

run_one() {  # model pm state rep
  local model=$1 pm=$2 state=$3 rep=$4
  local tag="${PFX:-b1}_${model}_${pm}_${state}_r${rep}"
  if [ ! -f "$WORK/${model}_fp16.engine" ]; then say "SKIP $tag: $WORK/${model}_fp16.engine missing"; return; fi
  local n=0
  while [ "$(tj_c)" -gt 75 ] && [ $n -lt 20 ]; do say "tj $(tj_c) C > 75, waiting"; sleep 30; n=$((n+1)); done
  say "START $tag (tj $(tj_c) C)"
  local cmd="source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames 250 --warmup-frames 50 --fps 15 \
 --model /work/${model}_fp16.engine --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=5 \
 --meta power_mode=$pm --meta clocks=$state --meta model_name=$model --meta batch=${PFX:-b1} --meta precision=fp16 --meta rep=$rep \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"
  if [ "$DRY" = 1 ]; then echo "DRY: docker run $IMG ... $tag"; return; fi
  timeout 300 docker run --rm -e ROS_DOMAIN_ID=20 -e ROS_LOCALHOST_ONLY=1 --runtime nvidia --network host --ipc=host --cpuset-cpus=1-3,5 \
      -v "$WORK":/work "$IMG" bash -c "$cmd" >> "$BLOG" 2>&1
  local rc=$?
  say "END   $tag exit=$rc"
  if [ $rc -ne 0 ]; then FAILS=$((FAILS+1)); else FAILS=0; fi
  if [ $FAILS -ge 3 ]; then say "ABORT: 3 runs in a row failed, see $WORK/runs/${tag}_*.log"; exit 1; fi
}

say "batch start, REPS=$REPS, work=$WORK"
echo Y | run jetson_clocks --store >> "$BLOG" 2>&1
for pm in 25W 15W; do
  mode=1; [ "$pm" = 15W ] && mode=0
  run nvpmodel -m $mode; sleep 5
  if [ "$DRY" != 1 ] && ! nvpmodel -q | head -1 | grep -q "$pm"; then say "ABORT: power mode is not $pm"; exit 1; fi
  for state in unlocked locked; do
    if [ "$state" = locked ]; then run jetson_clocks; else run jetson_clocks --restore; fi
    sleep 3
    [ "$DRY" = 1 ] || { say "--- block $pm $state"; jetson_clocks --show | tail -5 >> "$BLOG"; }
    for rep in $(seq 1 "$REPS"); do
      for model in yolov8s yolov8n; do run_one $model $pm $state $rep; done
    done
  done
  run jetson_clocks --restore
done
