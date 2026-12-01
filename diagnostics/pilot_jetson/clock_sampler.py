#!/usr/bin/env python3
"""
clock_sampler.py -- run on the Jetson HOST (sudo). Samples GPU freq + load, 6 CPU core
freqs, and EMC freq (if readable) every ~2 ms. Writes CSV on Ctrl+C.
Usage: sudo python3 clock_sampler.py [interval_s=0.002] [out_csv=~/work/clock_samples.csv]
"""
import glob, os, signal, sys, time, csv

INTERVAL = float(sys.argv[1]) if len(sys.argv) > 1 else 0.002
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/work/clock_samples.csv")
if os.environ.get("SUDO_USER"):
    OUT = OUT.replace("/root/", f"/home/{os.environ['SUDO_USER']}/")

channels = []   # (name, path, divisor_to_unit)

gpu = [p for p in glob.glob("/sys/class/devfreq/*/cur_freq") if any(k in p.lower() for k in ("gpu", "ga10b"))]
if len(gpu) != 1:
    sys.exit(f"expected exactly one GPU devfreq cur_freq, found: {gpu}")
channels.append(("gpu_mhz", gpu[0], 1e6))
gpu_load = "/sys/devices/platform/17000000.gpu/load"
if os.path.exists(gpu_load):
    channels.append(("gpu_load", gpu_load, 1.0))

for i in range(64):
    p = f"/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq"
    if os.path.exists(p):
        channels.append((f"cpu{i}_mhz", p, 1e3))

emc_candidates = ["/sys/kernel/debug/bpmp/debug/clk/emc/rate"]
for p in emc_candidates:
    try:
        open(p).read()
        channels.append(("emc_mhz", p, 1e6))
        break
    except Exception:
        pass

handles = []
for name, path, div in channels:
    try:
        handles.append(open(path, "r"))
    except Exception as e:
        sys.exit(f"cannot open {path}: {e}")

print("channels:")
for name, path, div in channels:
    print(f"  {name:10s} {path}")
if not any(n == "emc_mhz" for n, _, _ in channels):
    print("  (EMC not readable -> not logged)")
print(f"interval {INTERVAL*1000:.1f} ms; output {OUT}; Ctrl+C to stop", flush=True)

stop = False
def _stop(*_):
    global stop
    stop = True
signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)

T, RAW = [], []
nxt = time.perf_counter()
while not stop:
    t = time.time()
    row = []
    for h in handles:
        try:
            h.seek(0)
            row.append(h.read().strip())
        except Exception:
            row.append("")
    T.append(t); RAW.append(row)
    nxt += INTERVAL
    d = nxt - time.perf_counter()
    if d > 0:
        time.sleep(d)
    else:
        nxt = time.perf_counter()   # fell behind, resync

with open(OUT, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["t_unix"] + [n for n, _, _ in channels])
    for t, row in zip(T, RAW):
        out = []
        for (n, _, div), v in zip(channels, row):
            try:
                x = float(v) / div
                out.append(f"{x:.1f}" if n != "gpu_load" else f"{x:.0f}")
            except ValueError:
                out.append("")
        w.writerow([f"{t:.6f}"] + out)

n = len(T)
if n > 1:
    gaps = sorted(b - a for a, b in zip(T, T[1:]))
    print(f"{n} samples over {T[-1]-T[0]:.1f} s; mean interval {1000*(T[-1]-T[0])/(n-1):.2f} ms; "
          f"p95 {1000*gaps[int(0.95*len(gaps))]:.2f} ms; max {1000*gaps[-1]:.1f} ms")
print(f"wrote {OUT}")
