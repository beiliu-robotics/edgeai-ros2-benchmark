#!/usr/bin/env python3
"""
bench_merge.py -- run on the HOST.
Usage: python3 bench_merge.py <runner.csv> <freq_samples.csv> <out_merged.csv>
freq_samples.csv columns: t_unix,freq_mhz,load  (from gpu_freq_sampler.py)
For each iteration, aggregates freq/load samples with t_start <= t <= t_end.
"""
import csv, sys, bisect

run_csv, freq_csv, out_csv = sys.argv[1:4]
T, F, L = [], [], []
with open(freq_csv) as f:
    for r in csv.DictReader(f):
        try:
            t = float(r["t_unix"]); fr = float(r["freq_mhz"])
        except (ValueError, KeyError):
            continue
        try:
            ld = float(r.get("load", ""))
        except ValueError:
            ld = float("nan")
        T.append(t); F.append(fr); L.append(ld)
if not T:
    sys.exit("no frequency samples read")

rows = list(csv.DictReader(open(run_csv)))
out = []
for r in rows:
    t0, t1 = float(r["t_start"]), float(r["t_end"])
    i0, i1 = bisect.bisect_left(T, t0), bisect.bisect_right(T, t1)
    fs, ls = F[i0:i1], [x for x in L[i0:i1] if x == x]
    r2 = dict(r)
    r2["n_freq_samples"] = len(fs)
    r2["freq_min_mhz"] = min(fs) if fs else ""
    r2["freq_max_mhz"] = max(fs) if fs else ""
    r2["freq_mean_mhz"] = f"{sum(fs)/len(fs):.1f}" if fs else ""
    r2["load_mean"] = f"{sum(ls)/len(ls):.1f}" if ls else ""
    out.append(r2)

with open(out_csv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
    w.writeheader(); w.writerows(out)

empty = sum(1 for r in out if r["n_freq_samples"] == 0)
print(f"wrote {out_csv}: {len(out)} iterations, {empty} with no freq samples "
      f"(sampler window {T[0]:.3f}..{T[-1]:.3f})")
if empty:
    print("WARNING: sampler did not cover the whole run -> start sampler BEFORE the runner, stop AFTER")
