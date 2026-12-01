#!/usr/bin/env python3
"""A13 accuracy check, step 3 (main Mac): mAP50-95 / mAP50 of every detection file, and the difference to FP32.

  python3 coco_eval.py --dir ~/a13          (reads ~/a13/coco500_instances.json and ~/a13/dets/*.json)

Reference per model and mode = the onnx_fp32 file. PASS if mAP50-95 is at most 2.0 points below the reference
(plan A13; deployed mode is the one that counts). Writes ~/a13/a13_results.csv.
"""
import argparse, contextlib, csv, glob, io, json, os

from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval


def evaluate(gt, path):
    dets = json.load(open(path))
    if not dets:
        return 0.0, 0.0
    with contextlib.redirect_stdout(io.StringIO()):
        dt = gt.loadRes(path)
        e = COCOeval(gt, dt, "bbox"); e.params.imgIds = sorted(gt.getImgIds())
        e.evaluate(); e.accumulate(); e.summarize()
    return e.stats[0] * 100, e.stats[1] * 100


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.expanduser("~/a13"))
    a = ap.parse_args()
    with contextlib.redirect_stdout(io.StringIO()):
        gt = COCO(f"{a.dir}/coco500_instances.json")
    rows = []
    for p in sorted(glob.glob(f"{a.dir}/dets/*.json")):
        if p.endswith("_meta.json"):
            continue
        model, *mid, mode = os.path.basename(p)[:-5].split("_")
        m95, m50 = evaluate(gt, p)
        rows.append({"model": model, "file": "_".join(mid), "mode": mode, "mAP50_95": round(m95, 2), "mAP50": round(m50, 2)})
    ref = {(r["model"], r["mode"]): r["mAP50_95"] for r in rows if r["file"] == "onnx_fp32"}
    print(f"{'model':8s} {'file':12s} {'mode':9s} {'mAP50-95':>9s} {'mAP50':>7s} {'vs FP32':>8s}  result")
    for r in sorted(rows, key=lambda r: (r["mode"], r["model"], r["file"])):
        rf = ref.get((r["model"], r["mode"]))
        r["delta"] = round(r["mAP50_95"] - rf, 2) if rf is not None else ""
        r["result"] = "" if rf is None or r["file"] == "onnx_fp32" else ("PASS" if r["delta"] >= -2.0 else "FAIL")
        d = f"{r['delta']:+.2f}" if r["delta"] != "" else "  n/a"
        print(f"{r['model']:8s} {r['file']:12s} {r['mode']:9s} {r['mAP50_95']:9.2f} {r['mAP50']:7.2f} {d:>8s}  {r['result']}")
    with open(f"{a.dir}/a13_results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\nwrote {a.dir}/a13_results.csv")


if __name__ == "__main__":
    main()
