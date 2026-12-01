#!/bin/bash
# Power logging for one Jetson round, on the logger Mac (run from ~/tb):   bash session_mac.sh m2 [max_hours]
# 10 s wiring check -> clock offset -> logger in background (Mac kept awake) -> waits for the round on the Jetson
# (clock offset every 10 min) -> clock offset at the end -> stops the logger -> returns to the prompt.
set -u
P=${1:?usage: bash session_mac.sh <round> [max_hours]}; MAXH=${2:-4}; HOST=user@jetson.local
cd ~/tb && source .venv/bin/activate
pgrep -f "ina_logger_v2.py --port" > /dev/null && { echo "another logger is still running: pkill -TERM -f 'ina_logger_v2.py --port'"; exit 1; }
PORT=$(ls /dev/cu.usbserial-* 2>/dev/null | head -1)
[ -n "$PORT" ] || { echo "ESP32 not found (ls /dev/cu.usbserial-*)"; exit 1; }
python3 ina_logger_v2.py --port "$PORT" --out "${P}_check" --duration 10 < /dev/null > /dev/null 2>&1
awk -F, 'NR>1{n++; if($15<18||$15>20.5)b++; if($6!=0)e++; v+=$15}
         END{printf "check: %d samples, jetson V mean %.2f, out of range %d, read errors %d\n",n,v/n,b,e; exit (n<4500||b>0||e>0)}' \
    "${P}_check.csv" || { echo "CHECK FAILED - fix wiring (GND!) before starting"; exit 1; }
python3 clock_offset.py "$HOST" --label "${P}_start" || exit 1
# background jobs of a script ignore SIGINT; the wrapper restores it so the logger can stop cleanly
python3 -c "import signal,runpy,sys; signal.signal(signal.SIGINT, signal.default_int_handler); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')" \
    ina_logger_v2.py --port "$PORT" --out "$P" --duration $((MAXH * 3600)) < /dev/null > "${P}_logger.out" 2>&1 &
LPID=$!
caffeinate -is -w $LPID &
sleep 3
kill -0 $LPID 2>/dev/null || { echo "logger did not start:"; cat "${P}_logger.out"; exit 1; }
echo "$(date +%T) logger running (pid $LPID, file $P.csv). >>> Start the round on the Jetson now. <<<"
until ssh -o ConnectTimeout=10 "$HOST" "test -e ~/work/runs/blocks/${P}_block_order.txt" 2>/dev/null; do sleep 30; done
echo "$(date +%T) round $P started on the Jetson"
LASTOFF=$(date +%s)
until ssh -o ConnectTimeout=10 "$HOST" "test -e ~/work/runs/blocks/${P}_DONE" 2>/dev/null; do
  kill -0 $LPID 2>/dev/null || { echo "$(date +%T) LOGGER STOPPED EARLY"; tail -3 "${P}_logger.out"; exit 1; }
  if [ $(( $(date +%s) - LASTOFF )) -ge 600 ]; then python3 clock_offset.py "$HOST" --label "${P}_mid" > /dev/null; LASTOFF=$(date +%s); fi
  sleep 60
done
echo "$(date +%T) round $P done on the Jetson"
python3 clock_offset.py "$HOST" --label "${P}_end"
kill -INT $LPID
for i in $(seq 20); do kill -0 $LPID 2>/dev/null || break; sleep 1; done
kill -0 $LPID 2>/dev/null && { echo "logger did not stop on SIGINT, sending TERM"; kill -TERM $LPID; }
wait $LPID 2>/dev/null
tail -2 "${P}_logger.out"
echo "=== session $P finished ($(date +%T)) ==="
