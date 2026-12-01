#!/bin/bash
# FP16 TensorRT engine build for the thesis (Jetson host).
#   sudo bash ~/work/build_engine.sh yolov8s      (then the same for yolov8n)
# Builds ~/work/<model>_fp16.engine from ~/work/<model>.pt in the separate folder ~/work/build_fp16/<model>.
# Never overwrites an existing file. Builds at 25 W with locked clocks, restores the clocks afterwards.
set -u
M=${1:?usage: sudo bash build_engine.sh yolov8s|yolov8n}
USER_NAME=${SUDO_USER:-${USER:-root}}
HOME_DIR=$(getent passwd "$USER_NAME" | cut -d: -f6)
WORK=${WORK:-$HOME_DIR/work}
IMG=${IMG:-edge-bench:jp6}
D=$WORK/build_fp16/$M
[ -f "$WORK/$M.pt" ] || { echo "missing $WORK/$M.pt"; exit 1; }
[ -f "$WORK/build_engine.py" ] || { echo "missing $WORK/build_engine.py (copy it next to this script)"; exit 1; }
[ ! -e "$WORK/${M}_fp16.engine" ] || { echo "$WORK/${M}_fp16.engine already exists, not overwriting"; exit 1; }
mkdir -p "$D"
cp -n "$WORK/$M.pt" "$D/$M.pt"
LOG="$D/build_$(date +%Y%m%d_%H%M).log"
say() { echo "$(date +%T) $*" | tee -a "$LOG"; }

restore() {
  say "restoring clocks and 25 W"
  jetson_clocks --restore
  nvpmodel -m 1
  chown -R "$USER_NAME" "$WORK/build_fp16" 2>/dev/null
  say "done, log: $LOG"
}
trap restore EXIT
trap 'exit 130' INT TERM

echo Y | jetson_clocks --store >> "$LOG" 2>&1
nvpmodel -m 1; sleep 3
jetson_clocks
sleep 2
NVP=$(nvpmodel -q | tr '\n' ' ')
CLK=$(jetson_clocks --show | tr '\n' ';')
L4T=$(head -1 /etc/nv_tegra_release)
say "state: $NVP"
say "clocks: $CLK"
say "building FP16 engine for $M (quantize=16) ..."

docker run --rm --runtime nvidia -e YOLO_AUTOINSTALL=false -e NVP="$NVP" -e CLK="$CLK" -e L4T="$L4T" \
    -v "$WORK":/work -w "/work/build_fp16/$M" "$IMG" python3 /work/build_engine.py "$M" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -ne 0 ] || [ ! -f "$D/$M.engine" ]; then say "BUILD FAILED (exit $rc), see $LOG"; exit 1; fi
cp -n "$D/$M.engine" "$WORK/${M}_fp16.engine"
chown "$USER_NAME" "$WORK/${M}_fp16.engine" 2>/dev/null
say "engine: $WORK/${M}_fp16.engine"
sha256sum "$WORK/${M}_fp16.engine" | tee -a "$LOG"
ls -l "$WORK/${M}_fp16.engine" | tee -a "$LOG"
