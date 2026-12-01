#!/bin/bash
# ONE power log for a whole chain of RPi5 rounds (no gaps between rounds, tolerant to short Wi-Fi/ssh drops).
#   bash session_mac_chain.sh extra c1p d2p d2p1 d1p        (log file extra.csv; round names in chain order)
# Start this first, then `bash chain_rpi5.sh ...` on the Pi. Returns to the prompt by itself when the last round
# is done, or when the next round has not started 30 min after the previous one finished (chain stopped).
# Analysis afterwards:  for r in c1p d2p d2p1 d1p; do bash analyze_round_pi.sh $r extra.csv; done
set -u
NAME=${1:?usage: bash session_mac_chain.sh <logname> <round1> [round2 ...]}; shift
[ $# -ge 1 ] || { echo "give the round names"; exit 1; }
ROUNDS=("$@"); HOST=user@rpi5.local
SSH="ssh -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3"
cd ~/tb && source .venv/bin/activate
[ -s rshunt_rpi5.txt ] || { echo "~/tb/rshunt_rpi5.txt missing"; exit 1; }
RSH=$(cat rshunt_rpi5.txt)
[ -e "$NAME.csv" ] && { echo "$NAME.csv exists already: choose another log name"; exit 1; }
pgrep -f "ina_logger_v2.py --port" > /dev/null && { echo "another logger is still running: pkill -TERM -f 'ina_logger_v2.py --port'"; exit 1; }
PORT=$(ls /dev/cu.usbserial-* 2>/dev/null | head -1)
[ -n "$PORT" ] || { echo "ESP32 not found (ls /dev/cu.usbserial-*)"; exit 1; }
PI=$($SSH "$HOST" 'echo "$(vcgencmd get_throttled | cut -d= -f2) $(timedatectl show -p NTPSynchronized --value) $(ls /dev/hailo0 2>/dev/null)"') \
  || { echo "Pi not reachable over ssh"; exit 1; }
set -- $PI
[ "$1" = 0x0 ] || { echo "Pi get_throttled = $1 (not 0x0): reboot the Pi first"; exit 1; }
[ "$2" = yes ] || { echo "Pi clock not NTP-synchronised yet: wait a minute"; exit 1; }
[ "${3:-}" = /dev/hailo0 ] || echo "WARNING: /dev/hailo0 missing on the Pi (OP2 rounds will fail): power-cycle the Pi"
python3 ina_logger_v2.py --port "$PORT" --out "${NAME}_check" --duration 10 --rshunt-rpi5 "$RSH" < /dev/null > /dev/null 2>&1
awk -F, 'NR>1{n++; if($10<4.5||$10>5.3)b++; if($6%2==1)e++; v+=$10; i+=$9}
         END{printf "check: %d samples, rpi5 V mean %.3f, I mean %.0f mA, out of range %d, read errors %d\n",n,v/n,i/n,b,e; exit (n<4500||b>0||e>0)}' \
    "${NAME}_check.csv" || { echo "CHECK FAILED - fix wiring (GND!) before starting"; exit 1; }
python3 clock_offset.py "$HOST" --label "${NAME}_start" || exit 1
python3 -c "import signal,runpy,sys; signal.signal(signal.SIGINT, signal.default_int_handler); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')" \
    ina_logger_v2.py --port "$PORT" --out "$NAME" --duration $((20 * 3600)) --rshunt-rpi5 "$RSH" < /dev/null > "${NAME}_logger.out" 2>&1 &
LPID=$!
caffeinate -is -w $LPID &
sleep 3
kill -0 $LPID 2>/dev/null || { echo "logger did not start:"; cat "${NAME}_logger.out"; exit 1; }
echo "$(date +%T) logger running (pid $LPID, file $NAME.csv, rshunt_rpi5 $RSH). >>> Start the chain on the Pi now: bash chain_rpi5.sh ${ROUNDS[*]} <<<"
stop_logger() {
  kill -INT $LPID 2>/dev/null
  for i in $(seq 20); do kill -0 $LPID 2>/dev/null || break; sleep 1; done
  kill -0 $LPID 2>/dev/null && kill -TERM $LPID
  wait $LPID 2>/dev/null; tail -2 "${NAME}_logger.out"
}
pi_has() { $SSH "$HOST" "test -e ~/work/runs/blocks/$1" > /dev/null 2>&1; }   # 0 = yes, 1 = no or not reachable
LASTOFF=$(date +%s); FAILS=0
offset_tick() {
  if [ $(( $(date +%s) - LASTOFF )) -ge 600 ]; then
    python3 clock_offset.py "$HOST" --label "${NAME}_mid" > /dev/null 2>&1 || echo "$(date +%T) (offset skipped: Pi not reachable)"
    LASTOFF=$(date +%s)
  fi
}
for idx in "${!ROUNDS[@]}"; do
  r=${ROUNDS[$idx]}; W0=$(date +%s)
  until pi_has "${r}_block_order.txt"; do
    kill -0 $LPID 2>/dev/null || { echo "$(date +%T) LOGGER STOPPED EARLY"; tail -3 "${NAME}_logger.out"; exit 1; }
    [ $(( $(date +%s) - W0 )) -gt 1800 ] && { echo "$(date +%T) round $r did not start within 30 min: chain stopped?"; stop_logger; exit 1; }
    offset_tick; sleep 30
  done
  echo "$(date +%T) round $r started"
  until pi_has "${r}_DONE"; do
    kill -0 $LPID 2>/dev/null || { echo "$(date +%T) LOGGER STOPPED EARLY"; tail -3 "${NAME}_logger.out"; exit 1; }
    offset_tick; sleep 60
  done
  echo "$(date +%T) round $r done"
done
python3 clock_offset.py "$HOST" --label "${NAME}_end"
stop_logger
$SSH "$HOST" "grep -l throttled_changed $(printf '~/work/runs/blocks/%s_*_events.csv ' "${ROUNDS[@]}")" 2>/dev/null && echo "!!! under-voltage in the blocks above"
echo "analysis:  for r in ${ROUNDS[*]}; do bash analyze_round_pi.sh \$r $NAME.csv; done"
echo "=== session $NAME finished ($(date +%T)) ==="
