"""
Merge per-iteration timing with GPU frequency samples.
Run on the host: python3 ~/work/merge_diag.py
"""
import bisect
import csv
import sys

TIMING_CSV = sys.argv[1] if len(sys.argv) > 1 else "/home/user/work/diag_yolov8s_timeseries.csv"
FREQ_CSV = "/home/user/work/gpu_freq_samples.csv"
OUT_CSV = sys.argv[2] if len(sys.argv) > 2 else "/home/user/work/diag_merged.csv"

freq_t, freq_v = [], []
with open(FREQ_CSV) as f:
    for row in csv.DictReader(f):
        freq_t.append(float(row["t_unix"]))
        freq_v.append(float(row["freq_mhz"]))

out_rows = []
with open(TIMING_CSV) as f:
    for row in csv.DictReader(f):
        a = bisect.bisect_left(freq_t, float(row["t_start"]))
        b = bisect.bisect_right(freq_t, float(row["t_end"]))
        window = freq_v[a:b]
        if window:
            fmin, fmax = min(window), max(window)
            fmean = sum(window) / len(window)
        else:
            fmin = fmax = fmean = float("nan")
        out_rows.append({
            "phase": row["phase"],
            "iteration": row["iteration"],
            "inference_ms": round(float(row["inference_ms"]), 2),
            "freq_min_mhz": round(fmin, 1),
            "freq_max_mhz": round(fmax, 1),
            "freq_mean_mhz": round(fmean, 1),
            "n_freq_samples": len(window),
        })

with open(OUT_CSV, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
    w.writeheader()
    w.writerows(out_rows)

print(f"Saved {len(out_rows)} rows to {OUT_CSV}")
