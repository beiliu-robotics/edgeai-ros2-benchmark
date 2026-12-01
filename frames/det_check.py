import glob, sys
from ultralytics import YOLO
m = YOLO('/work/yolov8s_fp16.engine', task='detect')
for p in sorted(glob.glob(sys.argv[1])):
    r = m.predict(p, imgsz=640, conf=0.25, verbose=False)[0]
    print(p, len(r.boxes), [(r.names[int(c)], round(float(s), 2)) for c, s in zip(r.boxes.cls, r.boxes.conf)])
