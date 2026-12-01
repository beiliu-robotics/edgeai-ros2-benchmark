#!/usr/bin/env python3
"""Runs one pipeline run: starts decision, control and perception, waits until perception has warmed up,
starts the camera, waits until it has published all frames, drains, stops everything, writes metadata
and prints a short summary.

Example (inside the container, ROS sourced):
  python3 run_pipeline.py --tag p1 --frames 350 --warmup-frames 50 --fps 15 \
      --model /work/yolov8s.engine --image /work/bus_480p.jpg --warmup-image /work/bus_480p.jpg
Live camera: replace --image ... with  --device 0 --width 640 --height 480
Optional core pinning per node:  --pin camera=1 --pin perception=2 --pin decision=3 --pin control=3
"""
import argparse
import json
import os
import platform
import signal
import subprocess
import sys
import time

NODES = ["decision", "control", "perception", "camera"]


def parse_cpus(s):
    cpus = set()
    for part in s.split(","):
        if "-" in part:
            lo, hi = part.split("-")
            cpus.update(range(int(lo), int(hi) + 1))
        else:
            cpus.add(int(part))
    return cpus


def percentile(sorted_vals, p):
    if not sorted_vals:
        return float("nan")
    k = (len(sorted_vals) - 1) * p / 100.0
    lo = int(k)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def read_csv_rows(path):
    import csv
    with open(path) as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--node-dir", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--frames", type=int, default=350, help="total frames published, warmup frames included")
    ap.add_argument("--warmup-frames", type=int, default=50, help="first N frames are dropped in the summary")
    ap.add_argument("--fps", type=float, default=15)
    ap.add_argument("--backend", default="ultralytics")
    ap.add_argument("--model", required=True)
    ap.add_argument("--conf", type=float, default=0.25, help="confidence threshold (same on all platforms)")
    ap.add_argument("--image", default="", help="test mode: publish this image instead of using the camera")
    ap.add_argument("--warmup-image", default="")
    ap.add_argument("--device", type=int, default=0)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--exposure", type=int, default=-1, help="live camera: manual exposure in 100 us units, -1 = camera default")
    ap.add_argument("--gain", type=int, default=0)
    ap.add_argument("--wb-temp", type=int, default=4000)
    ap.add_argument("--focus", type=int, default=0)
    ap.add_argument("--fourcc", default="MJPG", help="live camera pixel format: MJPG or YUYV")
    ap.add_argument("--qos-depth", type=int, default=1)
    ap.add_argument("--reliable", type=int, default=1)
    ap.add_argument("--drain-s", type=float, default=3.0)
    ap.add_argument("--ready-timeout-s", type=float, default=240)
    ap.add_argument("--pin", action="append", default=[], help="NODE=CPUS, e.g. perception=2 or camera=1-3")
    ap.add_argument("--freq-interval-ms", type=float, default=10.0,
                    help="clock/temperature logger interval (freq_logger.py); 0 = off. Pin it with --pin freqlog=CPUS")
    ap.add_argument("--meta", action="append", default=[], help="extra key=value stored in the metadata")
    a = ap.parse_args()

    os.makedirs(a.outdir, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("ROS_LOCALHOST_ONLY", "1")       # no discovery traffic on the LAN; recorded in the metadata
    ready = f"{a.outdir}/{a.tag}.ready"
    if os.path.exists(ready):
        os.remove(ready)
    pins = {}
    for p in a.pin:
        k, v = p.split("=")
        pins[k] = parse_cpus(v)

    common = ["--tag", a.tag, "--outdir", a.outdir, "--qos-depth", str(a.qos_depth), "--reliable", str(a.reliable)]
    cmds = {
        "decision": [sys.executable, f"{a.node_dir}/decision_node.py"] + common,
        "control": [sys.executable, f"{a.node_dir}/control_node.py"] + common,
        "perception": [sys.executable, f"{a.node_dir}/perception_node.py", "--backend", a.backend, "--model", a.model,
                       "--warmup-image", a.warmup_image, "--width", str(a.width), "--height", str(a.height),
                       "--conf", str(a.conf)] + common,
        "camera": [sys.executable, f"{a.node_dir}/camera_node.py", "--frames", str(a.frames),
                   "--warmup-frames", str(a.warmup_frames), "--fps", str(a.fps), "--device", str(a.device),
                   "--width", str(a.width), "--height", str(a.height), "--fourcc", a.fourcc, "--exposure", str(a.exposure), "--gain", str(a.gain),
                   "--wb-temp", str(a.wb_temp), "--focus", str(a.focus), "--image", a.image] + common,
    }
    procs, logs = {}, {}

    def start(name):
        logs[name] = open(f"{a.outdir}/{a.tag}_{name}.log", "w")
        p = subprocess.Popen(cmds[name], env=env, stdout=logs[name], stderr=subprocess.STDOUT)
        if name in pins:
            os.sched_setaffinity(p.pid, pins[name])
        procs[name] = p

    sys.path.insert(0, a.node_dir)
    import freq_logger
    state_start = freq_logger.snapshot_state()
    flog = None
    if a.freq_interval_ms > 0:
        flog_file = open(f"{a.outdir}/{a.tag}_freqlog.log", "w")
        flog = subprocess.Popen([sys.executable, f"{a.node_dir}/freq_logger.py", "--out", f"{a.outdir}/{a.tag}_freq.csv",
                                 "--interval-ms", str(a.freq_interval_ms)], env=env, stdout=flog_file,
                                stderr=subprocess.STDOUT)
        if "freqlog" in pins:
            os.sched_setaffinity(flog.pid, pins["freqlog"])
    t_start = time.time()
    t_start_mono = time.monotonic_ns()
    for n in ("decision", "control", "perception"):
        start(n)
    t0 = time.time()
    while not os.path.exists(ready):
        for n in ("decision", "control", "perception"):
            if procs[n].poll() is not None:
                print(f"{n} exited early (code {procs[n].returncode}); see {a.outdir}/{a.tag}_{n}.log", file=sys.stderr)
                for q in procs.values():
                    if q.poll() is None:
                        q.kill()
                sys.exit(2)
        if time.time() - t0 > a.ready_timeout_s:
            print("timeout waiting for perception warmup", file=sys.stderr)
            for q in procs.values():
                q.kill()
            sys.exit(3)
        time.sleep(0.2)
    print(f"perception ready after {time.time() - t0:.1f} s; starting camera", file=sys.stderr)

    start("camera")
    try:
        procs["camera"].wait(timeout=a.frames / a.fps + 120)
    except subprocess.TimeoutExpired:
        print("camera timeout", file=sys.stderr)
        procs["camera"].kill()
    time.sleep(a.drain_s)
    for n in ("perception", "decision", "control"):
        if procs[n].poll() is None:
            procs[n].send_signal(signal.SIGINT)
    for n in ("perception", "decision", "control"):
        try:
            procs[n].wait(timeout=15)
        except subprocess.TimeoutExpired:
            procs[n].kill()
    for f in logs.values():
        f.close()
    state_end = freq_logger.snapshot_state()
    if flog is not None:
        flog.send_signal(signal.SIGINT)
        try:
            flog.wait(timeout=30)
        except subprocess.TimeoutExpired:
            flog.kill()
        flog_file.close()

    meta = {
        "state_start": state_start, "state_end": state_end,
        "freq_interval_ms": a.freq_interval_ms,
        "tag": a.tag, "start_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_start)),
        "start_monotonic_ns": t_start_mono, "argv": sys.argv, "host": platform.node(),
        "uname": " ".join(platform.uname()), "python": platform.python_version(),
        "cpu_affinity_orchestrator": sorted(os.sched_getaffinity(0)), "pins": {k: sorted(v) for k, v in pins.items()},
        "ros_distro": env.get("ROS_DISTRO"), "rmw": env.get("RMW_IMPLEMENTATION"),
        "ros_localhost_only": env.get("ROS_LOCALHOST_ONLY"), "ros_domain_id": env.get("ROS_DOMAIN_ID"),
        "image_digest": env.get("IMAGE_DIGEST"), "return_codes": {n: p.returncode for n, p in procs.items()},
        "frames": a.frames, "warmup_frames": a.warmup_frames, "fps": a.fps, "model": a.model,
        "qos_depth": a.qos_depth, "reliable": a.reliable,
    }
    for kv in a.meta:
        k, v = kv.split("=", 1)
        meta[k] = v
    try:
        import ultralytics
        meta["ultralytics"] = ultralytics.__version__
    except Exception:
        pass
    with open(f"{a.outdir}/{a.tag}_meta.json", "w") as f:
        json.dump(meta, f, indent=1)

    # short summary (frames after the warmup frames only)
    def rows(name):
        try:
            return read_csv_rows(f"{a.outdir}/{a.tag}_{name}.csv")
        except FileNotFoundError:
            return []
    cam, per, dec, ctl = rows("camera"), rows("perception"), rows("decision"), rows("control")
    print(f"frames published {len(cam)}, perception {len(per)}, decision {len(dec)}, control {len(ctl)}", file=sys.stderr)
    e2e = sorted(float(r["e2e_ms"]) for r in ctl if int(r["seq"]) >= a.warmup_frames)
    if e2e:
        lost = (len(cam) - a.warmup_frames) - len(e2e)
        print(f"L_e2e ms (n={len(e2e)}, lost {lost}): p50 {percentile(e2e, 50):.2f}  p95 {percentile(e2e, 95):.2f}  "
              f"p99 {percentile(e2e, 99):.2f}  max {e2e[-1]:.2f}", file=sys.stderr)
        t = [int(r["t_cmd_pre_ns"]) for r in ctl if int(r["seq"]) >= a.warmup_frames]
        if len(t) > 1:
            print(f"loop rate {(len(t) - 1) / ((t[-1] - t[0]) / 1e9):.2f} Hz", file=sys.stderr)
    bad = {n: c for n, c in meta["return_codes"].items() if c not in (0, -signal.SIGINT)}
    if bad:
        print(f"non-zero exit codes: {bad}; see the *.log files", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
