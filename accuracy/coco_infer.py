#!/usr/bin/env python3
"""A13 accuracy check, step 2 (on the board, inside the edge-bench container, from /work/pipeline):
run one deployed model file over the 500-image subset and write the detections in COCO result format.

  Jetson FP16:   python3 coco_infer.py --backend ultralytics --model /work/yolov8s_fp16.engine --tag jetson_fp16
  FP32 ONNX:     python3 coco_infer.py --backend ultralytics --model /work/yolov8s.onnx        --tag onnx_fp32
  RPi5 Hailo:    python3 coco_infer.py --backend hailo       --model /work/hef/yolov8s.hef     --tag hailo_int8

Two threshold settings (--mode):
  deployed  conf 0.25, IoU 0.7 = the thresholds used in every pipeline run (all backends; the A13 comparison)
  standard  conf 0.001, IoU 0.7, max 300 = Ultralytics' usual evaluation setting (Ultralytics backends only;
            only a sanity check against the published mAP, Hailo's on-chip NMS pre-filters at 0.20)
Same backend classes as the pipeline (frame_check.py / hailo_backend.py), so the pre/post-processing is the deployed one.
Output: <images>/../dets/<model>_<tag>_<mode>.json  (+ a small _meta.json with file sha256 and timing).
"""
import argparse, glob, hashlib, json, os, sys, time

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# COCO 80-class index -> COCO category id
CAT = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 27, 28, 31, 32, 33, 34,
       35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63,
       64, 65, 67, 70, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 84, 85, 86, 87, 88, 89, 90]


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["ultralytics", "hailo"], required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True, help="e.g. jetson_fp16, onnx_fp32, hailo_int8")
    ap.add_argument("--mode", choices=["deployed", "standard"], default="deployed")
    ap.add_argument("--images", default="/work/a13/images")
    a = ap.parse_args()
    conf = 0.25 if a.mode == "deployed" else 0.001
    if a.backend == "hailo" and a.mode == "standard":
        raise SystemExit("standard mode is for the Ultralytics backends only")
    if a.backend == "ultralytics":
        from ultralytics import YOLO
        model = YOLO(a.model, task="detect")

        def predict(img):
            r = model.predict(img, conf=conf, iou=0.7, max_det=300, verbose=False)[0]
            b = r.boxes
            return [((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, float(c), int(k)) for (x1, y1, x2, y2), c, k
                    in zip(b.xyxy.cpu().numpy().tolist(), b.conf.cpu().numpy().tolist(), b.cls.cpu().numpy().tolist())]
        close = lambda: None
    else:
        from hailo_backend import HailoBackend
        hb = HailoBackend(a.model, conf=conf)
        predict = lambda img: hb.predict(img)[0]
        close = getattr(hb, "close", lambda: None)
    files = sorted(glob.glob(os.path.join(a.images, "*.jpg")))
    if len(files) != 500:
        print(f"WARNING: {len(files)} images in {a.images} (expected 500)")
    predict(cv2.imread(files[0]))                       # warm-up
    res, t0 = [], time.time()
    for k, p in enumerate(files):
        img = cv2.imread(p)
        iid = int(os.path.splitext(os.path.basename(p))[0])
        for cx, cy, w, h, s, c in predict(img):
            res.append({"image_id": iid, "category_id": CAT[int(c)],
                        "bbox": [round(cx - w / 2, 2), round(cy - h / 2, 2), round(w, 2), round(h, 2)],
                        "score": round(float(s), 5)})
        if k % 100 == 99:
            print(f"  {k+1}/{len(files)} images, {len(res)} detections")
    dt = time.time() - t0
    close()
    od = os.path.join(os.path.dirname(os.path.abspath(a.images)), "dets"); os.makedirs(od, exist_ok=True)
    name = f"{os.path.splitext(os.path.basename(a.model))[0].split('_')[0]}_{a.tag}_{a.mode}"
    json.dump(res, open(f"{od}/{name}.json", "w"))
    json.dump({"model": a.model, "model_sha256": sha256(a.model), "backend": a.backend, "mode": a.mode,
               "conf": conf, "iou": 0.7, "images": len(files), "detections": len(res), "seconds": round(dt, 1)},
              open(f"{od}/{name}_meta.json", "w"), indent=1)
    print(f"wrote {od}/{name}.json  ({len(res)} detections, {len(files)} images, {dt:.0f} s)")


if __name__ == "__main__":
    main()
