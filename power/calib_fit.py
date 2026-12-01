#!/usr/bin/env python3
"""RPi5 shunt calibration after the R022 stack-solder (old Mac, from ~/tb).

  python3 calib_fit.py --ina calib1.csv --phases calib_20261112_1030.csv --offset-ms 80 \
      --j7c idle1=0.56 cpu4=1.39 idle2=0.57 cpu2=0.95 idle3=0.57

--ina     logger file recorded during calib_load.sh (any --rshunt; only the raw shunt column is used)
--phases  the calib_*.csv written by calib_load.sh on the Pi (copy it to the Mac first)
--offset-ms  Pi wall clock - Mac clock (clock_offset.py; 0 is fine: phases are 30-90 s, 5 s margins are used)
--j7c     mean J7-C current (A) you read in each phase
Prints per phase: mean shunt voltage (raw x 10 uV), mean bus voltage, and R = V_shunt / I_J7C;
the final value is the current-weighted mean over the load phases (cpu4, cpu2), which carry the smallest
relative reading error. Also prints the nominal value 0.1 || 0.022 = 0.01803 ohm for comparison.
"""
import argparse, bisect, csv, statistics as st

ap = argparse.ArgumentParser()
ap.add_argument("--ina", required=True); ap.add_argument("--phases", required=True)
ap.add_argument("--offset-ms", type=float, default=0.0); ap.add_argument("--margin", type=float, default=5.0)
ap.add_argument("--j7c", nargs="+", required=True, help="phase=amps ...")
a = ap.parse_args()
j7 = {k: float(v) for k, v in (x.split("=") for x in a.j7c)}
ht, vs, vb = [], [], []
with open(a.ina) as f:
    r = csv.DictReader(f)
    for row in r:
        if int(row["err"]) & 1:
            continue
        ht.append(float(row["host_time"])); vs.append(int(row["rpi5_shunt_raw"]) * 10e-6)
        vb.append((int(row["rpi5_bus_raw"]) >> 3) * 0.004)
ph = {}
for row in csv.DictReader(open(a.phases)):
    name, edge = row["phase"].rsplit("_", 1)
    ph.setdefault(name, {})[edge] = float(row["wall_s"]) - a.offset_ms / 1e3
nominal = 1 / (1 / 0.1 + 1 / 0.022)
print(f"{'phase':7s} {'n':>6s} {'V_shunt mV':>11s} {'V_bus V':>8s} {'I_J7C A':>8s} {'R ohm':>9s}")
load = []
for name, e in ph.items():
    if "start" not in e or "end" not in e:
        continue
    i, j = bisect.bisect_left(ht, e["start"] + a.margin), bisect.bisect_right(ht, e["end"] - a.margin)
    if j - i < 100:
        print(f"{name}: only {j - i} samples in the window (wrong file or offset?)"); continue
    v = st.fmean(vs[i:j]); b = st.fmean(vb[i:j]); I = j7.get(name)
    R = v / I if I else None
    print(f"{name:7s} {j - i:6d} {v * 1e3:11.3f} {b:8.3f} {I if I else float('nan'):8.3f} {R if R else float('nan'):9.5f}")
    if R and name.startswith("cpu"):
        load.append((I, R))
if load:
    Rw = sum(I * R for I, R in load) / sum(I for I, _ in load)
    print(f"\nR_eff (current-weighted, load phases) = {Rw:.5f} ohm   (nominal {nominal:.5f}, {100 * (Rw / nominal - 1):+.1f} %)")
    print(f"-> echo {Rw:.5f} > ~/tb/rshunt_rpi5.txt")
