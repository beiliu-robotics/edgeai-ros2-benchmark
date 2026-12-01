#!/usr/bin/env python3
"""summarize.py <merged1.csv> [merged2.csv ...]  (timed phase only; from bench_merge2.py output)"""
import csv, sys, statistics as st, collections, os

def f(r, k):
    try: return float(r[k])
    except (KeyError, ValueError): return float("nan")

def mean(xs):
    xs = [x for x in xs if x == x]
    return sum(xs) / len(xs) if xs else float("nan")

print("%-34s %6s %7s %7s %7s | %6s %6s | %6s %6s | %s" % (
    "run", "wall", "pre", "inf", "post", "gpuMHz", "load", "cpuMHz", "emcMHz", "gpu (min,max) top3"))
for p in sys.argv[1:]:
    rows = [r for r in csv.DictReader(open(p)) if r["phase"] == "timed"]
    name = os.path.basename(p).replace("merged_", "").replace(".csv", "")
    cpu_cols = [k for k in rows[0] if k.startswith("cpu") and k.endswith("_mhz_mean")]
    cpu = mean([mean([f(r, c) for c in cpu_cols]) for r in rows]) if cpu_cols else float("nan")
    c = collections.Counter((r.get("gpu_mhz_min", ""), r.get("gpu_mhz_max", "")) for r in rows)
    top = ", ".join("%s-%s:%d" % (a, b, n) for (a, b), n in c.most_common(3))
    print("%-34s %6.2f %7.2f %7.2f %7.2f | %6.0f %6.0f | %6.0f %6.0f | %s" % (
        name, mean([f(r, "wall_ms") for r in rows]),
        mean([f(r, "preprocess_ms") for r in rows]), mean([f(r, "inference_ms") for r in rows]),
        mean([f(r, "postprocess_ms") for r in rows]),
        mean([f(r, "gpu_mhz_mean") for r in rows]), mean([f(r, "gpu_load_mean") for r in rows]),
        cpu, mean([f(r, "emc_mhz_mean") for r in rows]), top))
