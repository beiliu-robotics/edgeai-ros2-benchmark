#!/bin/bash
# Power logging for one RPi5 round, on the logger Mac (run from ~/tb):   bash session_mac_pi.sh p1 [max_hours]
# Same as session_mac.sh (Jetson), but: host user@rpi5.local, RPi5 channel checked (4.5-5.3 V), the calibrated
# RPi5 shunt from ~/tb/rshunt_rpi5.txt is passed to the logger, and the Pi must show get_throttled=0x0 and NTP sync.
# Returns to the prompt by itself when the round is finished (or aborted).
set -u
P=${1:?usage: bash session_mac_pi.sh <round> [max_hours]}; MAXH=${2:-6}; HOST=user@rpi5.local
cd ~/tb && source .venv/bin/activate
[ -s rshunt_rpi5.txt ] || { echo "~/tb/rshunt_rpi5.txt missing: do the shunt calibration first"; exit 1; }
RSH=$(cat rshunt_rpi5.txt)
pgrep -f "ina_logger_v2.py --port" > /dev/null && { echo "another logger is still running: pkill -TERM -f 'ina_logger_v2.py --port'"; exit 1; }
PORT=$(ls /dev/cu.usbserial-* 2>/dev/null | head -1)
[ -n "$PORT" ] || { echo "ESP32 not found (ls /dev/cu.usbserial-*)"; exit 1; }
PI=$(ssh -o ConnectTimeout=10 "$HOST" 'echo "$(vcgencmd get_throttled | cut -d= -f2) $(timedatectl show -p NTPSynchronized --value)"') \
  || { echo "Pi not reachable over ssh"; exit 1; }
set -- $PI
[ "$1" = 0x0 ] || { echo "Pi get_throttled = $1 (not 0x0): reboot the Pi first"; exit 1; }
[ "$2" = yes ] || { echo "Pi clock not NTP-synchronised yet: wait a minute"; exit 1; }
python3 ina_logger_v2.py --port "$PORT" --out "${P}_check" --duration 10 --rshunt-rpi5 "$RSH" < /dev/null > /dev/null 2>&1
awk -F, 'NR>1{n++; if($10<4.5||$10>5.3)b++; if($6%2==1)e++; v+=$10; i+=$9}
         END{printf "check: %d samples, rpi5 V mean %.3f, I mean %.0f mA, out of range %d, read errors %d\n",n,v/n,i/n,b,e; exit (n<4500||b>0||e>0)}' \
    "${P}_check.csv" || { echo "CHECK FAILED - fix wiring (GND!) before starting"; exit 1; }
python3 clock_offset.py "$HOST" --label "${P}_start" || exit 1
python3 -c "import signal,runpy,sys; signal.signal(signal.SIGINT, signal.default_int_handler); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')" \
    ina_logger_v2.py --port "$PORT" --out "$P" --duration $((MAXH * 3600)) --rshunt-rpi5 "$RSH" < /dev/null > "${P}_logger.out" 2>&1 &
LPID=$!
caffeinate -is -w $LPID &
sleep 3
kill -0 $LPID 2>/dev/null || { echo "logger did not start:"; cat "${P}_logger.out"; exit 1; }
echo "$(date +%T) logger running (pid $LPID, file $P.csv, rshunt_rpi5 $RSH). >>> Start the round on the Pi now. <<<"
W0=$(date +%s)
until ssh -o ConnectTimeout=10 "$HOST" "test -e ~/work/runs/blocks/${P}_block_order.txt" 2>/dev/null; do
  [ $(( $(date +%s) - W0 )) -gt 1800 ] && { echo "$(date +%T) round $P did not start within 30 min: stopping the logger"; kill -INT $LPID; sleep 5; kill -TERM $LPID 2>/dev/null; exit 1; }
  sleep 30
done
echo "$(date +%T) round $P started on the Pi"
LASTOFF=$(date +%s)
until ssh -o ConnectTimeout=10 "$HOST" "test -e ~/work/runs/blocks/${P}_DONE" 2>/dev/null; do
  kill -0 $LPID 2>/dev/null || { echo "$(date +%T) LOGGER STOPPED EARLY"; tail -3 "${P}_logger.out"; exit 1; }
  if [ $(( $(date +%s) - LASTOFF )) -ge 600 ]; then python3 clock_offset.py "$HOST" --label "${P}_mid" > /dev/null; LASTOFF=$(date +%s); fi
  sleep 60
done
echo "$(date +%T) round $P done on the Pi"
python3 clock_offset.py "$HOST" --label "${P}_end"
kill -INT $LPID
for i in $(seq 20); do kill -0 $LPID 2>/dev/null || break; sleep 1; done
kill -0 $LPID 2>/dev/null && { echo "logger did not stop on SIGINT, sending TERM"; kill -TERM $LPID; }
wait $LPID 2>/dev/null
tail -2 "${P}_logger.out"
ssh -o ConnectTimeout=10 "$HOST" "grep -l throttled_changed ~/work/runs/blocks/${P}_*_events.csv" 2>/dev/null && echo "!!! under-voltage during this round (see the files above)"
echo "=== session $P finished ($(date +%T)) ==="
