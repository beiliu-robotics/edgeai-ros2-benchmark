#!/usr/bin/env python3
"""Control node: /target -> /cmd_vel (geometry_msgs/Twist). The log has both ends of the loop:
t_sensor (from the header) and the time of the cmd_vel publication, so L_e2e = t_cmd - t_sensor."""
import argparse

import rclpy
from geometry_msgs.msg import Twist, Vector3Stamped
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy

from common import CsvLog, control_from_obs, now_ns, parse_frame_id, stamp_to_ns


class Control(Node):
    def __init__(self, a):
        super().__init__("control")
        self.a = a
        qos = QoSProfile(depth=a.qos_depth, history=HistoryPolicy.KEEP_LAST,
                         reliability=ReliabilityPolicy.RELIABLE if a.reliable else ReliabilityPolicy.BEST_EFFORT)
        self.pub = self.create_publisher(Twist, "cmd_vel", qos)
        self.sub = self.create_subscription(Vector3Stamped, "target", self.cb, qos)
        self.log = CsvLog(f"{a.outdir}/{a.tag}_control.csv",
                          ["seq", "t_sensor_ns", "t_recv_ns", "t_cmd_pre_ns", "t_cmd_post_ns", "e2e_ms", "lin_x", "ang_z"])

    def cb(self, msg):
        t_recv = now_ns()
        seq, _, _ = parse_frame_id(msg.header.frame_id)
        lin, ang = control_from_obs(msg.vector.x, msg.vector.y, msg.vector.z)
        cmd = Twist()
        cmd.linear.x, cmd.angular.z = lin, ang
        t_pre = now_ns()
        self.pub.publish(cmd)
        t_post = now_ns()
        t_sensor = stamp_to_ns(msg.header.stamp)
        self.log.row(seq, t_sensor, t_recv, t_pre, t_post, (t_pre - t_sensor) / 1e6, lin, ang)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--qos-depth", type=int, default=1)
    ap.add_argument("--reliable", type=int, default=1)
    a = ap.parse_args()
    rclpy.init()
    node = Control(a)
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
