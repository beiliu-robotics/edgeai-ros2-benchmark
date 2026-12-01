#!/usr/bin/env python3
"""Per-hop latency breakdown of one pipeline run from the four CSV files.

    python3 analyze_run.py --tag r1_hailo [--outdir /work/runs] [--skip 50]

Hops (all in ms, monotonic clock, frames with seq >= --skip only):
  cam_publish   camera: duration of the publish() call
  cam->perc     header stamp (capture) until perception callback starts     (transport + queueing)
  perc_total    perception callback: receive -> detections published
    pre / inf / post   the backend's own split of the inference step
  perc->dec     perception publish -> decision callback                      (transport)
  dec_total     decision callback duration
  dec->ctrl     decision publish -> control callback                         (transport)
  ctrl_total    control callback up to the cmd_vel publish
  e2e           capture -> cmd_vel publish (what run_pipeline prints)
With <tag>_freq.csv present (freq_logger.py), also the CPU/GPU clocks and temperatures during the measured frames.
Also the real camera frame period and the frame counts, so that a slow publisher shows up.
"""
import argparse
import bisect
import csv
import statistics as st


def load(path):
    with open(path) as f:
        return {int(r["seq"]): r for r in csv.DictReader(f)}


def q(v, f):
    s = sorted(v)
    return s[min(len(s) - 1, int(f * len(s)))]


def show(name, v):
    if not v:
        print(f"  {name:12s} (no data)")
        return
    print(f"  {name:12s} n={len(v):4d}  p50 {q(v, .5):9.3f}  p95 {q(v, .95):9.3f}  max {max(v):9.3f}")


def freq_report(path, t0, t1):
    """Clock/temperature summary of freq_logger.py samples with t0 <= t_mono_ns <= t1 (the measured frames)."""
    try:
        with open(path) as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        print("\nclocks: no freq file (run with --freq-interval-ms > 0)")
        return
    ts = [int(r["t_mono_ns"]) for r in rows]
    sel = [r for r, t in zip(rows, ts) if t0 <= t <= t1]
    if len(sel) < 2:
        print("\nclocks: no samples in the measured window")
        return
    gaps = sorted((int(b["t_mono_ns"]) - int(a_["t_mono_ns"])) / 1e6 for a_, b in zip(sel, sel[1:]))
    print(f"\nclocks and temperatures during the measured frames ({len(sel)} samples; interval p50 {q(gaps, .5):.1f} "
          f"p95 {q(gaps, .95):.1f} max {max(gaps):.1f} ms):")
    cols = [c for c in sel[0] if c not in ("t_mono_ns", "t_unix")]
    for c in cols:
        v = [float(r[c]) for r in sel if r[c] != ""]
        if not v:
            continue
        line = f"  {c:22s} mean {st.mean(v):8.1f}  min {min(v):8.1f}  max {max(v):8.1f}"
        if c == "gpu_mhz":
            share = {}
            for x in v:
                share[x] = share.get(x, 0) + 1
            line += "   share: " + ", ".join(f"{k:.0f} MHz {100 * n / len(v):.0f}%" for k, n in sorted(share.items()))
        print(line)


def inf_by_gpu_state(freq_path, per, skip):
    """For every measured frame: the GPU clock during its inference window, then inf_ms grouped by that state.

    Window = t_infer_start + pre_ms ... + inf_ms (the backend's own split, approximate: the three stages are timed
    inside the predict() call). Only samples inside the window count (if there is none, the last sample before it). A frame is "steady" if the
    GPU clock was the same in all samples of its window, otherwise it is labelled "lo-hi" (the clock changed)."""
    try:
        with open(freq_path) as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        return
    if not rows or "gpu_mhz" not in rows[0]:
        print("\nGPU state per inference: no gpu_mhz channel in the freq file (not a Jetson?)")
        return
    ts = [int(r["t_mono_ns"]) for r in rows]
    gpu = [float(r["gpu_mhz"]) if r["gpu_mhz"] != "" else None for r in rows]
    groups = {}
    for s in sorted(per):
        if s < skip:
            continue
        r = per[s]
        a_ = int(r["t_infer_start_ns"]) + int(float(r["pre_ms"]) * 1e6)
        b_ = a_ + int(float(r["inf_ms"]) * 1e6)
        lo = bisect.bisect_left(ts, a_)
        hi = bisect.bisect_right(ts, b_)
        if hi <= lo:                      # window shorter than the sample interval: use the last sample before it
            lo = max(0, lo - 1)
            hi = lo + 1
        vals = [g for g in gpu[lo:hi] if g is not None]
        if not vals:
            continue
        label = f"{vals[0]:.0f} MHz steady" if min(vals) == max(vals) else f"{min(vals):.0f}-{max(vals):.0f} MHz changing"
        groups.setdefault(label, []).append(float(r["inf_ms"]))
    if not groups:
        return
    print("\ninf_ms by GPU clock during the inference window (estimated window, 10 ms samples; see docstring):")
    n_all = sum(len(v) for v in groups.values())
    for label, v in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        print(f"  {label:26s} n={len(v):4d} ({100 * len(v) / n_all:3.0f}%)  p50 {q(v, .5):7.3f}  p95 {q(v, .95):7.3f}  "
              f"min {min(v):7.3f}  max {max(v):7.3f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--skip", type=int, default=50)
    a = ap.parse_args()
    p = f"{a.outdir}/{a.tag}"
    cam, per, dec, ctl = (load(f"{p}_{n}.csv") for n in ("camera", "perception", "decision", "control"))
    print(f"rows: camera {len(cam)}  perception {len(per)}  decision {len(dec)}  control {len(ctl)}")

    ts = [int(cam[s]["t_sensor_ns"]) for s in sorted(cam) if s >= a.skip]
    if len(ts) > 2:
        d = [(b - a_) / 1e6 for a_, b in zip(ts, ts[1:])]
        print(f"camera frame period ms: p50 {q(d, .5):.2f}  p95 {q(d, .95):.2f}  -> {1000 / st.mean(d):.2f} Hz achieved")
    h = {k: [] for k in ("cam_publish", "cam->perc", "perc_total", "pre", "inf", "post",
                         "perc->dec", "dec_total", "dec->ctrl", "ctrl_total", "e2e")}
    for s in sorted(ctl):
        if s < a.skip or s not in per or s not in dec or s not in cam:
            continue
        c, pr, d, t = cam[s], per[s], dec[s], ctl[s]
        h["cam_publish"].append((int(c["t_pub_end_ns"]) - int(c["t_pub_start_ns"])) / 1e6)
        h["cam->perc"].append((int(pr["t_recv_ns"]) - int(c["t_sensor_ns"])) / 1e6)
        h["perc_total"].append((int(pr["t_pub_ns"]) - int(pr["t_recv_ns"])) / 1e6)
        for k in ("pre", "inf", "post"):
            h[k].append(float(pr[f"{k}_ms"]))
        h["perc->dec"].append((int(d["t_recv_ns"]) - int(pr["t_pub_ns"])) / 1e6)
        h["dec_total"].append((int(d["t_pub_ns"]) - int(d["t_recv_ns"])) / 1e6)
        h["dec->ctrl"].append((int(t["t_recv_ns"]) - int(d["t_pub_ns"])) / 1e6)
        h["ctrl_total"].append((int(t["t_cmd_pre_ns"]) - int(t["t_recv_ns"])) / 1e6)
        h["e2e"].append(float(t["e2e_ms"]))
    print(f"per-hop latency (ms), frames with seq >= {a.skip} that reached control:")
    for k, v in h.items():
        show(k, v)
    seqs = [s for s in sorted(ctl) if s >= a.skip and s in cam]
    if seqs:
        freq_report(f"{p}_freq.csv", int(cam[seqs[0]]["t_sensor_ns"]), int(ctl[seqs[-1]]["t_cmd_pre_ns"]))
        inf_by_gpu_state(f"{p}_freq.csv", per, a.skip)


if __name__ == "__main__":
    main()
