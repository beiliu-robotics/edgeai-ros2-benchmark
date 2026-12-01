#!/usr/bin/env python3
"""Measure (board clock - this Mac's clock) over SSH. Run on the Mac that runs the INA logger.
  python3 clock_offset.py user@jetson.local --label tr1_start      (appends to clock_offsets.csv)
Takes N samples; offset = board_time - midpoint(local before, local after); reports the sample with the shortest
round trip (its uncertainty is at most half that round trip)."""
import argparse, csv, os, subprocess, time
ap = argparse.ArgumentParser(); ap.add_argument("host"); ap.add_argument("--label", default="")
ap.add_argument("-n", type=int, default=10); ap.add_argument("--out", default="clock_offsets.csv")
a = ap.parse_args()
ctl = ["-o", "ControlMaster=auto", "-o", "ControlPath=/tmp/co_%r@%h", "-o", "ControlPersist=60"]
subprocess.run(["ssh"] + ctl + [a.host, "true"], check=True)       # open the shared connection first
best = None
for _ in range(a.n):
    t0 = time.time(); r = subprocess.run(["ssh"] + ctl + [a.host, "date +%s.%N"], capture_output=True, text=True); t1 = time.time()
    b = float(r.stdout.strip()); rtt = t1 - t0; off = b - (t0 + t1) / 2
    if best is None or rtt < best[0]: best = (rtt, off, t0)
rtt, off, t0 = best
print(f"{a.host}: offset board - mac = {off*1e3:+.1f} ms  (round trip {rtt*1e3:.1f} ms, uncertainty <= {rtt*1e3/2:.1f} ms)")
new = not os.path.exists(a.out)
with open(a.out, "a", newline="") as f:
    w = csv.writer(f)
    if new: w.writerow(["mac_time", "host", "label", "offset_ms", "rtt_ms"])
    w.writerow([f"{t0:.3f}", a.host, a.label, f"{off*1e3:.2f}", f"{rtt*1e3:.2f}"])
