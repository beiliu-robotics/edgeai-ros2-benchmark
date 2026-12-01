#!/usr/bin/env python3
"""One line per block x model x resolution from block_power.py output:  python3 summarize_power.py m2_power.csv"""
import csv, statistics as st, collections, sys
rows = list(csv.DictReader(open(sys.argv[1])))
g = collections.defaultdict(list)
for r in rows:
    if r["kind"] == "run":
        parts = r["tag"].split("_")
        g[(r["block"], parts[-3], parts[-2])].append(r)
f = lambda v: f"{st.median(v):.3f} ({min(v):.3f}-{max(v):.3f})"
print(f"{'block':28s} {'model':8s} {'res':10s} n  {'P_W':21s}{'dP_W':21s}{'dE_mJ':19s}{'e2e_p50_ms':22s}cover_min")
for k in sorted(g):
    v = g[k]
    P = [float(x["mean_W"]) for x in v]
    dP = [float(x["dP_W"]) for x in v if x["dP_W"] != ""]
    dE = [float(x["dE_frame_J"]) * 1e3 for x in v if x["dE_frame_J"] != ""]
    e = [float(x["e2e_p50_ms"]) for x in v]; c = min(float(x["cover"]) for x in v)
    sdP = f(dP) if dP else "n/a"
    sdE = f"{st.median(dE):6.1f} ({min(dE):.1f}-{max(dE):.1f})" if dE else "n/a"
    print(f"{k[0]:28s} {k[1]:8s} {k[2]:10s} {len(v)}  {f(P):21s}{sdP:21s}{sdE:19s}{st.median(e):6.2f} ({min(e):.2f}-{max(e):.2f})  {c:.2f}")
