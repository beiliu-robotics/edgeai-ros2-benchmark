#!/bin/bash
# usage: bash go_round_rpi5.sh p1                     (all 4 blocks)
#        bash go_round_rpi5.sh p3 "OP2:1"             (stress block only)
#        EXTRA="MODE=live REPS=10" bash go_round_rpi5.sh L1p "OP1:0 OP2:0"
# Starts the round in the background (keeps running if ssh disconnects), shows the log, and returns to the
# prompt by itself when the round is finished. Ctrl+C only stops the display.
P=${1:?usage: bash go_round_rpi5.sh <round> [blocks]}
B=${2:-"OP1:0 OP1:1 OP2:0 OP2:1"}
LOG=~/work/runs/${P}_console.log
cd ~/work/pipeline
sudo -v || exit 1
sudo env P="$P" BLOCKS="$B" ${EXTRA:-} nohup bash round_rpi5.sh > "$LOG" 2>&1 &
PID=$!
sleep 2
tail --pid=$PID -n +1 -f "$LOG"
echo "=== round $P finished ($(date +%T)) ==="
grep -h -E "FAILED|abort|ABORT|STOPPED|died|rc=[1-9]|throttled_changed" ~/work/runs/blocks/${P}_*.log ~/work/runs/blocks/${P}_*_events.csv 2>/dev/null || echo "no failed runs, no throttling"
