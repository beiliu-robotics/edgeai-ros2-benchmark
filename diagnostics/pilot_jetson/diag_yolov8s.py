"""
Diagnostic script: per-iteration timing for yolov8s with wall-clock
timestamps, so each iteration can be aligned with the GPU frequency
samples recorded by gpu_freq_sampler.py (run on the host).
Warmup iterations are also recorded (phase = "warmup") to see
whether the timing pattern is already present during warmup.
"""
import csv
import sys
import time

from ultralytics import YOLO

MODEL_PATH = "/work/yolov8s.engine"
IMAGE_PATH = "/work/bus_480p.jpg"
WARMUP = 50
ITERATIONS = 100
SLEEP_S = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0

model = YOLO(MODEL_PATH, task="detect")
rows = []


def run_one(phase, i):
    t_start = time.time()
    r = model(IMAGE_PATH, verbose=False)
    t_end = time.time()
    s = r[0].speed
    rows.append({
        "phase": phase,
        "iteration": i,
        "t_start": t_start,
        "t_end": t_end,
        "preprocess_ms": s["preprocess"],
        "inference_ms": s["inference"],
        "postprocess_ms": s["postprocess"],
    })
    time.sleep(SLEEP_S)


print(f"Warmup ({WARMUP} iterations, recorded)...")
for i in range(WARMUP):
    run_one("warmup", i)

print(f"Timed run ({ITERATIONS} iterations)...")
for i in range(ITERATIONS):
    run_one("timed", i)

out_csv = f"/work/diag_yolov8s_timeseries_sleep{round(SLEEP_S*1000)}ms.csv"
with open(out_csv, "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)

print(f"Saved to {out_csv}")
