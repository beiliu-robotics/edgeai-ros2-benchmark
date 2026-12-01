#!/usr/bin/env python3
"""Check replay frames: do all three sizes give the same detections, all well above the threshold?

Uses the same backends and thresholds as the pipeline (conf 0.25, IoU 0.7; Hailo: HEF on-chip NMS + host filter 0.25).
Run inside the edge-bench container from /work/pipeline (hailo_backend.py must be next to it for Hailo).

  Jetson:  python3 frame_check.py --backend ultralytics --model /work/yolov8s_fp16.engine /work/frames/scene2b_*.png
  RPi5 CPU: python3 frame_check.py --backend ultralytics --model /work/yolov8s.onnx /work/frames/scene2b_*.png
  RPi5 Hailo: python3 frame_check.py --backend hailo --model /work/hef/yolov8s.hef /work/frames/scene2b_*.png

PASS when (1) every detection (score >= 0.25) has score >= --min-score (default 0.5) and
(2) the per-class counts are identical in all images. Optional --json writes the full result.
"""
import argparse
import collections
import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

COCO = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
        "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
        "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
        "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
        "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
        "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
        "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard",
        "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
        "teddy bear", "hair drier", "toothbrush"]


class UltralyticsBackend:          # same call as perception_node.UltralyticsBackend
    def __init__(self, path, conf=0.25, iou=0.7):
        from ultralytics import YOLO
        self.model = YOLO(path, task="detect")
        self.conf, self.iou = conf, iou

    def predict(self, img):
        r = self.model.predict(img, conf=self.conf, iou=self.iou, verbose=False)[0]
        b = r.boxes
        out = []
        for (x1, y1, x2, y2), c, k in zip(b.xyxy.cpu().numpy(), b.conf.cpu().numpy(), b.cls.cpu().numpy()):
            out.append(((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, float(c), float(k)))
        return out

    def close(self):
        pass


class HailoWrap:
    def __init__(self, path, conf=0.25):
        from hailo_backend import HailoBackend
        self.b = HailoBackend(path, conf=conf)

    def predict(self, img):
        return self.b.predict(img)[0]

    def close(self):
        self.b.close()


def evaluate(results, min_score):
    """results: {image: [(cx,cy,w,h,score,cls), ...]} -> (pass, reasons, per-image class counts)"""
    reasons = []
    counts = {}
    for img, dets in results.items():
        c = collections.Counter(COCO[int(d[5])] for d in dets)
        counts[img] = dict(sorted(c.items()))
        low = [(COCO[int(d[5])], round(d[4], 3)) for d in dets if d[4] < min_score]
        if low:
            reasons.append(f"{os.path.basename(img)}: below {min_score}: {low}")
        if not dets:
            reasons.append(f"{os.path.basename(img)}: no detections")
    if len({json.dumps(v) for v in counts.values()}) > 1:
        reasons.append("class counts differ between images")
    return not reasons, reasons, counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--backend", choices=["ultralytics", "hailo"], required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--min-score", type=float, default=0.5)
    ap.add_argument("--json")
    a = ap.parse_args()
    be = UltralyticsBackend(a.model, a.conf) if a.backend == "ultralytics" else HailoWrap(a.model, a.conf)
    results = {}
    for p in a.images:
        img = cv2.imread(p)
        if img is None:
            raise SystemExit(f"cannot read {p}")
        be.predict(img)                      # first call: warm-up
        dets = sorted(be.predict(img), key=lambda d: -d[4])
        results[p] = dets
        print(f"\n{os.path.basename(p)}  {img.shape[1]}x{img.shape[0]}  {len(dets)} detections")
        for cx, cy, w, h, s, k in dets:
            print(f"  {COCO[int(k)]:14s} {s:.3f}  centre ({cx:.0f},{cy:.0f})  size {w:.0f}x{h:.0f}")
    be.close()
    ok, reasons, counts = evaluate(results, a.min_score)
    print("\nclass counts:")
    for p, c in counts.items():
        print(f"  {os.path.basename(p):28s} {c}")
    print("\nRESULT:", "PASS" if ok else "FAIL")
    for r in reasons:
        print("  -", r)
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"backend": a.backend, "model": a.model, "conf": a.conf, "min_score": a.min_score,
                       "pass": ok, "reasons": reasons, "counts": counts,
                       "detections": {p: [list(map(float, d)) for d in v] for p, v in results.items()}}, f, indent=1)


if __name__ == "__main__":
    main()
