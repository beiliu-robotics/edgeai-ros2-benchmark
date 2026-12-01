#!/usr/bin/env python3
"""Live-camera runs: camera frame interval (spacing of cap.read() returns = t_sensor), drops, latency, interrupts.
  python3 live_check.py ~/work/runs L1 L2"""
import collections, csv, glob, json, os, statistics as st, sys

PATS = ("xhci", "gk20a", "host1x", "nvme", "hsp", "rtl88", "mmc", "eth")


def rows(p):
    with open(p) as f:
        return list(csv.DictReader(f))


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q / 100 * (len(v) - 1))))]


def irq(path):
    out = {}
    if not os.path.exists(path):
        return out
    lines = open(path).read().splitlines()
    ncpu = len(lines[0].split())
    for ln in lines[1:]:
        parts = ln.split()
        if len(parts) < ncpu + 1:
            continue
        name = " ".join(parts[ncpu + 1:])
        try:
            counts = [int(x) for x in parts[1:ncpu + 1]]
        except ValueError:
            continue
        out[parts[0] + " " + name] = counts
    return out


d = sys.argv[1]; pres = sys.argv[2:]
summ = collections.defaultdict(list)
for pre in pres:
    for mp in sorted(glob.glob(os.path.join(d, f"{pre}_*_meta.json"))):
        tag = os.path.basename(mp)[:-len("_meta.json")]
        meta = json.load(open(mp)); wu = int(meta.get("warmup_frames", 50))
        try:
            cam = rows(f"{d}/{tag}_camera.csv"); ctl = rows(f"{d}/{tag}_control.csv")
        except FileNotFoundError:
            continue
        ts = [int(r["t_sensor_ns"]) for r in cam if int(r["seq"]) >= wu]
        iv = [(b - a) / 1e6 for a, b in zip(ts, ts[1:])]
        e2e = [float(r["e2e_ms"]) for r in ctl if int(r["seq"]) >= wu]
        if not iv or not e2e:
            continue
        b0 = irq(f"{d}/blocks/{tag}_irq_before.txt"); b1 = irq(f"{d}/blocks/{tag}_irq_after.txt")
        irqs = []
        for k in b1:
            if k in b0 and any(p in k.lower() for p in PATS):
                dc = [y - x for x, y in zip(b0[k], b1[k])]
                if sum(dc) > 100:
                    irqs.append(f"{k.split()[-1][:14]}:{dc[0]}/{sum(dc)}")
        r = {"iv50": pct(iv, 50), "iv99": pct(iv, 99), "e50": pct(e2e, 50), "e99": pct(e2e, 99),
             "pub": len(ts), "ctl": len(e2e)}
        r["jit"] = r["iv99"] - r["iv50"]
        print(f"{tag:42s} interval p50 {r['iv50']:6.2f} p99 {r['iv99']:6.2f} jitter {r['jit']:5.2f} ms | "
              f"frames {r['pub']}->{r['ctl']} | e2e p50 {r['e50']:6.2f} p99 {r['e99']:6.2f} | IRQ cpu0/all {' '.join(irqs)}")
        parts = tag.split("_")
        summ[("_".join(parts[:-3]), parts[-3])].append(r)
print("\nsummary (median over runs):")
for k in sorted(summ):
    v = summ[k]
    med = lambda key: st.median(x[key] for x in v)
    print(f"{k[0]:32s} {k[1]:8s} n={len(v):2d}  interval p50 {med('iv50'):6.2f}  p99 {med('iv99'):6.2f}  jitter {med('jit'):5.2f}  "
          f"e2e p50 {med('e50'):6.2f}  p99 {med('e99'):6.2f}  frames to control {med('ctl'):.0f}")
