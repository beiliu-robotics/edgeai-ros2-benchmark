#!/usr/bin/env python3
"""How many threads does ONNX Runtime create, and how fast is one inference, under a given CPU affinity?

    taskset -c 1-3 python3 ort_threads.py --model /work/yolov8s.onnx [--threads 0] [--runs 15]

Prints: allowed cores, ORT's default intra-op thread count (0 = ORT decides), number of threads of this process after
the session is created (named worker threads), and inference time per call (median, p95, min). Run it under several
affinities (0-3, 1-3, 1-2, 1) and with --threads 3 / 4 to see how the inference time scales with cores.
The input is random: only the time matters here, not the detections.
"""
import argparse
import os
import statistics as st
import time

import numpy as np
import onnxruntime as ort


def thread_names():
    names = []
    for t in os.listdir("/proc/self/task"):
        try:
            names.append(open(f"/proc/self/task/{t}/comm").read().strip())
        except Exception:
            pass
    return names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=0, help="intra_op_num_threads; 0 = ORT default")
    ap.add_argument("--runs", type=int, default=15)
    a = ap.parse_args()
    before = len(thread_names())
    so = ort.SessionOptions()
    so.intra_op_num_threads = a.threads
    sess = ort.InferenceSession(a.model, so, providers=["CPUExecutionProvider"])
    names = thread_names()
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) else 1 for d in inp.shape]
    x = np.random.default_rng(0).random(shape, dtype=np.float32)
    for _ in range(3):
        sess.run(None, {inp.name: x})
    t = []
    for _ in range(a.runs):
        t0 = time.perf_counter()
        sess.run(None, {inp.name: x})
        t.append((time.perf_counter() - t0) * 1e3)
    after = thread_names()
    print(f"allowed cores {sorted(os.sched_getaffinity(0))}  (os.cpu_count {os.cpu_count()})  ort {ort.__version__}")
    print(f"--threads {a.threads}; process threads: before session {before}, after session {len(names)}, "
          f"after runs {len(after)}")
    print(f"inference ms: median {st.median(t):.1f}  p95 {sorted(t)[int(.95 * len(t))]:.1f}  min {min(t):.1f}")


if __name__ == "__main__":
    main()
