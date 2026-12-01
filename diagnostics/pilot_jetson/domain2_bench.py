"""
Domain 2 benchmark script: isolated AI inference performance.

Measures preprocess / inference / postprocess latency for YOLOv8n and
YOLOv8s TensorRT engines, across three simulated camera resolutions
(480p / 720p / 1080p), on this Jetson device.

Notes:
- This measures the full Ultralytics Python call (including image
  resizing to the model's fixed input size), not just the raw
  TensorRT engine — this is intentional, so the resolution variable
  actually has an effect (see chat discussion on Domain 2 methodology).
- Power draw is not collected here yet; the ESP32 + INA219 telemetry
  rig is not wired to this device yet. This will be added once that
  part of the setup is complete.
"""

import time
import csv
import statistics
from pathlib import Path
from ultralytics import YOLO
import cv2

RESOLUTIONS = {
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
}
MODELS = {
    "yolov8n": "/work/yolov8n.engine",
    "yolov8s": "/work/yolov8s.engine",
}
WARMUP = 10
REPEATS = 30
SOURCE_IMAGE = "/work/bus.jpg"


def make_resized_images():
    """Create one resized copy of the source image per resolution."""
    img = cv2.imread(SOURCE_IMAGE)
    paths = {}
    for name, (w, h) in RESOLUTIONS.items():
        resized = cv2.resize(img, (w, h))
        out = f"/work/bus_{name}.jpg"
        cv2.imwrite(out, resized)
        paths[name] = out
    return paths


def benchmark(model_path, image_path):
    """Run warmup + timed repeats for one model/resolution combination."""
    model = YOLO(model_path, task="detect")

    # Warmup: discard these runs, they include one-off GPU ramp-up cost
    for _ in range(WARMUP):
        model(image_path, verbose=False)

    pre, inf, post = [], [], []
    for _ in range(REPEATS):
        r = model(image_path, verbose=False)
        s = r[0].speed
        pre.append(s["preprocess"])
        inf.append(s["inference"])
        post.append(s["postprocess"])
    return pre, inf, post


def summarize(stage, values):
    """Compute summary statistics (mean/median/stdev/min/max) for one stage."""
    return {
        "stage": stage,
        "mean_ms": round(statistics.mean(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "stdev_ms": round(statistics.stdev(values), 3) if len(values) > 1 else 0,
        "min_ms": round(min(values), 3),
        "max_ms": round(max(values), 3),
    }


def main():
    images = make_resized_images()
    rows = []

    for model_name, model_path in MODELS.items():
        if not Path(model_path).exists():
            print(f"Skipping {model_name}: engine file not found at {model_path}")
            continue

        for res_name, image_path in images.items():
            print(f"Running: {model_name} @ {res_name} ...")
            pre, inf, post = benchmark(model_path, image_path)

            for stage, values in [("preprocess", pre), ("inference", inf), ("postprocess", post)]:
                row = summarize(stage, values)
                row["model"] = model_name
                row["resolution"] = res_name
                rows.append(row)

    out_csv = "/work/domain2_results.csv"
    with open(out_csv, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["model", "resolution", "stage", "mean_ms", "median_ms", "stdev_ms", "min_ms", "max_ms"],
        )
        writer.writeheader()
        writer.writerows(rows)

    print(f"Results saved to {out_csv}")


if __name__ == "__main__":
    main()
