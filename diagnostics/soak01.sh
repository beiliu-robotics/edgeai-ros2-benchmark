#!/bin/bash
# 30 min soak + power trace: yolov8s FP16, 25 W locked, test mode.  sudo bash ~/work/soak01.sh
WORK=/home/user/work; TAG=soak01_yolov8s_fp16_25W_locked
restore() { jetson_clocks --restore; nvpmodel -m 1; chown -R user "$WORK/runs"; echo "$(date +%T) restored"; }
trap restore EXIT
echo Y | jetson_clocks --store >/dev/null
nvpmodel -m 1; sleep 3; jetson_clocks; sleep 2
echo "$(date +%T) START $TAG"
docker run --rm -e ROS_DOMAIN_ID=20 -e ROS_LOCALHOST_ONLY=1 --runtime nvidia --network host --ipc=host --cpuset-cpus=1-3,5 -v "$WORK":/work edge-bench:jp6 bash -c "source /opt/ros/humble/setup.bash && cd /work/pipeline && python3 run_pipeline.py --tag $TAG --frames 27050 --warmup-frames 50 --fps 15 --model /work/yolov8s_fp16.engine --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg --pin camera=1-3 --pin perception=1-3 --pin decision=1-3 --pin control=1-3 --pin freqlog=5 --meta power_mode=25W --meta clocks=locked --meta model_name=yolov8s --meta precision=fp16 --meta batch=soak01 && python3 analyze_run.py --tag $TAG > /work/runs/${TAG}_analysis.txt"
echo "$(date +%T) END $TAG exit=$?"
