#!/usr/bin/env python3
"""Do all cores of a board behave the same? Runs the same single-thread workloads pinned to each core in turn.

    python3 core_probe.py --cores 0,1,2,3 --reps 5 --iters 300 [--out core_probe.csv]

Workloads (single thread, OpenCV and BLAS threads forced to 1):
  letterbox  cv2.resize 854x480 -> 640x360 + copyMakeBorder to 640x640 + BGR->RGB   (the pre-processing of the pipeline;
             memory and cache bound)
  matmul     numpy float32 256x256 matrix product                                    (compute bound)
Each repetition visits every core once, the order is rotated between repetitions so that a slow start or thermal drift
does not always hit the same core. Per call time in ms (median over --iters), plus the core's reported clock before
and after. Report the median over repetitions and the spread. Run it with the governor fixed (performance), idle system.
"""
import argparse
import csv
import os
import statistics as st
import time

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

import cv2
import numpy as np

cv2.setNumThreads(1)


def cur_mhz(core):
    try:
        return int(open(f"/sys/devices/system/cpu/cpu{core}/cpufreq/scaling_cur_freq").read()) / 1000
    except Exception:
        return float("nan")


def w_letterbox(img):
    r = cv2.resize(img, (640, 360), interpolation=cv2.INTER_LINEAR)
    b = cv2.copyMakeBorder(r, 140, 140, 0, 0, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    return cv2.cvtColor(b, cv2.COLOR_BGR2RGB)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cores", default="0,1,2,3")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--iters", type=int, default=300)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    cores = [int(c) for c in a.cores.split(",")]
    img = (np.random.default_rng(0).integers(0, 255, (480, 854, 3))).astype(np.uint8)
    m1 = np.random.default_rng(1).random((256, 256), dtype=np.float32)
    m2 = np.random.default_rng(2).random((256, 256), dtype=np.float32)
    work = {"letterbox": lambda: w_letterbox(img), "matmul": lambda: m1 @ m2}
    rows = []
    for rep in range(a.reps):
        order = cores[rep % len(cores):] + cores[:rep % len(cores)]
        for core in order:
            os.sched_setaffinity(0, {core})
            for name, fn in work.items():
                for _ in range(30):
                    fn()
                f0 = cur_mhz(core)
                t = []
                for _ in range(a.iters):
                    t0 = time.perf_counter()
                    fn()
                    t.append((time.perf_counter() - t0) * 1e3)
                f1 = cur_mhz(core)
                rows.append((rep, core, name, st.median(t), sorted(t)[int(.95 * len(t))], f0, f1))
    print(f"{'workload':10s} {'core':>4s} {'median of reps (ms)':>20s} {'min':>8s} {'max':>8s} {'p95 call':>9s} {'MHz before/after (last rep)':>28s}")
    for name in work:
        for core in cores:
            rr = [r for r in rows if r[2] == name and r[1] == core]
            meds = [r[3] for r in rr]
            last = rr[-1]
            print(f"{name:10s} {core:4d} {st.median(meds):20.4f} {min(meds):8.4f} {max(meds):8.4f} "
                  f"{st.median([r[4] for r in rr]):9.4f} {last[5]:12.0f}/{last[6]:.0f}")
    if a.out:
        with open(a.out, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["rep", "core", "workload", "median_ms", "p95_ms", "mhz_before", "mhz_after"])
            w.writerows(rows)
        print("wrote", a.out)


if __name__ == "__main__":
    main()
