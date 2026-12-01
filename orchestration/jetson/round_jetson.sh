#!/bin/bash
# One round of the Domain 3 main matrix on the Jetson: several blocks in random order (plan §12).
#   sudo P=m1 bash round_jetson.sh                                  (all 4 blocks, 5 reps each, unlocked)
#   sudo P=m3 BLOCKS="OP3:1 OP4:1" bash round_jetson.sh             (stress blocks only)
# BLOCKS: OP3 = 15 W, OP4 = 25 W; ":0" no stress, ":1" with 1 vm worker. Inside a block every model x resolution
# x rep runs once, order random (runner_jetson.sh). Writes <P>_block_order.txt at the start and <P>_DONE at the end
# (the Mac session script waits for these).
set -u
export LC_ALL=C
D=$(dirname "$(readlink -f "$0")")
P=${P:?set P=round name, e.g. m1}
BLOCKS=${BLOCKS:-"OP3:0 OP3:1 OP4:0 OP4:1"}; REPS=${REPS:-5}; CLOCKS=${CLOCKS:-unlocked}
MODELS=${MODELS:-"yolov8s yolov8n"}; RES=${RES:-"640x480 1280x720 1920x1080"}
USER_NAME=${SUDO_USER:-${USER:-root}}
WORK=${WORK:-$(getent passwd "$USER_NAME" | cut -d: -f6)/work}
OUT="$WORK/runs/blocks"; mkdir -p "$OUT"
[ -e "$OUT/${P}_block_order.txt" ] && { echo "round $P exists already"; exit 1; }
ORDER=$(echo $BLOCKS | tr ' ' '\n' | shuf)
echo "$ORDER" > "$OUT/${P}_block_order.txt"
echo "$(date +%T) round $P: blocks in order: $(echo $ORDER)"
for b in $ORDER; do
  op=${b%:*}; s=${b#*:}; pm=$([ "$op" = OP3 ] && echo 15W || echo 25W)
  BLOCK=${P}_${op}_${pm}_${CLOCKS}_s${s} PM=$pm CLOCKS=$CLOCKS STRESS=$s MODELS="$MODELS" RES="$RES" REPS=$REPS \
    WORK="$WORK" bash "$D/runner_jetson.sh" || echo "$(date +%T) block $b FAILED"
done
date +%s > "$OUT/${P}_DONE"
chown -R "$USER_NAME" "$WORK/runs" 2>/dev/null
echo "$(date +%T) round $P done"
