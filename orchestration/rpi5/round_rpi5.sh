#!/bin/bash
# One round on the RPi5: several blocks in random order (same logic as round_jetson.sh).
#   sudo P=p1 bash round_rpi5.sh                                     (OP1/OP2 x no stress/stress, 5 reps, ondemand)
#   sudo P=p3 BLOCKS="OP2:1" bash round_rpi5.sh                      (OP2 stress block only)
#   sudo P=c1p GOV=performance RES=640x480 REPS=10 bash round_rpi5.sh   (locked control)
#   sudo P=L1p MODE=live BLOCKS="OP1:0 OP2:0" REPS=10 bash round_rpi5.sh
#   sudo P=d2p MODE=bench SETTLE=180 BLOCKS="OP1:0 OP2:0" bash round_rpi5.sh
#   sudo P=d1p MODE=dds BLOCKS="OP2:0" bash round_rpi5.sh            (DDS probe does not use the accelerator)
# BLOCKS: OP1 = CPU (ORT FP32), OP2 = Hailo-8; ":0" no stress, ":1" with 1 vm worker on core 0.
# Frames per run: OP1 pipe/live 1000 (950 measured, decision 2026-11-11), everything else 350 (300 measured).
# Refuses to start unless get_throttled = 0x0 (reboot first). Writes <P>_block_order.txt at the start and
# <P>_DONE at the end (the Mac session script waits for these); a block stopped by under-voltage stops the round.
set -u
export LC_ALL=C
D=$(dirname "$(readlink -f "$0")")
P=${P:?set P=round name, e.g. p1}
BLOCKS=${BLOCKS:-"OP1:0 OP1:1 OP2:0 OP2:1"}; REPS=${REPS:-5}; GOV=${GOV:-ondemand}; MODE=${MODE:-pipe}
MODELS=${MODELS:-"yolov8s yolov8n"}; RES=${RES:-"640x480 1280x720 1920x1080"}
USER_NAME=${SUDO_USER:-${USER:-root}}
WORK=${WORK:-$(getent passwd "$USER_NAME" | cut -d: -f6)/work}
OUT="$WORK/runs/blocks"; mkdir -p "$OUT"
[ -e "$OUT/${P}_block_order.txt" ] && { echo "round $P exists already"; exit 1; }
T=$(vcgencmd get_throttled | cut -d= -f2)
[ "$T" = "0x0" ] || [ "${ALLOW_THR:-0}" = 1 ] || { echo "get_throttled = $T (not 0x0): reboot the Pi and start again"; exit 1; }
[ "$(timedatectl show -p NTPSynchronized --value)" = yes ] || { echo "clock not NTP-synchronised yet (timedatectl): wait a minute"; exit 1; }
ORDER=$(echo $BLOCKS | tr ' ' '\n' | shuf)
echo "$ORDER" > "$OUT/${P}_block_order.txt"
echo "$(date +%T) round $P ($MODE, $GOV): blocks in order: $(echo $ORDER)"
ABORT=0
for b in $ORDER; do
  op=${b%:*}; s=${b#*:}
  if [ "$op" = OP1 ] && { [ "$MODE" = pipe ] || [ "$MODE" = live ]; }; then fr=${FRAMES_OP1:-1000}; else fr=${FRAMES:-350}; fi
  BLOCK=${P}_${op}_${GOV}_s${s} OP=$op GOV=$GOV STRESS=$s MODELS="$MODELS" RES="$RES" REPS=$REPS FRAMES=$fr MODE=$MODE \
    WORK="$WORK" bash "$D/runner_rpi5.sh"
  rc=$?
  if [ $rc -eq 2 ]; then echo "$(date +%T) block $b STOPPED: under-voltage / throttling (round aborted)"; ABORT=1; break; fi
  [ $rc -ne 0 ] && echo "$(date +%T) block $b FAILED (rc=$rc)"
done
date +%s > "$OUT/${P}_DONE"
chown -R "$USER_NAME" "$WORK/runs" 2>/dev/null
[ $ABORT = 1 ] && echo "$(date +%T) round $P ABORTED" || echo "$(date +%T) round $P done"
