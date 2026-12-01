"""Shared helpers for the 4-node pipeline (camera -> perception -> decision -> control).

Time base: every node uses time.monotonic_ns() (CLOCK_MONOTONIC) for its logs, and the
camera puts its capture time into header.stamp (as monotonic ns, not wall-clock time).
This lets all four nodes and the sync-pulse log share one clock. All nodes run on one device.
"""
import csv
import os
import time


def now_ns() -> int:
    return time.monotonic_ns()


def ns_to_stamp(ns: int):
    return ns // 1_000_000_000, ns % 1_000_000_000


def stamp_to_ns(stamp) -> int:
    return int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)


def make_frame_id(seq: int, w: int, h: int) -> str:
    return f"{seq}|{w}|{h}"


def parse_frame_id(s: str):
    seq, w, h = s.split("|")
    return int(seq), int(w), int(h)


class CsvLog:
    """Buffered CSV writer: flushes every `every` rows and on close."""

    def __init__(self, path, header, every=100):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.f = open(path, "w", newline="")
        self.w = csv.writer(self.f)
        self.w.writerow(header)
        self.n = 0
        self.every = every

    def row(self, *values):
        self.w.writerow(values)
        self.n += 1
        if self.n % self.every == 0:
            self.f.flush()

    def close(self):
        if not self.f.closed:
            self.f.flush()
            self.f.close()


def pick_target(dets, target_class=-1):
    """dets: list of (cx, cy, w, h, conf, cls). Returns the best detection or None."""
    best = None
    for d in dets:
        if target_class >= 0 and int(d[5]) != target_class:
            continue
        if best is None or d[4] > best[4]:
            best = d
    return best


def decision_from_dets(dets, img_w, img_h, target_class=-1):
    """-> (error_x in [-1, 1], size = box height / image height, found 0/1)."""
    d = pick_target(dets, target_class)
    if d is None:
        return 0.0, 0.0, 0.0
    cx, _cy, _w, h, _conf, _cls = d
    err = (cx - img_w / 2.0) / (img_w / 2.0)
    return max(-1.0, min(1.0, err)), h / float(img_h), 1.0


def control_from_obs(err_x, size, found, k_ang=1.0, k_lin=1.0, target_size=0.5, v_max=0.5, w_max=1.0):
    """Simple proportional controller. Returns (linear_x, angular_z)."""
    if found < 0.5:
        return 0.0, 0.0
    ang = max(-w_max, min(w_max, -k_ang * err_x))
    lin = max(0.0, min(v_max, k_lin * (target_size - size)))
    return lin, ang
