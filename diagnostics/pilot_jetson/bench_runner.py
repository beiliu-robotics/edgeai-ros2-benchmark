#!/usr/bin/env python3
"""
bench_runner.py  -- run INSIDE the Ultralytics container.
One run = one (model, resolution, mode, clock-label) configuration.
Writes:  <out>.csv   per-iteration timing (warmup + timed, phase column)
         <out>.json  metadata (versions, engine sha256, settings)
GPU frequency/load are logged separately by gpu_freq_sampler.py on the HOST
(same kernel clock -> time.time() is comparable). Align with bench_merge.py.
"""
import argparse, csv, hashlib, json, os, platform, sys, time

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def _cpu():
    """CPU core the calling thread last ran on (field 39 of /proc/thread-self/stat); -1 if unavailable."""
    try:
        return int(open("/proc/thread-self/stat").read().rsplit(")", 1)[1].split()[36])
    except Exception:
        return -1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--mode", choices=["continuous", "gapped"], required=True)
    ap.add_argument("--gap-ms", type=float, default=0.0, help="idle gap after each call (gapped mode)")
    ap.add_argument("--clock", choices=["unlocked", "locked"], required=True,
                    help="LABEL only: set the real state on the host with jetson_clocks BEFORE the run")
    ap.add_argument("--power-mode", required=True, help="label, e.g. 15W / 25W (check with sudo nvpmodel -q on host)")
    ap.add_argument("--image-digest", default="unknown")
    ap.add_argument("--source", choices=["array", "path"], default="array",
                    help="array: image read once with cv2, passed as numpy (default). path: Ultralytics reads the file every call")
    ap.add_argument("--warmup", type=int, default=50)
    ap.add_argument("--repeats", type=int, default=100)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    a = ap.parse_args()
    if a.mode == "gapped" and a.gap_ms <= 0:
        sys.exit("gapped mode needs --gap-ms > 0")

    import cv2, tensorrt, ultralytics
    from ultralytics import YOLO

    os.makedirs(a.outdir, exist_ok=True)
    out = os.path.join(a.outdir, a.tag)
    model = YOLO(a.engine, task="detect")

    if a.source == "array":
        src = cv2.imread(a.image)
        if src is None:
            sys.exit(f"cannot read {a.image}")
        img_shape = list(src.shape)
    else:
        src = a.image
        img_shape = list(cv2.imread(a.image).shape)

    gap_s = a.gap_ms / 1000.0 if a.mode == "gapped" else 0.0
    rows = []
    t_run_start = time.time()
    for i in range(a.warmup + a.repeats):
        phase = "warmup" if i < a.warmup else "timed"
        t0 = time.time()                 # wall clock, comparable with the host sampler
        p0 = time.perf_counter()
        r = model.predict(src, verbose=False, imgsz=640)
        p1 = time.perf_counter()
        t1 = time.time()
        cpu_id = _cpu()
        sp = r[0].speed
        rows.append(dict(
            phase=phase, iteration=i, cpu_id=cpu_id, t_start=f"{t0:.6f}", t_end=f"{t1:.6f}",
            wall_ms=f"{(p1 - p0) * 1000:.3f}",
            preprocess_ms=f"{sp['preprocess']:.3f}",
            inference_ms=f"{sp['inference']:.3f}",
            postprocess_ms=f"{sp['postprocess']:.3f}",
        ))
        if gap_s:
            time.sleep(gap_s)            # gap is NOT inside [t_start, t_end]
    t_run_end = time.time()

    with open(out + ".csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)

    meta = dict(
        tag=a.tag, mode=a.mode, gap_ms=a.gap_ms, clock_label=a.clock, power_mode_label=a.power_mode,
        source=a.source, warmup=a.warmup, repeats=a.repeats,
        engine=a.engine, engine_sha256=sha256(a.engine), image=a.image, image_shape_hwc=img_shape,
        imgsz=640, tensorrt=tensorrt.__version__, ultralytics=ultralytics.__version__,
        python=platform.python_version(), container_image_digest=a.image_digest,
        run_start_unix=t_run_start, run_end_unix=t_run_end,
    )
    with open(out + ".json", "w") as f:
        json.dump(meta, f, indent=2)
    print(f"done: {out}.csv / .json   run window {t_run_start:.3f} .. {t_run_end:.3f}")

if __name__ == "__main__":
    main()
