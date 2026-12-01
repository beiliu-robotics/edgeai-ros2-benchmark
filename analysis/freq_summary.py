#!/usr/bin/env python3
"""Clock state inside the measured window of each run, from <tag>_freq.csv.
  python3 freq_summary.py ~/work/runs m1 m2 m3 m4 m5 m6 --filter OP4_25W_unlocked_s1"""
import collections, csv, glob, json, os, statistics as st, sys

def rows(p):
    with open(p) as f:
        return list(csv.DictReader(f))

d = sys.argv[1]; args = sys.argv[2:]
flt = None
if "--filter" in args:
    i = args.index("--filter"); flt = args[i + 1]; args = args[:i] + args[i + 2:]
for pre in args:
    for mp in sorted(glob.glob(os.path.join(d, f"{pre}_*_meta.json"))):
        tag = os.path.basename(mp)[:-len("_meta.json")]
        if flt and flt not in tag:
            continue
        try:
            meta = json.load(open(mp)); wu = int(meta.get("warmup_frames", 50))
            cam = [r for r in rows(f"{d}/{tag}_camera.csv") if int(r["seq"]) >= wu]
            ctl = [r for r in rows(f"{d}/{tag}_control.csv") if int(r["seq"]) >= wu]
            fq = rows(f"{d}/{tag}_freq.csv")
        except (FileNotFoundError, KeyError):
            continue
        if not cam or not ctl or not fq:
            continue
        a, b = int(cam[0]["t_pub_start_ns"]), int(ctl[-1]["t_cmd_post_ns"])
        w = [r for r in fq if a <= int(r["t_mono_ns"]) <= b]
        if not w:
            continue
        e2e = st.median(float(r["e2e_ms"]) for r in ctl)
        line = f"{tag:46s} e2e {e2e:6.2f}"
        if "gpu_mhz" in w[0]:
            c = collections.Counter(int(float(r["gpu_mhz"])) for r in w if r["gpu_mhz"])
            sh = " ".join(f"{k}:{100*v/len(w):.0f}%" for k, v in sorted(c.items()))
            gl = st.fmean(float(r["gpu_load"]) for r in w if r["gpu_load"]) / 10 if "gpu_load" in w[0] else float("nan")
            line += f"  GPU {sh:34s} load {gl:4.1f}%"
        cpus = [k for k in w[0] if k in ("cpu1_mhz", "cpu2_mhz", "cpu3_mhz")]
        if cpus:
            line += f"  CPU1-3 {st.fmean(float(r[k]) for r in w for k in cpus if r[k]):6.0f} MHz"
        tz = [k for k in w[0] if k.startswith("temp_")]
        if tz:
            line += f"  Tmax {max(float(r[k]) for r in w for k in tz if r[k]):4.1f}"
        print(line)
