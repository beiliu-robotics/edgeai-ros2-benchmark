#!/bin/bash
# idle power: 90 s default clocks, 300 s jetson_clocks (no pipeline), 90 s default.  sudo bash ~/work/idle_locked.sh
restore() { jetson_clocks --restore; nvpmodel -m 1; echo "$(date +%T) restored"; }
trap restore EXIT
nvpmodel -m 1; echo Y | jetson_clocks --store >/dev/null
echo "$(date +%T) default idle 90 s"; sleep 90
jetson_clocks; echo "$(date +%T) LOCKED idle 300 s"; jetson_clocks --show | grep -E "GPU|EMC"; sleep 300
jetson_clocks --restore; echo "$(date +%T) default idle 90 s"; sleep 90
echo "$(date +%T) END"
