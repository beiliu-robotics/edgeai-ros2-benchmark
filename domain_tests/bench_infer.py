#!/usr/bin/env python3
"""Domain 2: isolated inference, no ROS 2. Same backends and thresholds as the pipeline (frame_check.py classes).
One "call" = the full detector call the Perception node makes (Ultralytics predict = pre + inference + NMS;
Hailo = host pre + HailoRT inference with on-chip NMS + host filter), on the in-memory replay frame.
Cadence: cont = back to back; gap = one call per 1/fps tick (late calls start at once, missed ticks are counted).
Writes files in the same layout as run_pipeline.py so runner_*.sh and block_power.py work unchanged:
  <tag>_meta.json, <tag>_camera.csv (t_pub_start_ns = call start), <tag>_control.csv (t_cmd_post_ns = call end,
  e2e_ms = call latency, plus pre/inf/post for Ultralytics), <tag>_analysis.txt, <tag>_freq.csv (freq_logger.py).
  python3 bench_infer.py --tag x --backend ultralytics --model /work/yolov8s_fp16.engine --image f.png --cadence gap
"""
import argparse, csv, json, os, signal, statistics as st, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2  # noqa: E402
from frame_check import UltralyticsBackend, HailoWrap  # noqa: E402


def cpus(spec):
    out = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return out


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q / 100 * (len(v) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True); ap.add_argument("--backend", choices=["ultralytics", "hailo"], required=True)
    ap.add_argument("--model", required=True); ap.add_argument("--image", required=True)
    ap.add_argument("--cadence", choices=["cont", "gap"], required=True); ap.add_argument("--fps", type=float, default=15.0)
    ap.add_argument("--frames", type=int, default=350); ap.add_argument("--warmup-frames", type=int, default=50)
    ap.add_argument("--cpus", default="1-3"); ap.add_argument("--freqlog-cpus", default="")
    ap.add_argument("--outdir", default="/work/runs"); ap.add_argument("--meta", action="append", default=[])
    a = ap.parse_args()
    os.sched_setaffinity(0, cpus(a.cpus))
    img = cv2.imread(a.image)
    if img is None:
        raise SystemExit(f"cannot read {a.image}")
    fl = None
    if a.freqlog_cpus:
        fl = subprocess.Popen(["taskset", "-c", a.freqlog_cpus, sys.executable,
                               os.path.join(os.path.dirname(os.path.abspath(__file__)), "freq_logger.py"),
                               "--out", f"{a.outdir}/{a.tag}_freq.csv", "--interval-ms", "10"])
    be = UltralyticsBackend(a.model) if a.backend == "ultralytics" else HailoWrap(a.model)
    meta = {"tag": a.tag, "domain": "D2", "backend": a.backend, "model": a.model, "image": a.image,
            "width": img.shape[1], "height": img.shape[0], "cadence": a.cadence, "fps": a.fps,
            "frames": a.frames, "warmup_frames": a.warmup_frames, "cpus": a.cpus,
            "start_wall_s": time.time(), "start_monotonic_ns": time.monotonic_ns()}
    for m in a.meta:
        k, _, v = m.partition("="); meta[k] = v
    rows, period, missed = [], 1e9 / a.fps, 0
    t_next = time.monotonic_ns()
    for i in range(a.frames):
        if a.cadence == "gap":
            now = time.monotonic_ns()
            if now < t_next:
                time.sleep((t_next - now) / 1e9)
            elif i > 0 and now - t_next > period:
                missed += int((now - t_next) // period)
            t_next += period
            if time.monotonic_ns() - t_next > period:      # far behind: re-anchor instead of bursting
                t_next = time.monotonic_ns() + period
        t0 = time.monotonic_ns()
        dets = be.predict(img)
        t1 = time.monotonic_ns()
        sp = getattr(getattr(be, "model", None), "predictor", None)
        speed = {}
        try:
            speed = be.model.predictor.results[0].speed if sp else {}
        except Exception:
            speed = {}
        rows.append((i, t0, t1, len(dets), speed.get("preprocess", ""), speed.get("inference", ""), speed.get("postprocess", "")))
    be.close()
    meta["end_wall_s"] = time.time(); meta["end_monotonic_ns"] = time.monotonic_ns(); meta["gap_missed_ticks"] = missed
    if fl:
        fl.send_signal(signal.SIGINT)
        try:
            fl.wait(timeout=10)
        except subprocess.TimeoutExpired:
            fl.kill()
    with open(f"{a.outdir}/{a.tag}_camera.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["seq", "t_sensor_ns", "t_pub_start_ns", "t_pub_end_ns", "width", "height"])
        for i, t0, t1, *_ in rows:
            w.writerow([i, t0, t0, t1, img.shape[1], img.shape[0]])
    with open(f"{a.outdir}/{a.tag}_control.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["seq", "t_sensor_ns", "t_recv_ns", "t_cmd_pre_ns", "t_cmd_post_ns", "e2e_ms", "lin_x", "ang_z",
                    "n_det", "pre_ms", "inf_ms", "post_ms"])
        for i, t0, t1, nd, pr, inf, po in rows:
            w.writerow([i, t0, t0, t1, t1, f"{(t1 - t0) / 1e6:.3f}", 0, 0, nd, pr, inf, po])
    json.dump(meta, open(f"{a.outdir}/{a.tag}_meta.json", "w"), indent=1)
    m = rows[a.warmup_frames:]
    lat = [(t1 - t0) / 1e6 for _, t0, t1, *_ in m]
    span = (m[-1][2] - m[0][1]) / 1e9
    nd = sorted(set(r[3] for r in m))
    with open(f"{a.outdir}/{a.tag}_analysis.txt", "w") as f:
        f.write(f"L_e2e ms (n={len(lat)}, lost 0): p50 {pct(lat,50):.2f}  p95 {pct(lat,95):.2f}  p99 {pct(lat,99):.2f}  max {max(lat):.2f}\n")
        f.write(f"loop rate {len(lat)/span:.2f} Hz\n")
        f.write(f"call latency mean {st.fmean(lat):.3f} ms  sd {st.pstdev(lat):.3f}  detections per call {nd}  missed ticks {missed}\n")
        for k, col in (("pre", 4), ("inf", 5), ("post", 6)):
            v = [float(r[col]) for r in m if r[col] != ""]
            if v:
                f.write(f"  {k:5s} p50 {pct(v,50):.3f}  p95 {pct(v,95):.3f} ms\n")
    print(open(f"{a.outdir}/{a.tag}_analysis.txt").read())


if __name__ == "__main__":
    main()
