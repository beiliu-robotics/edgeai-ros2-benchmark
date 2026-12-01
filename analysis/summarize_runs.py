#!/usr/bin/env python3
"""One row per run (and a repeatability table per configuration) from the files in the runs directory. stdlib only.

    python3 summarize_runs.py --prefix b1_ [--outdir ~/work/runs] [--skip 50] [--csv ~/work/runs/summary_b1.csv]

Config = tag without the trailing _r<rep>. The table shows, over the repetitions of a config: median of e2e p50, its
min-max spread, median of e2e p95, inf p50, loop rate, lost frames, mean CPU clock, mean GPU clock (Jetson).
"""
import argparse
import csv
import glob
import json
import os
import statistics as st


def rd(path):
    try:
        with open(path) as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def pct(v, f):
    s = sorted(v)
    return s[min(len(s) - 1, int(f * len(s)))] if s else float("nan")


def summarize(outdir, tag, skip):
    cam, per, ctl = (rd(f"{outdir}/{tag}_{n}.csv") for n in ("camera", "perception", "control"))
    try:
        meta = json.load(open(f"{outdir}/{tag}_meta.json"))
    except Exception:
        meta = {}
    cs = {int(r["seq"]): r for r in ctl}
    pe = {int(r["seq"]): r for r in per}
    seqs = sorted(s for s in cs if s >= skip and s in pe)
    if not seqs:
        return None
    e2e = [float(cs[s]["e2e_ms"]) for s in seqs]
    row = {"tag": tag, "config": tag.rsplit("_r", 1)[0], "rep": meta.get("rep", ""),
           "power_mode": meta.get("power_mode", ""), "clocks": meta.get("clocks", ""), "governor": meta.get("governor", ""),
           "model": meta.get("model_name", ""), "frames_published": len(cam), "n_measured": len(e2e),
           "lost": max(0, (len(cam) - skip) - len(e2e)),
           "e2e_p50": st.median(e2e), "e2e_p95": pct(e2e, .95), "e2e_p99": pct(e2e, .99), "e2e_max": max(e2e)}
    for k in ("pre", "inf", "post"):
        row[f"{k}_p50"] = st.median(float(pe[s][f"{k}_ms"]) for s in seqs)
    row["cam_to_perc_p50"] = st.median((int(pe[s]["t_recv_ns"]) - int(pe[s]["t_sensor_ns"])) / 1e6 for s in seqs)
    t = [int(cs[s]["t_cmd_pre_ns"]) for s in seqs]
    row["loop_hz"] = (len(t) - 1) / ((t[-1] - t[0]) / 1e9) if len(t) > 1 else float("nan")
    fr = rd(f"{outdir}/{tag}_freq.csv")
    if fr:
        t0, t1 = int(cam[[int(r["seq"]) for r in cam].index(seqs[0])]["t_sensor_ns"]) if cam else 0, t[-1]
        sel = [r for r in fr if t0 <= int(r["t_mono_ns"]) <= t1]
        for name, cols in (("cpu_mhz_mean", [c for c in fr[0] if c.startswith("cpu") and c.endswith("_mhz")]),
                           ("gpu_mhz_mean", ["gpu_mhz"] if "gpu_mhz" in fr[0] else []),
                           ("tj_c_max", ["temp_tj-thermal_c"] if "temp_tj-thermal_c" in fr[0] else
                            [c for c in fr[0] if c.startswith("temp_cpu")])):
            vals = [float(r[c]) for r in sel for c in cols if r.get(c, "") != ""]
            row[name] = (max(vals) if name == "tj_c_max" else st.mean(vals)) if vals else ""
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="b1_")
    ap.add_argument("--outdir", default=os.path.expanduser("~/work/runs"))
    ap.add_argument("--skip", type=int, default=50)
    ap.add_argument("--csv", default="")
    a = ap.parse_args()
    tags = sorted(os.path.basename(p)[:-len("_meta.json")] for p in glob.glob(f"{a.outdir}/{a.prefix}*_meta.json"))
    rows = [r for r in (summarize(a.outdir, t, a.skip) for t in tags) if r]
    if not rows:
        raise SystemExit(f"no runs with prefix {a.prefix} in {a.outdir}")
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print("wrote", a.csv)
    cfgs = {}
    for r in rows:
        cfgs.setdefault(r["config"], []).append(r)
    print(f"{'config':44s} {'n':>2s} {'e2e p50 med':>11s} {'min-max':>13s} {'e2e p95 med':>11s} {'inf p50':>8s} {'loop Hz':>7s} "
          f"{'lost':>5s} {'cpuMHz':>7s} {'gpuMHz':>7s}")
    for c, rs in cfgs.items():
        m = lambda k: st.median(float(r[k]) for r in rs)
        e = [r["e2e_p50"] for r in rs]
        cpu = [float(r["cpu_mhz_mean"]) for r in rs if r.get("cpu_mhz_mean", "") != ""]
        gpu = [float(r["gpu_mhz_mean"]) for r in rs if r.get("gpu_mhz_mean", "") != ""]
        print(f"{c:44s} {len(rs):2d} {m('e2e_p50'):11.2f} {min(e):6.2f}-{max(e):6.2f} {m('e2e_p95'):11.2f} {m('inf_p50'):8.2f} "
              f"{m('loop_hz'):7.2f} {m('lost'):5.0f} {st.mean(cpu) if cpu else float('nan'):7.0f} "
              f"{st.mean(gpu) if gpu else float('nan'):7.0f}")


if __name__ == "__main__":
    main()
