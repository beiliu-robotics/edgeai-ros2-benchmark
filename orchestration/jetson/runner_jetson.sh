#!/bin/bash
# One measurement block on the Jetson (plan §12): set state -> settle -> idle -> [idle with stressor] -> runs in random
# order with cooldown -> end idle -> restore. Every step is written with wall clock + CLOCK_MONOTONIC to
#   ~/work/runs/blocks/<BLOCK>_events.csv   (for cutting the power trace into idle segments and run windows).
#
#   sudo BLOCK=t1_25W_locked_s0 PM=25W CLOCKS=locked STRESS=0 MODELS="yolov8s" RES="640x480" REPS=5 bash runner_jetson.sh
#   DRY=1 ... prints the plan only.
# Variables (defaults): PM 25W|15W, CLOCKS unlocked|locked, STRESS 0|1, MODELS "yolov8s yolov8n",
#   RES "640x480 1280x720 1920x1080", REPS 3, FRAMES 350 (WARMUP 50 dropped), SETTLE 60, IDLE 60,
#   GAP (min seconds between runs: 15 unlocked / 45 locked), TJ_MAX 65 (wait until tj <= this before a run), SEED.
set -u
export LC_ALL=C
BLOCK=${BLOCK:?set BLOCK=name}
PM=${PM:-25W}; CLOCKS=${CLOCKS:-unlocked}; STRESS=${STRESS:-0}
MODELS=${MODELS:-"yolov8s yolov8n"}; RES=${RES:-"640x480 1280x720 1920x1080"}; REPS=${REPS:-3}
FRAMES=${FRAMES:-350}; WARMUP=${WARMUP:-50}; SETTLE=${SETTLE:-60}; IDLE=${IDLE:-60}
GAP=${GAP:-$([ "$CLOCKS" = locked ] && echo 45 || echo 15)}; TJ_MAX=${TJ_MAX:-65}; SEED=${SEED:-$(date +%s)}
DRY=${DRY:-0}
USER_NAME=${SUDO_USER:-${USER:-root}}
WORK=${WORK:-$(getent passwd "$USER_NAME" | cut -d: -f6)/work}
IMG=${IMG:-edge-bench:jp6}
CAMLINK=${CAMLINK:-/dev/v4l/by-path/platform-3610000.usb-usb-0:2.1:1.0-video-index0}
FRAMEDIR=/work/frames; SCENE=${SCENE:-scene10b}
STRESS_CMD="stress-ng --vm 1 --vm-bytes 256M --vm-method write64 --vm-keep"
OUT="$WORK/runs/blocks"; mkdir -p "$OUT"
EV="$OUT/${BLOCK}_events.csv"; LOG="$OUT/${BLOCK}.log"
if [ -e "$EV" ] && [ "$DRY" != 1 ]; then echo "$EV exists, choose another BLOCK name"; exit 1; fi

tj() { for z in /sys/class/thermal/thermal_zone*; do [ "$(cat $z/type 2>/dev/null)" = tj-thermal ] && { awk '{printf "%.1f", $1/1000}' $z/temp; return; }; done; echo nan; }
ev() {  # event [tag]
  local w m; w=$(date +%s.%N); m=$(python3 -c 'import time;print(time.monotonic_ns())')
  echo "$w,$m,$1,${2:-},$(tj)" >> "$EV"; echo "$(date +%T) $1 ${2:-} (tj $(tj) C)" | tee -a "$LOG"
}
do_() { if [ "$DRY" = 1 ]; then echo "DRY: $*"; else "$@"; fi; }

STRESS_PID=""
cleanup() {
  [ -n "$STRESS_PID" ] && kill "$STRESS_PID" 2>/dev/null && wait "$STRESS_PID" 2>/dev/null
  pkill -f "stress-ng --vm" 2>/dev/null
  [ -n "${EMC_PID:-}" ] && kill "$EMC_PID" 2>/dev/null; pkill -f "tegrastats --interval" 2>/dev/null
  do_ jetson_clocks --restore; do_ nvpmodel -m 1
  [ "$DRY" = 1 ] || chown -R "$USER_NAME" "$WORK/runs" 2>/dev/null
  [ "$DRY" = 1 ] || ev block_end
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# ---- run list in random order (saved) ----
BENCH=${BENCH:-0}; MODE=${MODE:-$([ "$BENCH" = 1 ] && echo bench || echo pipe)}
case "$MODE" in
  bench) CADENCES=${CADENCES:-"cont gap"} ;;
  dds)   CADENCES=dds; MODELS=dds; RES=${SIZES:-"64B 64KB 640x480 1280x720 1920x1080"} ;;
  live)  CADENCES=live; RES=640x480 ;;
  pipe)  CADENCES=pipe ;;
  *) echo "MODE must be pipe, bench, dds or live"; exit 1 ;;
esac
DEV_ARG=""
if [ "$MODE" = live ]; then
  CAMDEV=$(readlink -f "$CAMLINK" 2>/dev/null)
  [ -n "$CAMDEV" ] && [ -e "$CAMDEV" ] || { echo "camera not found at $CAMLINK (MODE=live needs the C922 on the marked port)"; [ "$DRY" = 1 ] || exit 1; }
  DEV_ARG="--device $CAMDEV:/dev/video0"
fi
LIST=$(for r in $(seq 1 "$REPS"); do for m in $MODELS; do for s in $RES; do for c in $CADENCES; do echo "$m $s $r $c"; done; done; done; done \
       | python3 -c "import sys,random; l=sys.stdin.read().split('\n'); l=[x for x in l if x]; random.Random($SEED).shuffle(l); print('\n'.join(l))")
echo "block $BLOCK: MODE=$MODE PM=$PM CLOCKS=$CLOCKS STRESS=$STRESS runs=$(echo "$LIST" | wc -l) seed=$SEED gap=$GAP tj_max=$TJ_MAX"
echo "$LIST" | nl
if [ "$DRY" = 1 ]; then exit 0; fi
if [ "$MODE" != dds ]; then
  for m in $MODELS; do [ -f "$WORK/${m}_fp16.engine" ] || { echo "missing $WORK/${m}_fp16.engine"; exit 1; }; done
  for s in $RES; do [ -f "$WORK/frames/${SCENE}_${s}.png" ] || { echo "missing frame ${SCENE}_${s}.png"; exit 1; }; done
fi
echo "wall_s,mono_ns,event,tag,tj_c" > "$EV"
echo "$LIST" > "$OUT/${BLOCK}_order.txt"
ev block_start "MODE=$MODE PM=$PM CLOCKS=$CLOCKS STRESS=$STRESS SEED=$SEED"

# ---- state ----
nvpmodel -m $([ "$PM" = 15W ] && echo 0 || echo 1) >> "$LOG" 2>&1; sleep 3
nvpmodel -q | head -1 | grep -q "$PM" || { echo "power mode is not $PM"; exit 1; }
if [ "$CLOCKS" = locked ]; then jetson_clocks; else jetson_clocks --restore; fi >> "$LOG" 2>&1
{ nvpmodel -q; jetson_clocks --show; } >> "$LOG" 2>&1
# host-side clock / rail logging (EMC is not readable inside the container), on core 4 (not used by nodes/stressor)
EMCF=/sys/kernel/debug/bpmp/debug/clk/emc/rate
( while :; do echo "$(date +%s.%N),$(cat $EMCF 2>/dev/null)"; sleep 0.5; done ) > "$OUT/${BLOCK}_emc.csv" 2>/dev/null &
EMC_PID=$!; taskset -cp 4 $EMC_PID > /dev/null 2>&1
taskset -c 4 tegrastats --interval 500 --logfile "$OUT/${BLOCK}_tegrastats.log" > /dev/null 2>&1 &
ev settle_start; sleep "$SETTLE"; ev settle_end
ev idle_start; sleep "$IDLE"; ev idle_end
if [ "$STRESS" = 1 ]; then
  taskset -c 0 $STRESS_CMD > "$OUT/${BLOCK}_stress.log" 2>&1 & STRESS_PID=$!
  sleep 2; ev stressor_on "pid=$STRESS_PID"
  ev idle_stress_start; sleep "$IDLE"; ev idle_stress_end
fi

# ---- runs ----
FAILS=0; LAST_END=0
while read -r m s r c; do
  case "$c" in pipe|live|dds) tag="${BLOCK}_${m}_${s}_r${r}" ;; *) tag="${BLOCK}_${m}-${c}_${s}_r${r}" ;; esac; w=${s%x*}; h=${s#*x}
  while [ $(( $(date +%s) - LAST_END )) -lt "$GAP" ]; do sleep 1; done
  n=0; while awk -v t="$(tj)" -v x="$TJ_MAX" 'BEGIN{exit !(t>x)}' && [ $n -lt 40 ]; do sleep 5; n=$((n+1)); done
  [ "$STRESS" = 1 ] && ! kill -0 "$STRESS_PID" 2>/dev/null && { ev stressor_died; exit 1; }
  img="$FRAMEDIR/${SCENE}_${s}.png"
  cmd="source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames $FRAMES --warmup-frames $WARMUP --fps 15 \
 --model /work/${m}_fp16.engine --image $img --warmup-image $img --width $w --height $h \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=5 \
 --meta block=$BLOCK --meta power_mode=$PM --meta clocks=$CLOCKS --meta stress=$STRESS --meta model_name=$m --meta precision=fp16 \
 --meta resolution=$s --meta rep=$r --meta scene=$SCENE --meta op=$([ "$PM" = 15W ] && echo OP3 || echo OP4) \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"
  if [ "$c" != pipe ]; then cmd="cd /work/pipeline && python3 bench_infer.py --tag $tag --backend ultralytics --model /work/${m}_fp16.engine \
 --image $img --cadence $c --fps 15 --frames $FRAMES --warmup-frames $WARMUP --cpus 1-3 --freqlog-cpus 5 \
 --meta block=$BLOCK --meta power_mode=$PM --meta clocks=$CLOCKS --meta stress=$STRESS --meta model_name=$m --meta precision=fp16 \
 --meta resolution=$s --meta rep=$r --meta scene=$SCENE --meta op=$([ "$PM" = 15W ] && echo OP3 || echo OP4)"; fi
  OPN=$([ "$PM" = 15W ] && echo OP3 || echo OP4)
  if [ "$c" = live ]; then cmd="source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag $tag --frames $FRAMES --warmup-frames $WARMUP --fps 15 \
 --model /work/${m}_fp16.engine --warmup-image $FRAMEDIR/${SCENE}_640x480.png --device 0 --width 640 --height 480 --fourcc YUYV \
 --exposure ${LIVE_EXP:-300} --gain 0 --wb-temp 3000 --focus 50 \
 --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=5 \
 --meta block=$BLOCK --meta power_mode=$PM --meta clocks=$CLOCKS --meta stress=$STRESS --meta model_name=$m --meta precision=fp16 \
 --meta resolution=640x480 --meta rep=$r --meta camera=live_yuyv --meta op=$OPN \
 && python3 analyze_run.py --tag $tag > /work/runs/${tag}_analysis.txt"; fi
  if [ "$c" = dds ]; then cmd="source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 dds_probe.py --tag $tag --size $s \
 --frames $FRAMES --warmup-frames $WARMUP --fps 15 --pub-cpus 1-3 --sub-cpus 1-3 --freqlog-cpus 5 \
 --meta block=$BLOCK --meta power_mode=$PM --meta clocks=$CLOCKS --meta stress=$STRESS --meta rep=$r --meta op=$OPN"; fi
  [ "$MODE" = live ] && cat /proc/interrupts > "$OUT/${tag}_irq_before.txt"
  ev run_start "$tag"
  timeout 400 docker run --rm --runtime nvidia --network host --ipc=host --cpuset-cpus=1-3,5 $DEV_ARG -e ROS_DOMAIN_ID=20 -e ROS_LOCALHOST_ONLY=1 \
      -v "$WORK":/work "$IMG" bash -c "$cmd" >> "$LOG" 2>&1
  rc=$?; ev run_end "$tag rc=$rc"; LAST_END=$(date +%s)
  [ "$MODE" = live ] && cat /proc/interrupts > "$OUT/${tag}_irq_after.txt"
  grep -h -E "L_e2e|loop rate" "$WORK/runs/${tag}_analysis.txt" 2>/dev/null | head -2 | sed "s/^/    /" | tee -a "$LOG"
  if [ $rc -ne 0 ]; then FAILS=$((FAILS+1)); else FAILS=0; fi
  [ $FAILS -ge 3 ] && { ev abort_3_failures; exit 1; }
done <<< "$LIST"

if [ "$STRESS" = 1 ]; then kill "$STRESS_PID"; wait "$STRESS_PID" 2>/dev/null; STRESS_PID=""; ev stressor_off; sleep ${POST_STRESS:-30}; fi
ev end_idle_start; sleep "$IDLE"; ev end_idle_end
