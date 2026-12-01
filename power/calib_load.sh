#!/bin/bash
# Shunt calibration load for the RPi5 channel (after the R022 stack-solder): steady phases with known event times.
#   sudo bash calib_load.sh            (≈ 5 min; read the J7-C display ~10 times in each phase and write the values down)
# Phases: idle 60 s -> stress-ng --cpu 4 90 s -> idle 60 s -> stress-ng --cpu 2 90 s -> idle 30 s. Governor performance.
set -u
export LC_ALL=C
U=${SUDO_USER:-$USER}; OUT=$(getent passwd "$U" | cut -d: -f6)/work/runs/calib_$(date +%Y%m%d_%H%M).csv
GOVF=/sys/devices/system/cpu/cpufreq/policy0/scaling_governor
echo performance > $GOVF
echo "wall_s,phase" > "$OUT"
ph() { echo "$(date +%s.%N),$1" >> "$OUT"; echo "$(date +%T) $1   (throttled $(vcgencmd get_throttled | cut -d= -f2), EXT5V $(vcgencmd pmic_read_adc EXT5V_V | cut -d= -f2))"; }
ph idle1_start; sleep 60; ph idle1_end
ph cpu4_start; stress-ng --cpu 4 --timeout 90s > /dev/null 2>&1; ph cpu4_end
ph idle2_start; sleep 60; ph idle2_end
ph cpu2_start; stress-ng --cpu 2 --timeout 90s > /dev/null 2>&1; ph cpu2_end
ph idle3_start; sleep 30; ph idle3_end
echo ondemand > $GOVF
chown "$U" "$OUT"
echo "done: $OUT"
