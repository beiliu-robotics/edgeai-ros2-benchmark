#!/usr/bin/env python3
"""Option B: derive the 1280x720 and 640x480 replay frames from ONE C922 1920x1080 capture.

  1280x720 = the 1920x1080 frame scaled down (same field of view).
  640x480  = the central 4:3 part of the 1920x1080 frame (1440x1080, x offset 240) scaled down; this is the same
             geometry the C922 uses for its own 640x480 mode (checked on 2026-10-29 with the owl test frames).
  Scaling: cv2.INTER_AREA (area averaging, the usual choice for down-scaling).

  python3 derive_frames.py /work/frames/scene1_1920x1080.png --prefix scene1b --outdir /work/frames
Writes <prefix>_1920x1080.png (copy of the source), <prefix>_1280x720.png, <prefix>_640x480.png and
<prefix>_derived.json (method, source sha256, output sha256). PNG round trip is checked.
"""
import argparse
import hashlib
import json
import os
import shutil
import time

import cv2
import numpy as np


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="1920x1080 PNG captured with the C922 (YUYV)")
    ap.add_argument("--prefix", default="scene1b")
    ap.add_argument("--outdir", default="/work/frames")
    a = ap.parse_args()
    src = cv2.imread(a.source)
    if src is None or src.shape[:2] != (1080, 1920):
        raise SystemExit(f"need a 1920x1080 image, got {None if src is None else src.shape}")
    os.makedirs(a.outdir, exist_ok=True)
    out = {}
    p1080 = f"{a.outdir}/{a.prefix}_1920x1080.png"
    if os.path.abspath(p1080) != os.path.abspath(a.source):
        shutil.copyfile(a.source, p1080)
    out["1920x1080"] = (p1080, "copy of the source")
    img720 = cv2.resize(src, (1280, 720), interpolation=cv2.INTER_AREA)
    crop = src[:, 240:240 + 1440]                       # central 4:3 region, 1440x1080
    img480 = cv2.resize(crop, (640, 480), interpolation=cv2.INTER_AREA)
    for name, img, how in (("1280x720", img720, "resize 1920x1080 -> 1280x720, INTER_AREA"),
                           ("640x480", img480, "crop x=240..1679 (1440x1080, central 4:3) -> resize 640x480, INTER_AREA")):
        p = f"{a.outdir}/{a.prefix}_{name}.png"
        cv2.imwrite(p, img)
        back = cv2.imread(p)
        assert back is not None and np.array_equal(back, img), "PNG round trip failed"
        out[name] = (p, how)
    meta = {"created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "method": "option B (derived from one capture)",
            "source": {"file": os.path.basename(a.source), "sha256": sha256(a.source)},
            "frames": [{"file": os.path.basename(p), "size": k, "how": how, "sha256": sha256(p), "bytes": os.path.getsize(p)}
                       for k, (p, how) in out.items()]}
    jp = f"{a.outdir}/{a.prefix}_derived.json"
    with open(jp, "w") as f:
        json.dump(meta, f, indent=1)
    for fr in meta["frames"]:
        print(fr["size"], fr["file"], fr["sha256"][:12], fr["how"])
    print("wrote", jp)


if __name__ == "__main__":
    main()
