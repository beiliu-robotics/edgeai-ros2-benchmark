#!/usr/bin/env python3
"""Does a run contain messages that did not come from its own camera node (other pipeline on the same DDS domain)?

    python3 check_crosstalk.py --prefix b1_ --outdir ~/work/runs

For every run: the camera node writes the capture time (t_sensor_ns) of each frame it published. Rows in the
perception / decision / control logs whose t_sensor_ns is NOT in that list came from somebody else's camera.
Also reports rows with a repeated seq (two sources using the same sequence numbers) and negative e2e values.
A clean run shows 0 foreign rows. stdlib only.
"""
import argparse
import csv
import glob
import os


def rd(p):
    try:
        with open(p) as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="b1_")
    ap.add_argument("--outdir", default=os.path.expanduser("~/work/runs"))
    a = ap.parse_args()
    tags = sorted(os.path.basename(p)[:-len("_camera.csv")] for p in glob.glob(f"{a.outdir}/{a.prefix}*_camera.csv"))
    print(f"{'tag':46s} {'cam':>4s} {'perc':>5s} {'foreign(p/d/c)':>15s} {'dup seq':>7s} {'neg e2e':>7s}  verdict")
    bad = 0
    for t in tags:
        cam = rd(f"{a.outdir}/{t}_camera.csv")
        own = {r["t_sensor_ns"] for r in cam}
        res, dup = [], 0
        for n in ("perception", "decision", "control"):
            rows = rd(f"{a.outdir}/{t}_{n}.csv")
            res.append(sum(1 for r in rows if r["t_sensor_ns"] not in own))
            if n == "perception":
                seqs = [r["seq"] for r in rows]
                dup = len(seqs) - len(set(seqs))
                nper = len(rows)
        ctl = rd(f"{a.outdir}/{t}_control.csv")
        neg = sum(1 for r in ctl if float(r["e2e_ms"]) < 0)
        verdict = "ok" if (sum(res) == 0 and dup == 0 and neg == 0) else "CROSS-TALK or duplicates"
        bad += verdict != "ok"
        print(f"{t:46s} {len(cam):4d} {nper:5d} {res[0]:5d}/{res[1]:3d}/{res[2]:3d} {dup:7d} {neg:7d}  {verdict}")
    print(f"\n{len(tags)} runs checked, {bad} with problems")


if __name__ == "__main__":
    main()
