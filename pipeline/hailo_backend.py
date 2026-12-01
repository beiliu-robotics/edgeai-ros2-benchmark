"""Hailo-8 detection backend for the perception node (RPi5 + AI HAT+).

Model: Hailo-8 HEF of YOLOv8 with on-chip NMS, e.g. /usr/share/hailo-models/yolov8s_h8.hef
       input  UINT8 NHWC 640x640x3 (RGB),
       output FLOAT32 "HAILO NMS BY CLASS": per class an array (N, 5) = [y_min, x_min, y_max, x_max, score],
       coordinates normalised to the 640x640 network input (0..1).
The host side does what Ultralytics does before and after the network, so that both platforms see the same input
(letterbox, pad value 114) and the same confidence threshold:
    pre  = letterbox + BGR->RGB                       (host)
    inf  = send frame, run network + NMS on chip, receive result (the infer() call)
    post = map boxes back to the camera image, apply the confidence threshold   (host)
NOTE: for Hailo the NMS is inside "inf", for Ultralytics it is inside "post". Compare inf+post, not inf alone.

Returns the same tuple as UltralyticsBackend.predict():  (dets, pre_ms, inf_ms, post_ms)
with dets = [(cx, cy, w, h, conf, cls), ...] in pixels of the original camera image.
"""
import time

import numpy as np

NET_SIZE = 640
PAD_VALUE = 114


def letterbox(img_bgr, size=NET_SIZE):
    """Same geometry as Ultralytics LetterBox(auto=False): keep aspect ratio, pad to size x size, centred."""
    import cv2
    h, w = img_bgr.shape[:2]
    r = min(size / h, size / w)
    new_w, new_h = int(round(w * r)), int(round(h * r))
    dw, dh = (size - new_w) / 2, (size - new_h) / 2
    if (w, h) != (new_w, new_h):
        img_bgr = cv2.resize(img_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    out = cv2.copyMakeBorder(img_bgr, top, bottom, left, right, cv2.BORDER_CONSTANT,
                             value=(PAD_VALUE, PAD_VALUE, PAD_VALUE))
    return out, r, left, top


def parse_nms(per_class, r, left, top, orig_w, orig_h, conf_thr, size=NET_SIZE):
    """per_class: list (one entry per class) of arrays (N,5) [ymin,xmin,ymax,xmax,score], normalised."""
    dets = []
    for cls, arr in enumerate(per_class):
        a = np.asarray(arr)
        if a.size == 0:
            continue
        a = a.reshape(-1, 5)
        for ymin, xmin, ymax, xmax, score in a:
            if score < conf_thr:
                continue
            x1 = (xmin * size - left) / r
            y1 = (ymin * size - top) / r
            x2 = (xmax * size - left) / r
            y2 = (ymax * size - top) / r
            x1, x2 = max(0.0, min(orig_w, x1)), max(0.0, min(orig_w, x2))
            y1, y2 = max(0.0, min(orig_h, y1)), max(0.0, min(orig_h, y2))
            dets.append(((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1, float(score), float(cls)))
    return dets


class HailoBackend:
    def __init__(self, hef_path, conf=0.25):
        from contextlib import ExitStack
        from hailo_platform import (HEF, ConfigureParams, FormatType, HailoStreamInterface, InferVStreams,
                                    InputVStreamParams, OutputVStreamParams, VDevice)
        self.conf = conf
        self.hef = HEF(hef_path)
        self.vdevice = VDevice()
        cfg = ConfigureParams.create_from_hef(self.hef, interface=HailoStreamInterface.PCIe)
        self.ng = self.vdevice.configure(self.hef, cfg)[0]
        in_params = InputVStreamParams.make(self.ng, format_type=FormatType.UINT8)
        out_params = OutputVStreamParams.make(self.ng, format_type=FormatType.FLOAT32)
        in_info = self.hef.get_input_vstream_infos()[0]
        out_info = self.hef.get_output_vstream_infos()[0]
        self.in_name, self.out_name = in_info.name, out_info.name
        shape = tuple(in_info.shape)
        if shape != (NET_SIZE, NET_SIZE, 3):
            raise RuntimeError(f"unexpected HEF input shape {shape}, expected {(NET_SIZE, NET_SIZE, 3)}")
        self._stack = ExitStack()
        self.pipeline = self._stack.enter_context(InferVStreams(self.ng, in_params, out_params))
        self._stack.enter_context(self.ng.activate(self.ng.create_params()))

    def _infer(self, rgb_640):
        """rgb_640: uint8 (640,640,3). Returns the per-class list of (N,5) arrays for batch item 0."""
        res = self.pipeline.infer({self.in_name: rgb_640[np.newaxis, ...]})
        return res[self.out_name][0]

    def predict(self, img_bgr):
        h, w = img_bgr.shape[:2]
        t0 = time.perf_counter()
        import cv2
        lb, r, left, top = letterbox(img_bgr)
        rgb = np.ascontiguousarray(cv2.cvtColor(lb, cv2.COLOR_BGR2RGB))
        t1 = time.perf_counter()
        per_class = self._infer(rgb)
        t2 = time.perf_counter()
        dets = parse_nms(per_class, r, left, top, w, h, self.conf)
        t3 = time.perf_counter()
        return dets, (t1 - t0) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3

    def close(self):
        import gc
        self._stack.close()
        self.pipeline = None
        self.ng = None
        self.vdevice.release()
        self.vdevice = None
        self.hef = None
        gc.collect()
