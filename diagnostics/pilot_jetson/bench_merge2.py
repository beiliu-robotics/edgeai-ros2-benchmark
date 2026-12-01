#!/usr/bin/env python3
"""
bench_merge2.py -- generic merge. Usage:
  python3 bench_merge2.py <runner.csv> <clock_samples.csv> <out_merged.csv>
For every channel column in clock_samples.csv (all except t_unix) adds <col>_min/_mean/_max
over the samples inside [t_start, t_end] of each iteration, plus n_samples.
"""
import csv, sys, bisect

run_csv, clk_csv, out_csv = sys.argv[1:4]
with open(clk_csv) as f:
    rd = csv.DictReader(f)
    cols = [c for c in rd.fieldnames if c != "t_unix"]
    T = []; V = {c: [] for c in cols}
    for r in rd:
        try:
            T.append(float(r["t_unix"]))
        except ValueError:
            continue
        for c in cols:
            try:
                V[c].append(float(r[c]))
            except ValueError:
                V[c].append(float("nan"))
if not T:
    sys.exit("no samples")

rows = list(csv.DictReader(open(run_csv)))
out = []
for r in rows:
    t0, t1 = float(r["t_start"]), float(r["t_end"])
    i0, i1 = bisect.bisect_left(T, t0), bisect.bisect_right(T, t1)
    r2 = dict(r); r2["n_samples"] = i1 - i0
    for c in cols:
        xs = [x for x in V[c][i0:i1] if x == x]
        r2[c + "_min"] = f"{min(xs):.1f}" if xs else ""
        r2[c + "_mean"] = f"{sum(xs)/len(xs):.1f}" if xs else ""
        r2[c + "_max"] = f"{max(xs):.1f}" if xs else ""
    out.append(r2)

with open(out_csv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
    w.writeheader(); w.writerows(out)

empty = sum(1 for r in out if r["n_samples"] == 0)
print(f"wrote {out_csv}: {len(out)} iterations, {empty} with no samples (sampler window {T[0]:.3f}..{T[-1]:.3f})")
if empty:
    print("WARNING: sampler did not cover the whole run -> start sampler BEFORE the runner, stop AFTER")
