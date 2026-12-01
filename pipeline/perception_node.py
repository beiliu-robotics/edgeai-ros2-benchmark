#!/usr/bin/env python3
"""Perception node: /image_raw -> detector -> /detections (geometry_msgs/PoseArray, no custom msg needed).

Mapping of one detection to a Pose:
    position.x = box centre x [px], position.y = box centre y [px], position.z = confidence
    orientation.x = box width [px], orientation.y = box height [px], orientation.z = class id, orientation.w = 1.0
header.stamp = capture time of the frame (copied from the camera), header.frame_id = "seq|width|height".

Backends:  ultralytics  (TensorRT .engine on the Jetson, .onnx on the RPi5 CPU)
           hailo        (RPi5 + AI HAT+, Hailo-8 .hef with on-chip NMS, see hailo_backend.py)
Writes <outdir>/<tag>.ready after warmup so the orchestrator knows when to start the camera.
"""
import argparse
import os
import sys

import numpy as np
import rclpy
from geometry_msgs.msg import Pose, PoseArray
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import Image

from common import CsvLog, now_ns, parse_frame_id, stamp_to_ns


class UltralyticsBackend:
    def __init__(self, path, conf=0.25, iou=0.7):
        from ultralytics import YOLO
        self.model = YOLO(path, task="detect")
        self.conf, self.iou = conf, iou      # same values as the Ultralytics defaults, written out on purpose

    def close(self):
        pass

    def predict(self, img):
        r = self.model.predict(img, conf=self.conf, iou=self.iou, verbose=False)[0]
        b = r.boxes
        xyxy = b.xyxy.cpu().numpy()
        conf = b.conf.cpu().numpy()
        cls = b.cls.cpu().numpy()
        dets = []
        for (x1, y1, x2, y2), c, k in zip(xyxy, conf, cls):
            dets.append(((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, float(c), float(k)))
        sp = r.speed   # ms: preprocess, inference, postprocess (Ultralytics' own timers)
        return dets, sp.get("preprocess", 0.0), sp.get("inference", 0.0), sp.get("postprocess", 0.0)


def make_backend(a):
    if a.backend == "ultralytics":
        return UltralyticsBackend(a.model, conf=a.conf)
    if a.backend == "hailo":
        from hailo_backend import HailoBackend
        return HailoBackend(a.model, conf=a.conf)
    raise SystemExit(f"backend {a.backend} not implemented yet")


class Perception(Node):
    def __init__(self, a):
        super().__init__("perception")
        self.a = a
        self.backend = make_backend(a)
        self.warmup()
        qos = QoSProfile(depth=a.qos_depth, history=HistoryPolicy.KEEP_LAST,
                         reliability=ReliabilityPolicy.RELIABLE if a.reliable else ReliabilityPolicy.BEST_EFFORT)
        self.pub = self.create_publisher(PoseArray, "detections", qos)
        self.sub = self.create_subscription(Image, "image_raw", self.cb, qos)
        self.log = CsvLog(f"{a.outdir}/{a.tag}_perception.csv",
                          ["seq", "t_sensor_ns", "t_recv_ns", "t_infer_start_ns", "t_infer_end_ns", "t_pub_ns",
                           "pre_ms", "inf_ms", "post_ms", "n_det"])
        open(f"{a.outdir}/{a.tag}.ready", "w").close()

    def warmup(self):
        import cv2
        img = cv2.imread(self.a.warmup_image) if self.a.warmup_image else None
        if img is None:
            img = np.zeros((self.a.height, self.a.width, 3), np.uint8)
        for _ in range(self.a.warmup_calls):
            self.backend.predict(img)      # first call is slow (engine load, allocations)

    def cb(self, msg):
        t_recv = now_ns()
        img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.width, 3)
        t0 = now_ns()
        dets, pre, inf, post = self.backend.predict(img)
        t1 = now_ns()
        out = PoseArray()
        out.header.stamp = msg.header.stamp
        out.header.frame_id = msg.header.frame_id
        for cx, cy, w, h, c, k in dets:
            p = Pose()
            p.position.x, p.position.y, p.position.z = float(cx), float(cy), float(c)
            p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w = float(w), float(h), float(k), 1.0
            out.poses.append(p)
        self.pub.publish(out)
        t_pub = now_ns()
        seq, _, _ = parse_frame_id(msg.header.frame_id)
        self.log.row(seq, stamp_to_ns(msg.header.stamp), t_recv, t0, t1, t_pub, pre, inf, post, len(dets))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--backend", default="ultralytics")
    ap.add_argument("--model", required=True)
    ap.add_argument("--conf", type=float, default=0.25, help="confidence threshold, same on all platforms")
    ap.add_argument("--warmup-image", default="")
    ap.add_argument("--warmup-calls", type=int, default=10)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--qos-depth", type=int, default=1)
    ap.add_argument("--reliable", type=int, default=1)
    a = ap.parse_args()
    rclpy.init()
    node = Perception(a)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.log.close()
        try:
            node.backend.close()       # release the Hailo device before Python tears down (avoids a segfault at exit)
        except Exception as e:         # never lose the logs because of the teardown
            print("backend close failed:", e, file=sys.stderr)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
