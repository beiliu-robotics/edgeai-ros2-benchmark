#!/usr/bin/env python3
"""Decision node: /detections -> /target (geometry_msgs/Vector3Stamped: x = horizontal error in [-1, 1],
y = target box height / image height, z = found 0/1). Header (stamp, frame_id) is copied through."""
import argparse

import rclpy
from geometry_msgs.msg import PoseArray, Vector3Stamped
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy

from common import CsvLog, decision_from_dets, now_ns, parse_frame_id, stamp_to_ns


class Decision(Node):
    def __init__(self, a):
        super().__init__("decision")
        self.a = a
        qos = QoSProfile(depth=a.qos_depth, history=HistoryPolicy.KEEP_LAST,
                         reliability=ReliabilityPolicy.RELIABLE if a.reliable else ReliabilityPolicy.BEST_EFFORT)
        self.pub = self.create_publisher(Vector3Stamped, "target", qos)
        self.sub = self.create_subscription(PoseArray, "detections", self.cb, qos)
        self.log = CsvLog(f"{a.outdir}/{a.tag}_decision.csv",
                          ["seq", "t_sensor_ns", "t_recv_ns", "t_pub_ns", "found"])

    def cb(self, msg):
        t_recv = now_ns()
        seq, w, h = parse_frame_id(msg.header.frame_id)
        dets = [(p.position.x, p.position.y, p.orientation.x, p.orientation.y, p.position.z, p.orientation.z)
                for p in msg.poses]
        err, size, found = decision_from_dets(dets, w, h, self.a.target_class)
        out = Vector3Stamped()
        out.header = msg.header
        out.vector.x, out.vector.y, out.vector.z = err, size, found
        self.pub.publish(out)
        self.log.row(seq, stamp_to_ns(msg.header.stamp), t_recv, now_ns(), int(found))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--target-class", type=int, default=-1)
    ap.add_argument("--qos-depth", type=int, default=1)
    ap.add_argument("--reliable", type=int, default=1)
    a = ap.parse_args()
    rclpy.init()
    node = Decision(a)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.log.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
