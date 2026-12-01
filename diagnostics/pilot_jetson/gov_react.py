import csv, sys, bisect, statistics as st
clock_f = sys.argv[1]; runs = sys.argv[2:]
rows = list(csv.reader(open(clock_f)))
hdr = rows[0]; data = rows[1:]
ti = 0; gi = hdr.index("gpu_mhz")
T = [float(r[ti]) for r in data]; G = [float(r[gi]) for r in data]
for f in runs:
    R = list(csv.DictReader(open(f)))
    meas = [r for r in R if r.get("phase","").startswith("meas")] or R[-100:]
    cls = {"at 306 for whole call":0, "up during inference":0, "up only after inference":0, "other":0}
    inf_by = {k:[] for k in cls}
    for r in meas:
        t0 = float(r["t_start"]); pre = float(r["preprocess_ms"])/1e3
        inf = float(r["inference_ms"])/1e3; t1 = float(r["t_end"])
        a = t0 + pre; b = a + inf
        i0 = bisect.bisect_left(T, t0); i1 = bisect.bisect_right(T, t1)
        ia = bisect.bisect_left(T, a); ib = bisect.bisect_right(T, b)
        w_all = G[i0:i1]; w_inf = G[ia:ib]
        if not w_all: cls["other"] += 1; continue
        if max(w_all) <= 306: k = "at 306 for whole call"
        elif w_inf and max(w_inf) > 306: k = "up during inference"
        elif max(w_all) > 306: k = "up only after inference"
        else: k = "other"
        cls[k] += 1; inf_by[k].append(float(r["inference_ms"]))
    print(f.split("/")[-1])
    for k, v in cls.items():
        m = ("median inf %.2f" % st.median(inf_by[k])) if inf_by[k] else ""
        print("   %-26s %3d  %s" % (k, v, m))
