#!/usr/bin/env python3
"""Print a coarse time series of one logger channel, plus the marker times (Enter presses).

    python3 series.py decay01 [--channel jetson] [--step 5]

Reads decay01.csv and decay01_markers.csv (written by ina_logger.py). One line per --step seconds:
time since the first sample, mean current (mA), mean bus voltage (V), mean power (mW).
Markers are printed where they happen: #n is the order inside this file, id is the counter of the ESP32 (it keeps counting
between runs, so ids do not start at 0). stdlib only.
"""
import argparse
import csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix")
    ap.add_argument("--channel", default="jetson")
    ap.add_argument("--step", type=float, default=5.0)
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.prefix + ".csv")))
    t0 = float(rows[0]["t_s"])
    marks = []
    try:
        for m in csv.DictReader(open(a.prefix + "_markers.csv")):
            marks.append((float(m["t_s"]), m["id"]))
    except FileNotFoundError:
        pass
    ch = a.channel
    bins = {}
    for r in rows:
        k = int((float(r["t_s"]) - t0) // a.step)
        bins.setdefault(k, []).append((float(r[f"{ch}_mA"]), float(r[f"{ch}_V"]), float(r[f"{ch}_mW"])))
    print(f"channel {ch}, step {a.step:g} s ({len(rows)} samples)")
    print("   t_s     mA        V       mW")
    mk = sorted(marks)
    mi = 0
    for k in sorted(bins):
        t = k * a.step
        while mi < len(mk) and mk[mi][0] - t0 < t + a.step:
            print(f"  --- marker #{mi + 1} (id {mk[mi][1]}) at t = {mk[mi][0] - t0:.1f} s ---")
            mi += 1
        b = bins[k]
        n = len(b)
        print(f"{t:7.1f} {sum(x[0] for x in b) / n:8.1f} {sum(x[1] for x in b) / n:8.3f} {sum(x[2] for x in b) / n:9.1f}")


if __name__ == "__main__":
    main()
