#!/bin/bash
# A/B under-voltage test. usage: bash ~/ab_test.sh A   (or B)
TAG=${1:?usage: bash ~/ab_test.sh A|B}
LOG=~/thr_$TAG.log
mark() { echo "### $(date +%T) $*" >> "$LOG"; echo "$(date +%T) $*"; }
: > "$LOG"
( while true; do echo "$(date +%T) $(vcgencmd get_throttled) $(vcgencmd pmic_read_adc EXT5V_V | awk '{print $2}')"; sleep 0.5; done ) >> "$LOG" 2>&1 &
MON=$!
mark "start, uptime $(cut -d' ' -f1 /proc/uptime) s"
mark "idle 60 s"; sleep 60
mark "stress-ng cpu 4, 60 s"; stress-ng --cpu 4 --timeout 60s > /dev/null 2>&1
mark "pause 20 s"; sleep 20
mark "CPU baseline pipeline"
docker run --rm --network host --ipc=host --device /dev/hailo0 -e ROS_DOMAIN_ID=10 -e ROS_LOCALHOST_ONLY=1 -v ~/work:/work -v /usr/share/hailo-models:/usr/share/hailo-models:ro edge-bench:rpi5 bash -c "source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag ab_$TAG --frames 950 --warmup-frames 50 --fps 15 --backend ultralytics --model /work/yolov8s.onnx --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=0 --meta batch=ab_test" > ~/ab_$TAG.out 2>&1
mark "pause 20 s"; sleep 20
mark "end"; kill $MON
echo "--- first samples with a non-zero flag:"
grep -v '^###' "$LOG" | grep -v 'throttled=0x0 ' | head -5
echo "--- lowest EXT5V in each phase:"
awk '/^###/{ph=$0; next} {split($3,a,"="); x=a[2]+0; if(x>0 && (!(ph in m) || x<m[ph])) m[ph]=x} END{for(p in m) print m[p], p}' "$LOG" | sort -k3
tail -3 ~/ab_$TAG.out
