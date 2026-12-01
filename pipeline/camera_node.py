#!/usr/bin/env python3
"""Camera node: publishes sensor_msgs/Image on /image_raw with header.stamp = capture time (monotonic ns).

Live mode:   --device 0 --width 640 --height 480 --fps 15 [--fourcc YUYV|MJPG] [--exposure N]   (V4L2, default MJPG)
Test mode:   --image /work/bus_480p.jpg --fps 15            (static image, fixed rate; no camera needed)
Stops after --frames frames (warmup frames included).
"""
import argparse
import array
import json
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import Image

from common import CsvLog, make_frame_id, now_ns, ns_to_stamp


# ---- V4L2 controls through ioctl (stdlib only; the container has no v4l2-ctl) ----
import fcntl
import os
import struct

VIDIOC_G_CTRL = 0xC008561B   # _IOWR('V', 27, struct v4l2_control {u32 id; s32 value})
VIDIOC_S_CTRL = 0xC008561C   # _IOWR('V', 28, ...)
CTRL = {"auto_exposure": 0x009A0901, "exposure_time_absolute": 0x009A0902, "exposure_dynamic_framerate": 0x009A0903,
        "gain": 0x00980913, "white_balance_automatic": 0x0098090C, "white_balance_temperature": 0x0098091A,
        "focus_automatic_continuous": 0x009A090C, "focus_absolute": 0x009A090A}


def v4l2_set(fd, name, value):
    buf = bytearray(struct.pack("Ii", CTRL[name], int(value)))
    fcntl.ioctl(fd, VIDIOC_S_CTRL, buf)


def v4l2_get(fd, name):
    buf = bytearray(struct.pack("Ii", CTRL[name], 0))
    fcntl.ioctl(fd, VIDIOC_G_CTRL, buf)
    return struct.unpack("Ii", bytes(buf))[1]


def apply_manual_controls(device, exposure, gain, wb_temp, focus):
    """Manual exposure (units of 100 us), fixed gain, white balance and focus. Order matters: auto_exposure
    must be set to 1 (manual) before the exposure time is accepted. Returns the values read back."""
    fd = os.open(f"/dev/video{device}", os.O_RDWR)
    try:
        for name, value in (("auto_exposure", 1), ("exposure_dynamic_framerate", 0),
                            ("exposure_time_absolute", exposure), ("gain", gain),
                            ("white_balance_automatic", 0), ("white_balance_temperature", wb_temp),
                            ("focus_automatic_continuous", 0), ("focus_absolute", focus)):
            v4l2_set(fd, name, value)
        return {name: v4l2_get(fd, name) for name in CTRL}
    finally:
        os.close(fd)


class Camera(Node):
    def __init__(self, a):
        super().__init__("camera")
        self.a = a
        qos = QoSProfile(depth=a.qos_depth, history=HistoryPolicy.KEEP_LAST,
                         reliability=ReliabilityPolicy.RELIABLE if a.reliable else ReliabilityPolicy.BEST_EFFORT)
        self.pub = self.create_publisher(Image, "image_raw", qos)
        self.log = CsvLog(f"{a.outdir}/{a.tag}_camera.csv",
                          ["seq", "t_sensor_ns", "t_pub_start_ns", "t_pub_end_ns", "width", "height"])
        self.cap = None
        self.static = None
        self.fourcc_actual = ""
        self.ctrls = {}
        if a.image:
            img = cv2.imread(a.image)
            if img is None:
                raise SystemExit(f"cannot read {a.image}")
            self.static = img
            self.w, self.h, self.fps_actual = img.shape[1], img.shape[0], a.fps
        else:
            cap = cv2.VideoCapture(a.device, cv2.CAP_V4L2)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*a.fourcc))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, a.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, a.height)
            cap.set(cv2.CAP_PROP_FPS, a.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if not cap.isOpened():
                raise SystemExit("camera did not open")
            self.cap = cap
            if a.exposure >= 0:
                self.ctrls = apply_manual_controls(a.device, a.exposure, a.gain, a.wb_temp, a.focus)
            self.w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            self.h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            self.fps_actual = cap.get(cv2.CAP_PROP_FPS)
            fc = int(cap.get(cv2.CAP_PROP_FOURCC))
            self.fourcc_actual = "".join(chr((fc >> (8 * i)) & 0xFF) for i in range(4))
        with open(f"{a.outdir}/{a.tag}_camera_meta.json", "w") as f:
            json.dump({"mode": "image" if a.image else "live", "width": self.w, "height": self.h,
                       "fps_requested": a.fps, "fps_reported": self.fps_actual,
                       "device": a.device, "image": a.image, "fourcc_requested": a.fourcc, "fourcc_reported": self.fourcc_actual, "v4l2_ctrls_readback": self.ctrls, "frames": a.frames}, f, indent=1)

    def run(self):
        a = self.a
        t_wait = time.time()
        while self.pub.get_subscription_count() < 1 and time.time() - t_wait < 15:
            time.sleep(0.05)
        period = 1.0 / a.fps
        next_t = time.monotonic()
        saved_check_frame = False
        for seq in range(a.frames):
            if self.cap is not None:
                ok, frame = self.cap.read()
                t_sensor = now_ns()          # time when read() returned (approximation of capture time)
                if not ok:
                    self.get_logger().error("camera read failed")
                    break
            else:
                next_t += period
                delay = next_t - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                t_sensor = now_ns()
                frame = self.static
            if not saved_check_frame and seq == a.warmup_frames:
                cv2.imwrite(f"{a.outdir}/{a.tag}_frame{seq}.jpg", frame)   # scene check
                saved_check_frame = True
            msg = Image()
            msg.header.stamp.sec, msg.header.stamp.nanosec = ns_to_stamp(t_sensor)
            msg.header.frame_id = make_frame_id(seq, frame.shape[1], frame.shape[0])
            msg.height, msg.width = frame.shape[0], frame.shape[1]
            msg.encoding = "bgr8"
            msg.is_bigendian = 0
            msg.step = frame.shape[1] * 3
            # NOT `= frame.tobytes()`: rclpy checks bytes element by element (186 ms on the RPi5). array.array: 0.3 ms.
            msg.data = array.array('B', frame.tobytes())
            t_pub0 = now_ns()
            self.pub.publish(msg)
            t_pub1 = now_ns()
            self.log.row(seq, t_sensor, t_pub0, t_pub1, frame.shape[1], frame.shape[0])
        self.log.close()
        if self.cap is not None:
            self.cap.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--frames", type=int, default=350)
    ap.add_argument("--warmup-frames", type=int, default=50)
    ap.add_argument("--fps", type=float, default=15)
    ap.add_argument("--device", type=int, default=0)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--fourcc", default="MJPG", help="live mode pixel format: MJPG or YUYV")
    ap.add_argument("--exposure", type=int, default=-1,
                    help="live mode: manual exposure time in 100 us units (e.g. 30 = 3 ms); -1 = leave the camera as it is")
    ap.add_argument("--gain", type=int, default=0)
    ap.add_argument("--wb-temp", type=int, default=4000)
    ap.add_argument("--focus", type=int, default=0)
    ap.add_argument("--image", default="")
    ap.add_argument("--qos-depth", type=int, default=1)
    ap.add_argument("--reliable", type=int, default=1)
    a = ap.parse_args()
    rclpy.init()
    node = Camera(a)
    try:
        node.run()
    except KeyboardInterrupt:
        pass
    finally:
        node.log.close()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
