#!/bin/bash
# OP2 under-voltage check. usage: bash ~/ab_hailo.sh E
TAG=${1:?usage: bash ~/ab_hailo.sh TAG}
LOG=~/thr_$TAG.log
mark() { echo "### $(date +%T) $*" >> "$LOG"; echo "$(date +%T) $*"; }
run_hailo() {  # $1 = run tag
  docker run --rm --network host --ipc=host --device /dev/hailo0 -e ROS_DOMAIN_ID=10 -e ROS_LOCALHOST_ONLY=1 -v ~/work:/work -v /usr/share/hailo-models:/usr/share/hailo-models:ro edge-bench:rpi5 bash -c "source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag $1 --frames 950 --warmup-frames 50 --fps 15 --backend hailo --model /work/hef/yolov8s.hef --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=0 --meta governor=ondemand --meta model_name=yolov8s --meta precision=int8 --meta batch=ab_hailo" > ~/$1.out 2>&1
}
: > "$LOG"
( while true; do echo "$(date +%T) $(vcgencmd get_throttled) $(vcgencmd pmic_read_adc EXT5V_V | awk '{print $2}')"; sleep 0.5; done ) >> "$LOG" 2>&1 &
MON=$!
mark "start, uptime $(cut -d' ' -f1 /proc/uptime) s"
mark "idle 60 s"; sleep 60
mark "Hailo pipeline"; run_hailo ab_${TAG}_hailo
mark "pause 20 s"; sleep 20
mark "Hailo pipeline + vm stressor core 0"
taskset -c 0 stress-ng --vm 1 --vm-bytes 256M --vm-method write64 --vm-keep > /dev/null 2>&1 &
ST=$!; sleep 5
run_hailo ab_${TAG}_hailo_stress
kill $ST; wait $ST 2>/dev/null
mark "pause 20 s"; sleep 20
mark "end"; kill $MON
echo "--- first samples with a non-zero flag:"
grep -v '^###' "$LOG" | grep -v 'throttled=0x0 ' | head -5
echo "--- lowest EXT5V in each phase:"
awk '/^###/{ph=$0; next} {split($3,a,"="); x=a[2]+0; if(x>0 && (!(ph in m) || x<m[ph])) m[ph]=x} END{for(p in m) print m[p], p}' "$LOG" | sort -k3
for f in ab_${TAG}_hailo ab_${TAG}_hailo_stress; do echo "--- $f"; tail -3 ~/$f.out; done
