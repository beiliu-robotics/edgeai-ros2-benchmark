#!/bin/bash
# One measurement block on the RPi5 (OP1 = CPU/ORT FP32, OP2 = Hailo-8 INT8), same structure as runner_jetson.sh:
# set governor -> settle -> idle -> [idle with stressor on core 0] -> runs in random order with cooldown -> end idle.
# Events (wall clock + CLOCK_MONOTONIC + temperature + get_throttled) in ~/work/runs/blocks/<BLOCK>_events.csv.
#   sudo BLOCK=pt1_OP2_perf_s0 OP=OP2 GOV=performance STRESS=0 MODELS=yolov8s RES=640x480 REPS=5 bash runner_rpi5.sh
#   DRY=1 ... prints the plan only.
# Variables: OP OP1|OP2, GOV ondemand|performance, STRESS 0|1, MODELS, RES, REPS (3), FRAMES 350, WARMUP 50,
#   SETTLE 60, IDLE 60, GAP (15 ondemand / 45 performance), TJ_MAX 70, SEED, LIVE_EXP 300, POST_STRESS 30,
#   ALLOW_CAM 0 (replay/bench/dds blocks refuse to start while the C922 is plugged in).
# v6 (2026-11-11): live exposure 300; stops the block if get_throttled changes during the block (under-voltage);
#   refuses non-live blocks with the camera plugged in.
set -u
export LC_ALL=C
BLOCK=${BLOCK:?set BLOCK=name}
OP=${OP:-OP2}; GOV=${GOV:-ondemand}; STRESS=${STRESS:-0}
MODELS=${MODELS:-"yolov8s yolov8n"}; RES=${RES:-"640x480 1280x720 1920x1080"}; REPS=${REPS:-3}
FRAMES=${FRAMES:-350}; WARMUP=${WARMUP:-50}; SETTLE=${SETTLE:-60}; IDLE=${IDLE:-60}
GAP=${GAP:-$([ "$GOV" = performance ] && echo 45 || echo 15)}; TJ_MAX=${TJ_MAX:-70}; SEED=${SEED:-$(date +%s)}
DRY=${DRY:-0}
USER_NAME=${SUDO_USER:-${USER:-root}}
WORK=${WORK:-$(getent passwd "$USER_NAME" | cut -d: -f6)/work}
IMG=${IMG:-edge-bench:rpi5}
CAMLINK=${CAMLINK:-/dev/v4l/by-id/usb-046d_C922_Pro_Stream_Webcam_6AF9FCCF-video-index0}
SCENE=${SCENE:-scene10b}
STRESS_CMD="stress-ng --vm 1 --vm-bytes 256M --vm-method write64 --vm-keep"
GOVF=/sys/devices/system/cpu/cpufreq/policy0/scaling_governor
OUT="$WORK/runs/blocks"; mkdir -p "$OUT"
EV="$OUT/${BLOCK}_events.csv"; LOG="$OUT/${BLOCK}.log"
if [ -e "$EV" ] && [ "$DRY" != 1 ]; then echo "$EV exists, choose another BLOCK name"; exit 1; fi
case "$OP" in OP1|OP2) ;; *) echo "OP must be OP1 or OP2"; exit 1;; esac

tj() { awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp; }
thr() { vcgencmd get_throttled 2>/dev/null | cut -d= -f2; }
ev() {
  local w m; w=$(date +%s.%N); m=$(python3 -c 'import time;print(time.monotonic_ns())')
  echo "$w,$m,$1,${2:-},$(tj),$(thr)" >> "$EV"; echo "$(date +%T) $1 ${2:-} (temp $(tj) C, throttled $(thr))" | tee -a "$LOG"
}
STRESS_PID=""
cleanup() {
  [ -n "$STRESS_PID" ] && kill "$STRESS_PID" 2>/dev/null && wait "$STRESS_PID" 2>/dev/null
  pkill -f "stress-ng --vm" 2>/dev/null
  [ "$DRY" = 1 ] || { echo ondemand > $GOVF; chown -R "$USER_NAME" "$WORK/runs" 2>/dev/null; ev block_end; }
}
trap cleanup EXIT
trap 'exit 130' INT TERM

BENCH=${BENCH:-0}; MODE=${MODE:-$([ "$BENCH" = 1 ] && echo bench || echo pipe)}
case "$MODE" in
  bench) CADENCES=${CADENCES:-"cont gap"} ;;
  dds)   CADENCES=dds; MODELS=dds; RES=${SIZES:-"64B 64KB 640x480 1280x720 1920x1080"} ;;
  live)  CADENCES=live; RES=640x480 ;;
  pipe)  CADENCES=pipe ;;
  *) echo "MODE must be pipe, bench, dds or live"; exit 1 ;;
esac
DEV_ARG=""
if [ "$MODE" != live ] && [ "${ALLOW_CAM:-0}" != 1 ] && [ -e "$CAMLINK" ]; then
  echo "C922 is plugged in but MODE=$MODE (replay/bench/dds blocks run without the camera): unplug it or set ALLOW_CAM=1"; [ "$DRY" = 1 ] || exit 1
fi
if [ "$MODE" = live ]; then
  CAMDEV=$(readlink -f "$CAMLINK" 2>/dev/null)
  [ -n "$CAMDEV" ] && [ -e "$CAMDEV" ] || { echo "camera not found at $CAMLINK (MODE=live needs the C922 on the marked port)"; [ "$DRY" = 1 ] || exit 1; }
  DEV_ARG="--device $CAMDEV:/dev/video0"
fi
LIST=$(for r in $(seq 1 "$REPS"); do for m in $MODELS; do for s in $RES; do for c in $CADENCES; do echo "$m $s $r $c"; done; done; done; done \
       | python3 -c "import sys,random; l=[x for x in sys.stdin.read().split('\n') if x]; random.Random($SEED).shuffle(l); print('\n'.join(l))")
echo "block $BLOCK: MODE=$MODE OP=$OP GOV=$GOV STRESS=$STRESS runs=$(echo "$LIST" | wc -l) seed=$SEED gap=$GAP tj_max=$TJ_MAX"
echo "$LIST" | nl
if [ "$DRY" = 1 ]; then exit 0; fi
if [ "$MODE" != dds ]; then
  for m in $MODELS; do
    if [ "$OP" = OP1 ]; then f="$WORK/${m}.onnx"; else f="$WORK/hef/${m}.hef"; fi
    [ -f "$f" ] || { echo "missing $f"; exit 1; }
  done
  for s in $RES; do [ -f "$WORK/frames/${SCENE}_${s}.png" ] || { echo "missing frame ${SCENE}_${s}.png"; exit 1; }; done
fi
echo "wall_s,mono_ns,event,tag,temp_c,throttled" > "$EV"
echo "$LIST" > "$OUT/${BLOCK}_order.txt"
THR0=$(thr)
ev block_start "MODE=$MODE OP=$OP GOV=$GOV STRESS=$STRESS SEED=$SEED FRAMES=$FRAMES"
chkthr() { local t; t=$(thr); [ "$t" = "$THR0" ] || { ev throttled_changed "$THR0 -> $t"; echo "!!! get_throttled changed ($THR0 -> $t): under-voltage/throttling during the block, block stopped" | tee -a "$LOG"; exit 2; }; }

echo "$GOV" > $GOVF; sleep 1
[ "$(cat $GOVF)" = "$GOV" ] || { echo "governor is not $GOV"; exit 1; }
{ cat $GOVF; vcgencmd measure_clock arm; vcgencmd pmic_read_adc EXT5V_V; } >> "$LOG" 2>&1
ev settle_start; sleep "$SETTLE"; ev settle_end
ev idle_start; sleep "$IDLE"; ev idle_end
chkthr
if [ "$STRESS" = 1 ]; then
  taskset -c 0 $STRESS_CMD > "$OUT/${BLOCK}_stress.log" 2>&1 & STRESS_PID=$!
  sleep 2; ev stressor_on "pid=$STRESS_PID"
  ev idle_stress_start; sleep "$IDLE"; ev idle_stress_end
fi

FAILS=0; LAST_END=0
while read -r m s r c; do
  case "$c" in pipe|live|dds) tag="${BLOCK}_${m}_${s}_r${r}" ;; *) tag="${BLOCK}_${m}-${c}_${s}_r${r}" ;; esac; w=${s%x*}; h=${s#*x}
  while [ $(( $(date +%s) - LAST_END )) -lt "$GAP" ]; do sleep 1; done
  n=0; while awk -v t="$(tj)" -v x="$TJ_MAX" 'BEGIN{exit !(t>x)}' && [ $n -lt 40 ]; do sleep 5; n=$((n+1)); done
  [ "$STRESS" = 1 ] && ! kill -0 "$STRESS_PID" 2>/dev/null && { ev stressor_died; exit 1; }
  img="/work/frames/${SCENE}_${s}.png"
  if [ "$OP" = OP1 ]; then be="--backend ultralytics --model /work/${m}.onnx"; prec=fp32
  else be="--backend hailo --model /work/hef/${m}.hef"; prec=int8; fi
  cmd="cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames $FRAMES --warmup-frames $WARMUP --fps 15 \
 $be --image $img --warmup-image $img --width $w --height $h \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=0 \
 --meta block=$BLOCK --meta op=$OP --meta governor=$GOV --meta stress=$STRESS --meta model_name=$m --meta precision=$prec \
 --meta resolution=$s --meta rep=$r --meta scene=$SCENE \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"
  if [ "$c" != pipe ]; then cmd="cd /work/pipeline && python3 bench_infer.py --tag $tag $be \
 --image $img --cadence $c --fps 15 --frames $FRAMES --warmup-frames $WARMUP --cpus 1-3 --freqlog-cpus 0 \
 --meta block=$BLOCK --meta op=$OP --meta governor=$GOV --meta stress=$STRESS --meta model_name=$m --meta precision=$prec \
 --meta resolution=$s --meta rep=$r --meta scene=$SCENE"; fi
  if [ "$c" = live ]; then cmd="cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames $FRAMES --warmup-frames $WARMUP --fps 15 \
 $be --warmup-image /work/frames/${SCENE}_640x480.png --device 0 --width 640 --height 480 --fourcc YUYV \
 --exposure ${LIVE_EXP:-300} --gain 0 --wb-temp 3000 --focus 50 \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=0 \
 --meta block=$BLOCK --meta op=$OP --meta governor=$GOV --meta stress=$STRESS --meta model_name=$m --meta precision=$prec \
 --meta resolution=640x480 --meta rep=$r --meta camera=live_yuyv \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"; fi
  if [ "$c" = dds ]; then cmd="cd /work/pipeline && python3 dds_probe.py --tag $tag --size $s \
 --frames $FRAMES --warmup-frames $WARMUP --fps 15 --pub-cpus 1-3 --sub-cpus 1-3 --freqlog-cpus 0 \
 --meta block=$BLOCK --meta op=$OP --meta governor=$GOV --meta stress=$STRESS --meta rep=$r"; fi
  [ "$MODE" = live ] && cat /proc/interrupts > "$OUT/${tag}_irq_before.txt"
  ev run_start "$tag"
  timeout 400 docker run --rm --network host --ipc=host --device /dev/hailo0 $DEV_ARG -e ROS_DOMAIN_ID=10 -e ROS_LOCALHOST_ONLY=1 \
      -v "$WORK":/work -v /usr/share/hailo-models:/usr/share/hailo-models:ro "$IMG" bash -c "$cmd" >> "$LOG" 2>&1
  rc=$?; ev run_end "$tag rc=$rc"; LAST_END=$(date +%s)
  chkthr
  [ "$MODE" = live ] && cat /proc/interrupts > "$OUT/${tag}_irq_after.txt"
  grep -h -E "L_e2e|loop rate" "$WORK/runs/${tag}_analysis.txt" 2>/dev/null | head -2 | sed "s/^/    /" | tee -a "$LOG"
  if [ $rc -ne 0 ]; then FAILS=$((FAILS+1)); else FAILS=0; fi
  [ $FAILS -ge 3 ] && { ev abort_3_failures; exit 1; }
done <<< "$LIST"

if [ "$STRESS" = 1 ]; then kill "$STRESS_PID"; wait "$STRESS_PID" 2>/dev/null; STRESS_PID=""; ev stressor_off; sleep ${POST_STRESS:-30}; fi
ev end_idle_start; sleep "$IDLE"; ev end_idle_end
chkthr
