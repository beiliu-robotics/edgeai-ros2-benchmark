#!/usr/bin/env python3
"""Capture the replay frames for Domain 3 (option D) with the C922 itself, in YUYV (uncompressed), saved as PNG.

Run inside the edge-bench container from /work/pipeline (needs camera_node.py next to it for the V4L2 controls):

  Preview (choose the exposure; 640x480 only, one PNG per exposure value):
    python3 capture_frames.py --preview --exposures 50,100,150,200,300 --outdir /work/frames/preview
  Final capture (same manual settings for all three sizes):
    python3 capture_frames.py --exposure 150 --outdir /work/frames --prefix scene1

For every size: open the camera in YUYV, apply manual exposure / gain / white balance / focus (camera_node's
apply_manual_controls, read back), discard frames so exposure and white balance settle, save one frame as PNG,
and write a JSON with the read-back controls, reported format, image statistics and sha256.
"""
import argparse
import hashlib
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from camera_node import apply_manual_controls  # noqa: E402

SIZES = [(640, 480), (1280, 720), (1920, 1080)]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def grab(a, w, h, exposure, n_discard, focus=None):
    cap = cv2.VideoCapture(a.device, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"YUYV"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    if not cap.isOpened():
        raise SystemExit("camera did not open")
    ctrls = apply_manual_controls(a.device, exposure, a.gain, a.wb_temp, a.focus if focus is None else focus)
    rw, rh = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fc = int(cap.get(cv2.CAP_PROP_FOURCC))
    fourcc = "".join(chr((fc >> (8 * i)) & 0xFF) for i in range(4))
    if (rw, rh) != (w, h) or fourcc != "YUYV":
        cap.release()
        raise SystemExit(f"camera gave {rw}x{rh} {fourcc}, wanted {w}x{h} YUYV")
    frames = []
    t0 = time.time()
    for i in range(n_discard + 3):
        ok, fr = cap.read()
        if not ok:
            cap.release()
            raise SystemExit(f"read failed at frame {i}")
        if i >= n_discard:
            frames.append(fr.copy())
    fps_seen = (n_discard + 3) / (time.time() - t0)
    cap.release()
    last = frames[-1]
    noise = float(np.mean(np.abs(frames[-1].astype(np.int16) - frames[-2].astype(np.int16))))
    gray = cv2.cvtColor(last, cv2.COLOR_BGR2GRAY)
    stats = {"mean_gray": round(float(gray.mean()), 1), "pct_saturated": round(float((gray >= 250).mean() * 100), 2),
             "pct_black": round(float((gray <= 5).mean() * 100), 2), "frame_to_frame_mean_abs_diff": round(noise, 2),
             "read_rate_fps": round(fps_seen, 2),
             "sharpness_lapvar": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1)}
    return last, ctrls, fourcc, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", type=int, default=0)
    ap.add_argument("--exposure", type=int, help="final capture: exposure in 100 us units")
    ap.add_argument("--preview", action="store_true", help="640x480 only, one PNG per value in --exposures")
    ap.add_argument("--exposures", default="50,100,150,200,300")
    ap.add_argument("--gain", type=int, default=0)
    ap.add_argument("--wb-temp", type=int, default=4000)
    ap.add_argument("--focus", type=int, default=0, help="focus_absolute (0 = far); used for the final capture")
    ap.add_argument("--focuses", default="", help="preview only: comma list of focus values to sweep, e.g. 0,20,40,60")
    ap.add_argument("--discard", type=int, default=30, help="frames thrown away before saving (settling)")
    ap.add_argument("--outdir", default="/work/frames")
    ap.add_argument("--prefix", default="scene1")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    if a.preview:
        focuses = [int(x) for x in a.focuses.split(",")] if a.focuses else [a.focus]
        for e in [int(x) for x in a.exposures.split(",")]:
            for fo in focuses:
                img, ctrls, fourcc, st = grab(a, 640, 480, e, a.discard, focus=fo)
                p = f"{a.outdir}/preview_exp{e}.png" if not a.focuses else f"{a.outdir}/preview_exp{e}_f{fo}.png"
                cv2.imwrite(p, img)
                print(f"exposure {e:4d} focus {fo:3d} (read back {ctrls['exposure_time_absolute']} / "
                      f"{ctrls['focus_absolute']}): {p}  {st}")
        return

    if a.exposure is None:
        raise SystemExit("give --exposure N for the final capture (use --preview first)")
    meta = {"captured_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "device": a.device,
            "settings": {"exposure": a.exposure, "gain": a.gain, "wb_temp": a.wb_temp, "focus": a.focus,
                         "discarded_frames": a.discard}, "frames": []}
    for w, h in SIZES:
        img, ctrls, fourcc, st = grab(a, w, h, a.exposure, a.discard)
        p = f"{a.outdir}/{a.prefix}_{w}x{h}.png"
        cv2.imwrite(p, img)
        back = cv2.imread(p)
        assert back is not None and back.shape == (h, w, 3) and np.array_equal(back, img), "PNG round trip failed"
        meta["frames"].append({"file": os.path.basename(p), "width": w, "height": h, "fourcc": fourcc,
                               "v4l2_ctrls_readback": ctrls, "stats": st, "sha256": sha256(p),
                               "bytes": os.path.getsize(p)})
        print(f"{w}x{h}: {p}  {st}  readback exposure {ctrls['exposure_time_absolute']}")
    jp = f"{a.outdir}/{a.prefix}_frames.json"
    with open(jp, "w") as f:
        json.dump(meta, f, indent=1)
    print("wrote", jp)


if __name__ == "__main__":
    main()
