#!/bin/bash
# Mac: read the ESP32 + INA219 power logger for N seconds and print a short summary.
#   ./run_logger.sh <out_prefix> [seconds]        e.g.  ./run_logger.sh jetson_idle01 30
# Does everything itself: activates the venv, finds the serial port, runs ina_logger.py, prints mean mA / V / mW.
cd "$(dirname "$0")" || exit 1
OUT=${1:?usage: ./run_logger.sh <out_prefix> [seconds]}
DUR=${2:-30}
VENV="$HOME/thesis-benchmark/.venv-power"
if [ ! -f "$VENV/bin/activate" ]; then echo "venv not found: $VENV"; exit 1; fi
source "$VENV/bin/activate"
python3 -c "import serial" 2>/dev/null || { echo "pyserial missing in $VENV: run  pip install pyserial"; exit 1; }
PORT=$(ls /dev/cu.usbserial* 2>/dev/null | head -1)
if [ -z "$PORT" ]; then echo "no /dev/cu.usbserial* found: is the ESP32 USB cable (a data cable) connected?"; exit 1; fi
echo "port $PORT, $DUR s, output $OUT.csv"
python3 ina_logger.py --port "$PORT" --out "$OUT" --duration "$DUR" || exit 1
python3 - "$OUT.csv" <<'PY'
import csv, statistics as s, sys
rows = list(csv.DictReader(open(sys.argv[1])))
print(f"\nsummary of {sys.argv[1]}: {len(rows)} samples")
roles = sorted({k[:-3] for k in rows[0] if k.endswith("_mA")})
for r in roles:
    ok = [x for x in rows if x.get("err", "0") in ("0", "")] or rows
    ma = [float(x[f"{r}_mA"]) for x in ok]; v = [float(x[f"{r}_V"]) for x in ok]; mw = [float(x[f"{r}_mW"]) for x in ok]
    print(f"  {r:8s} mean {s.mean(ma):9.2f} mA  {s.mean(v):7.3f} V  {s.mean(mw):9.1f} mW   (min mA {min(ma):.1f}, max mA {max(ma):.1f})")
print("expected now: only the connected channel (jetson) is meaningful; the others float.")
PY
