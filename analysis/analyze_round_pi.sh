#!/bin/bash
# On the logger Mac, after an RPi5 round:   bash analyze_round_pi.sh p1 [power log, default p1.csv]
# Copies the round's events and run files from the Pi, cuts the power trace (channel rpi5), prints one line per config.
set -u
P=${1:?usage: bash analyze_round_pi.sh <round> [power log csv]}; INA=${2:-$P.csv}; HOST=user@rpi5.local
cd ~/tb && source .venv/bin/activate
mkdir -p "${P}_data/runs" "${P}_data/blocks"
scp -q "$HOST:~/work/runs/blocks/${P}_*" "${P}_data/blocks/"
scp -q "$HOST:~/work/runs/${P}_*_meta.json" "$HOST:~/work/runs/${P}_*_camera.csv" "$HOST:~/work/runs/${P}_*_control.csv" "${P}_data/runs/"
grep -l throttled_changed "${P}_data/blocks/"*_events.csv 2>/dev/null && echo "!!! blocks above had under-voltage / throttling"
python3 block_power.py --ina "$INA" --channel rpi5 --blocks "${P}_data/blocks" --runs "${P}_data/runs" \
  --offsets clock_offsets.csv --host "$HOST" --prefix "$P" --out "${P}_power.csv" | grep -E "^INA|^${P}_|!!|missing|no power"
python3 summarize_power.py "${P}_power.csv"
