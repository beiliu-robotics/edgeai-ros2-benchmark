#!/bin/bash
# Runs several RPi5 rounds back to back in the background and returns to the prompt when all are finished.
#   bash chain_rpi5.sh live     L1p (OP1+OP2 live, 10 reps) -> L2p (OP2 live + stress, 5 reps)          camera PLUGGED IN
#   bash chain_rpi5.sh main     p1, p2 (all 4 blocks, 5 reps) -> p3..p6 (OP2 stress only, 5 reps)      camera UNPLUGGED
#   bash chain_rpi5.sh extra    c1p (locked control) -> d2p (D2 OP2) -> d2p1 (D2 OP1, cont) -> d1p (D1)  camera UNPLUGGED
#   bash chain_rpi5.sh p3 p4    any list of the round names below (also L1pa = OP2 live, L1pb = OP1 live, p4b = rerun of p4)
# On the Mac at the same time:  for r in <same names>; do bash session_mac_pi.sh $r || break; done
# The chain stops if a round had under-voltage/throttling (round_rpi5.sh aborts it) or did not finish.
spec() {
  case "$1" in
    L1p)  echo 'MODE=live BLOCKS=OP1:0,OP2:0 REPS=10' ;;
    L2p)  echo 'MODE=live BLOCKS=OP2:1 REPS=5' ;;
    L1pa) echo 'MODE=live BLOCKS=OP2:0 REPS=10' ;;
    L1pb) echo 'MODE=live BLOCKS=OP1:0 REPS=10' ;;
    p4b)  echo 'BLOCKS=OP2:1 REPS=5' ;;
    p1|p2) echo 'BLOCKS=OP1:0,OP1:1,OP2:0,OP2:1 REPS=5' ;;
    p3|p4|p5|p6) echo 'BLOCKS=OP2:1 REPS=5' ;;
    c1p)  echo 'GOV=performance RES=640x480 BLOCKS=OP1:0,OP1:1,OP2:0,OP2:1 REPS=10' ;;
    d2p)  echo 'MODE=bench SETTLE=180 BLOCKS=OP2:0 REPS=5' ;;
    d2p1) echo 'MODE=bench CADENCES=cont SETTLE=180 BLOCKS=OP1:0 REPS=5' ;;
    d1p)  echo 'MODE=dds BLOCKS=OP2:0 REPS=5' ;;
    *) return 1 ;;
  esac
}
D=$(dirname "$(readlink -f "$0")")
if [ "${1:-}" != __inner ]; then
  case "${1:-}" in
    live) set -- L1p L2p ;; main) set -- p1 p2 p3 p4 p5 p6 ;; extra) set -- c1p d2p d2p1 d1p ;;
    "") echo "usage: bash chain_rpi5.sh live|main|extra|<rounds...>"; exit 1 ;;
  esac
  for r in "$@"; do spec "$r" > /dev/null || { echo "unknown round $r"; exit 1; }; done
  LOG=~/work/runs/chain_$(date +%m%d_%H%M).log
  sudo -v || exit 1
  sudo nohup bash "$D/chain_rpi5.sh" __inner "$@" > "$LOG" 2>&1 &
  PID=$!
  sleep 2
  tail --pid=$PID -n +1 -f "$LOG"
  echo "=== chain finished ($(date +%T)), log $LOG ==="
  for r in "$@"; do grep -h -E "FAILED|ABORT|rc=[1-9]|throttled_changed" ~/work/runs/blocks/${r}_*.log ~/work/runs/blocks/${r}_*_events.csv 2>/dev/null; done
  grep -q -E "chain stopped" "$LOG" || echo "all rounds finished, no under-voltage"
  exit 0
fi
shift
H=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)
for r in "$@"; do
  S=$(spec "$r"); B=$(echo "$S" | sed -E 's/.*BLOCKS=([^ ]*).*/\1/' | tr , ' '); E=$(echo "$S" | sed -E 's/BLOCKS=[^ ]* ?//')
  sleep ${GAP_ROUNDS:-150}
  echo "=== $(date +%T) round $r: $S"
  env P="$r" BLOCKS="$B" $E bash "$D/round_rpi5.sh"
  [ -e "$H/work/runs/blocks/${r}_DONE" ] || { echo "round $r did not finish: chain stopped"; break; }
  grep -qs throttled_changed "$H"/work/runs/blocks/${r}_*_events.csv && { echo "round $r had under-voltage: chain stopped"; break; }
done
echo "=== $(date +%T) chain finished"
