#!/bin/bash
# Unattended repeatability batch on the RPi5 (test mode: static image, 15 FPS, no camera, no power meter).
#   sudo bash batch_rpi5.sh [REPS=5] [CPU_REPS=3]      (DRY=1 sudo -E bash batch_rpi5.sh -> only prints)
# Configs: governor {performance, ondemand} x { Hailo yolov8s, Hailo yolov8n (REPS each), CPU ONNX yolov8s (CPU_REPS) }.
# Tags: b1_<hailo|cpu>_<model>_<governor>_r<rep>. On exit (also Ctrl+C) the governor is set back to ondemand.
# Needs: image edge-bench:rpi5, ~/work/hef/{yolov8s,yolov8n}.hef, ~/work/yolov8s.onnx, ~/work/bus_480p.jpg, ~/work/pipeline.
set -u
REPS=${1:-5}
CPU_REPS=${2:-3}
DRY=${DRY:-0}
HOME_DIR=$(getent passwd "${SUDO_USER:-${USER:-root}}" | cut -d: -f6)
WORK=${WORK:-$HOME_DIR/work}
IMG=${IMG:-edge-bench:rpi5}
mkdir -p "$WORK/runs"
BLOG="$WORK/runs/batch_rpi5_$(date +%Y%m%d_%H%M).log"
say() { echo "$(date +%T) $*" | tee -a "$BLOG"; }
setgov() { if [ "$DRY" = 1 ]; then echo "DRY: governor $1"; else echo "$1" | tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor > /dev/null; fi; }

restore() {
  say "restoring governor ondemand"
  setgov ondemand
  [ "$DRY" = 1 ] || chown -R "${SUDO_USER:-${USER:-root}}" "$WORK/runs" 2>/dev/null
  say "done, log: $BLOG"
}
trap restore EXIT
trap 'exit 130' INT TERM

temp_c() { vcgencmd measure_temp 2>/dev/null | sed -E "s/temp=([0-9]+).*/\1/"; }

run_one() {  # kind model gov rep
  local kind=$1 model=$2 gov=$3 rep=$4
  local tag="${PFX:-b1}_${kind}_${model}_${gov}_r${rep}"
  local frames=250 backend=hailo mpath="/work/hef/${model}.hef"
  if [ "$kind" = cpu ]; then frames=600; backend=ultralytics; mpath="/work/${model}.onnx"; fi
  [ -f "$WORK${mpath#/work}" ] || { say "SKIP $tag: $mpath missing"; return; }
  local n=0 t
  while t=$(temp_c); [ "${t:-0}" -gt 70 ] && [ $n -lt 20 ]; do say "temp $t C > 70, waiting"; sleep 30; n=$((n+1)); done
  say "START $tag (temp $(temp_c) C, $(vcgencmd get_throttled 2>/dev/null))"
  local cmd="cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames $frames --warmup-frames 50 --fps 15 --backend $backend \
 --model $mpath --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=0 \
 --meta governor=$gov --meta model_name=$model --meta kind=$kind --meta batch=b1 --meta rep=$rep \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"
  if [ "$DRY" = 1 ]; then echo "DRY: docker run $IMG ... $tag"; return; fi
  timeout 300 docker run --rm -e ROS_DOMAIN_ID=10 -e ROS_LOCALHOST_ONLY=1 --network host --ipc=host --device /dev/hailo0 \
      -v "$WORK":/work -v /usr/share/hailo-models:/usr/share/hailo-models:ro "$IMG" bash -c "$cmd" >> "$BLOG" 2>&1
  say "END   $tag exit=$? (temp $(temp_c) C, $(vcgencmd get_throttled 2>/dev/null))"
}

say "batch start, REPS=$REPS, CPU_REPS=$CPU_REPS, work=$WORK"
for gov in performance ondemand; do
  setgov $gov; sleep 2
  say "--- block $gov: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)"
  for rep in $(seq 1 "$REPS"); do
    for model in yolov8s yolov8n; do run_one hailo $model $gov $rep; done
  done
  for rep in $(seq 1 "$CPU_REPS"); do run_one cpu yolov8s $gov $rep; done
done
