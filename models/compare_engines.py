"""Runs inside edge-bench:jp6. Same image through the FP32 and the FP16 engine; prints the detections and a simple match
(IoU > 0.5, same class). Not an accuracy evaluation, only a sanity check.   usage: python3 compare_engines.py yolov8s"""
import sys
import numpy as np
from ultralytics import YOLO

model = sys.argv[1]
img = "/work/bus_480p.jpg"


def run(path):
    m = YOLO(path, task="detect")
    r = m.predict(img, imgsz=640, conf=0.25, verbose=False, device=0)[0]
    b = r.boxes
    return b.xyxy.cpu().numpy(), b.conf.cpu().numpy(), b.cls.cpu().numpy().astype(int)


def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0


f32 = run(f"/work/{model}_fp32.engine")
f16 = run(f"/work/{model}_fp16.engine")
print(f"{model}: detections FP32 = {len(f32[1])}, FP16 = {len(f16[1])}  (conf >= 0.25)")
used = set()
for i in np.argsort(-f32[1]):
    best, bj = 0, None
    for j in range(len(f16[1])):
        if j in used or f16[2][j] != f32[2][i]:
            continue
        v = iou(f32[0][i], f16[0][j])
        if v > best:
            best, bj = v, j
    if bj is not None and best > 0.5:
        used.add(bj)
        print(f"  class {f32[2][i]:2d}  FP32 conf {f32[1][i]:.3f}  FP16 conf {f16[1][bj]:.3f}  IoU {best:.3f}")
    else:
        print(f"  class {f32[2][i]:2d}  FP32 conf {f32[1][i]:.3f}  no FP16 match")
for j in range(len(f16[1])):
    if j not in used:
        print(f"  class {f16[2][j]:2d}  only in FP16, conf {f16[1][j]:.3f}")
