#!/bin/bash
# usage: bash go_round.sh m2                      (all 4 blocks)
#        bash go_round.sh m3 "OP3:1 OP4:1"        (stress blocks only)
# Starts the round in the background (keeps running if ssh disconnects), shows the log,
# and returns to the prompt by itself when the round is finished. Ctrl+C only stops the display.
P=${1:?usage: bash go_round.sh <round> [blocks]}
B=${2:-"OP3:0 OP3:1 OP4:0 OP4:1"}
LOG=~/work/runs/${P}_console.log
cd ~/work/pipeline
sudo -v || exit 1
sudo P="$P" BLOCKS="$B" nohup bash round_jetson.sh > "$LOG" 2>&1 &
PID=$!
sleep 2
tail --pid=$PID -n +1 -f "$LOG"
echo "=== round $P finished ($(date +%T)) ==="
grep -h -E "FAILED|abort|died|rc=[1-9]" ~/work/runs/blocks/${P}_*.log 2>/dev/null || echo "no failed runs"
