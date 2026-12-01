#!/usr/bin/env python3
"""Stand-alone test of the Hailo backend (no ROS needed).

    python3 hailo_selftest.py --hef /usr/share/hailo-models/yolov8s_h8.hef --image bus.jpg --save bus_hailo.jpg

Prints the detections, per-call timing, and writes an image with the boxes drawn so that the box coordinates
(letterbox mapping, y/x order) can be checked by eye. Use a photo with people, a bus, a car, etc.
"""
import argparse
import statistics

import cv2

from hailo_backend import HailoBackend

COCO_PERSON = 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hef", default="/usr/share/hailo-models/yolov8s_h8.hef")
    ap.add_argument("--image", required=True)
    ap.add_argument("--save", default="")
    ap.add_argument("--calls", type=int, default=200)
    ap.add_argument("--conf", type=float, default=0.25)
    a = ap.parse_args()

    img = cv2.imread(a.image)
    if img is None:
        raise SystemExit(f"cannot read {a.image}")
    print(f"image {a.image}: {img.shape[1]}x{img.shape[0]}")
    be = HailoBackend(a.hef, conf=a.conf)
    print(f"HEF input '{be.in_name}', output '{be.out_name}'")

    for _ in range(10):
        be.predict(img)                       # warmup
    pre, inf, post, n = [], [], [], 0
    for _ in range(a.calls):
        dets, p, i, q = be.predict(img)
        pre.append(p); inf.append(i); post.append(q); n = len(dets)

    def q(v, f):
        s = sorted(v)
        return s[min(len(s) - 1, int(f * len(s)))]
    print(f"{a.calls} calls, {n} detections (conf >= {a.conf})")
    for name, v in (("pre", pre), ("inf", inf), ("post", post)):
        print(f"  {name:4s} ms  mean {statistics.mean(v):7.3f}  p50 {q(v, .5):7.3f}  p95 {q(v, .95):7.3f}  max {max(v):7.3f}")
    tot = [x + y + z for x, y, z in zip(pre, inf, post)]
    print(f"  all  ms  mean {statistics.mean(tot):7.3f}  p50 {q(tot, .5):7.3f}  p95 {q(tot, .95):7.3f}  max {max(tot):7.3f}")

    dets = be.predict(img)[0]
    for cx, cy, w, h, c, k in sorted(dets, key=lambda d: -d[4])[:15]:
        print(f"  class {int(k):2d}  conf {c:.2f}  centre ({cx:.0f},{cy:.0f})  size {w:.0f}x{h:.0f}")
        if a.save:
            p1, p2 = (int(cx - w / 2), int(cy - h / 2)), (int(cx + w / 2), int(cy + h / 2))
            cv2.rectangle(img, p1, p2, (0, 255, 0), 2)
            cv2.putText(img, f"{int(k)}:{c:.2f}", (p1[0], max(12, p1[1] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (0, 255, 0), 1)
    if a.save:
        cv2.imwrite(a.save, img)
        print("saved", a.save)
    be.close()


if __name__ == "__main__":
    main()
