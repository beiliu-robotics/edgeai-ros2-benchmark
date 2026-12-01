#!/bin/bash
CAM=$1
AE=$(v4l2-ctl -d $CAM -l | grep -oE "^ *(auto_exposure|exposure_auto) " | tr -d ' ')
EX=$(v4l2-ctl -d $CAM -l | grep -oE "^ *(exposure_time_absolute|exposure_absolute) " | tr -d ' ')
DY=$(v4l2-ctl -d $CAM -l | grep -oE "^ *(exposure_dynamic_framerate|exposure_auto_priority) " | tr -d ' ')
echo "controls: $AE $EX $DY"
v4l2-ctl -d $CAM --set-fmt-video=width=640,height=480,pixelformat=YUYV --set-parm=15 >/dev/null
for d in 0 1; do for e in 450 300 200; do
  v4l2-ctl -d $CAM -c $AE=1 -c $EX=$e ${DY:+-c $DY=$d}
  printf "dyn=%s exp=%s -> " $d $e
  v4l2-ctl -d $CAM --stream-mmap --stream-count=120 2>&1 | grep -oE "[0-9.]+ fps" | tail -1
done; done
