#!/bin/bash
# On the logger Mac, after a round:   bash analyze_round.sh m2
# Copies the round's events and run files from the Jetson, cuts the power trace, prints one line per config.
set -u
P=${1:?usage: bash analyze_round.sh <round>}; HOST=user@jetson.local
cd ~/tb && source .venv/bin/activate
mkdir -p "${P}_data/runs" "${P}_data/blocks"
scp -q "$HOST:~/work/runs/blocks/${P}_*" "${P}_data/blocks/"
scp -q "$HOST:~/work/runs/${P}_*_meta.json" "$HOST:~/work/runs/${P}_*_camera.csv" "$HOST:~/work/runs/${P}_*_control.csv" "${P}_data/runs/"
python3 block_power.py --ina "$P.csv" --channel jetson --blocks "${P}_data/blocks" --runs "${P}_data/runs" \
  --offsets clock_offsets.csv --host "$HOST" --prefix "$P" --out "${P}_power.csv" | grep -E "^INA|^${P}_|!!|missing|no power"
python3 summarize_power.py "${P}_power.csv"
