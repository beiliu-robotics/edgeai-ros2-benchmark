#!/usr/bin/env python3
"""Domain 1: ROS 2 message transport between two processes on one board (no AI).
A publisher sends sensor_msgs/Image messages of a fixed size at --fps (reliable QoS, depth 1, same as the pipeline);
a subscriber in a separate process timestamps the arrival. Latency = arrival - publish start (same CLOCK_MONOTONIC).
Sizes: 64B, 64KB (Image 1 x N mono8) or WxH (BGR, like the camera frames).
Writes the run_pipeline layout (camera.csv = publisher, control.csv = subscriber, e2e = transport latency) so the
runners and block_power.py work unchanged.
  python3 dds_probe.py --tag x --size 1920x1080 --frames 350 --warmup-frames 50 --fps 15
"""
import argparse, array, csv, json, os, statistics as st, subprocess, sys, time

ME = os.path.abspath(__file__)


def nbytes(size):
    s = size.upper()
    if s.endswith("KB"):
        return int(s[:-2]) * 1024, None
    if s.endswith("B") and "X" not in s:
        return int(s[:-1]), None
    w, h = (int(x) for x in size.lower().split("x"))
    return w * h * 3, (w, h)


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q / 100 * (len(v) - 1))))]


def qos():
    from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
    return QoSProfile(depth=1, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.RELIABLE)


def run_sub(a):
    import rclpy
    from sensor_msgs.msg import Image
    rclpy.init()
    node = rclpy.create_node("probe_sub")
    rows = []

    def cb(msg):
        t = time.monotonic_ns()
        rows.append((int(msg.header.frame_id), msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec, t))

    node.create_subscription(Image, "probe", cb, qos())
    open(a.ready, "w").close()
    deadline = time.monotonic() + a.frames / a.fps + 60
    while rclpy.ok() and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
        if rows and rows[-1][0] >= a.frames - 1:
            break
    with open(a.subout, "w") as f:
        json.dump(rows, f)
    node.destroy_node(); rclpy.shutdown()


def run_pub(a):
    import rclpy
    from sensor_msgs.msg import Image
    rclpy.init()
    node = rclpy.create_node("probe_pub")
    pub = node.create_publisher(Image, "probe", qos())
    n, wh = nbytes(a.size)
    msg = Image()
    if wh:
        msg.width, msg.height, msg.encoding, msg.step = wh[0], wh[1], "bgr8", wh[0] * 3
    else:
        msg.width, msg.height, msg.encoding, msg.step = n, 1, "mono8", n
    msg.data = array.array("B", bytes(n))           # array assignment avoids the slow per-element check
    t0 = time.monotonic()
    while pub.get_subscription_count() < 1 and time.monotonic() - t0 < 30:
        rclpy.spin_once(node, timeout_sec=0.05)
    time.sleep(1.0)                                  # discovery settle
    rows, period, t_next = [], 1e9 / a.fps, time.monotonic_ns()
    for i in range(a.frames):
        now = time.monotonic_ns()
        if now < t_next:
            time.sleep((t_next - now) / 1e9)
        t_next += period
        ts = time.monotonic_ns()
        msg.header.frame_id = str(i)
        msg.header.stamp.sec, msg.header.stamp.nanosec = ts // 1_000_000_000, ts % 1_000_000_000
        pub.publish(msg)
        te = time.monotonic_ns()
        rows.append((i, ts, te))
        rclpy.spin_once(node, timeout_sec=0)
    time.sleep(1.0)
    with open(a.pubout, "w") as f:
        json.dump(rows, f)
    node.destroy_node(); rclpy.shutdown()


def launch(a):
    out = a.outdir; tag = a.tag
    ready, pubout, subout = f"/tmp/{tag}.ready", f"/tmp/{tag}_pub.json", f"/tmp/{tag}_sub.json"
    for p in (ready, pubout, subout):
        if os.path.exists(p):
            os.remove(p)
    common = ["--size", a.size, "--frames", str(a.frames), "--fps", str(a.fps), "--ready", ready,
              "--pubout", pubout, "--subout", subout, "--tag", tag]
    fl = None
    if a.freqlog_cpus:
        fl = subprocess.Popen(["taskset", "-c", a.freqlog_cpus, sys.executable,
                               os.path.join(os.path.dirname(ME), "freq_logger.py"),
                               "--out", f"{out}/{tag}_freq.csv", "--interval-ms", "10"])
    meta = {"tag": tag, "domain": "D1", "size": a.size, "bytes": nbytes(a.size)[0], "fps": a.fps, "frames": a.frames,
            "warmup_frames": a.warmup_frames, "pub_cpus": a.pub_cpus, "sub_cpus": a.sub_cpus, "qos": "reliable, depth 1",
            "start_wall_s": time.time(), "start_monotonic_ns": time.monotonic_ns()}
    for m in a.meta:
        k, _, v = m.partition("="); meta[k] = v
    sub = subprocess.Popen(["taskset", "-c", a.sub_cpus, sys.executable, ME, "--role", "sub"] + common)
    t0 = time.monotonic()
    while not os.path.exists(ready) and time.monotonic() - t0 < 60:
        time.sleep(0.1)
    pub = subprocess.Popen(["taskset", "-c", a.pub_cpus, sys.executable, ME, "--role", "pub"] + common)
    pub.wait(); sub.wait(timeout=60)
    import signal
    if fl:
        fl.send_signal(signal.SIGINT)
        try:
            fl.wait(timeout=10)
        except subprocess.TimeoutExpired:
            fl.kill()
    meta["end_wall_s"] = time.time(); meta["end_monotonic_ns"] = time.monotonic_ns()
    P = json.load(open(pubout)); S = json.load(open(subout))
    w, h = (nbytes(a.size)[1] or (nbytes(a.size)[0], 1))
    with open(f"{out}/{tag}_camera.csv", "w", newline="") as f:
        wr = csv.writer(f); wr.writerow(["seq", "t_sensor_ns", "t_pub_start_ns", "t_pub_end_ns", "width", "height"])
        for i, ts, te in P:
            wr.writerow([i, ts, ts, te, w, h])
    with open(f"{out}/{tag}_control.csv", "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["seq", "t_sensor_ns", "t_recv_ns", "t_cmd_pre_ns", "t_cmd_post_ns", "e2e_ms", "lin_x", "ang_z"])
        for i, ts, tr in S:
            wr.writerow([i, ts, tr, tr, tr, f"{(tr - ts) / 1e6:.4f}", 0, 0])
    meta["received"] = len(S); meta["lost"] = a.frames - len(S)
    json.dump(meta, open(f"{out}/{tag}_meta.json", "w"), indent=1)
    m = [r for r in S if r[0] >= a.warmup_frames]
    lat = [(tr - ts) / 1e6 for _, ts, tr in m]
    pubt = [(te - ts) / 1e6 for i, ts, te in P if i >= a.warmup_frames]
    with open(f"{out}/{tag}_analysis.txt", "w") as f:
        if lat:
            span = (m[-1][2] - m[0][1]) / 1e9
            f.write(f"L_e2e ms (n={len(lat)}, lost {a.frames - a.warmup_frames - len(lat)}): p50 {pct(lat,50):.3f}  "
                    f"p95 {pct(lat,95):.3f}  p99 {pct(lat,99):.3f}  max {max(lat):.3f}\n")
            f.write(f"loop rate {len(lat)/span:.2f} Hz\n")
        f.write(f"publish call ms p50 {pct(pubt,50):.3f}  p99 {pct(pubt,99):.3f}   size {a.size} = {nbytes(a.size)[0]} bytes\n")
    print(open(f"{out}/{tag}_analysis.txt").read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["launch", "pub", "sub"], default="launch")
    ap.add_argument("--tag", required=True); ap.add_argument("--size", required=True)
    ap.add_argument("--frames", type=int, default=350); ap.add_argument("--warmup-frames", type=int, default=50)
    ap.add_argument("--fps", type=float, default=15.0)
    ap.add_argument("--pub-cpus", default="1-3"); ap.add_argument("--sub-cpus", default="1-3")
    ap.add_argument("--freqlog-cpus", default=""); ap.add_argument("--outdir", default="/work/runs")
    ap.add_argument("--meta", action="append", default=[])
    ap.add_argument("--ready"); ap.add_argument("--pubout"); ap.add_argument("--subout")
    a = ap.parse_args()
    {"launch": launch, "pub": run_pub, "sub": run_sub}[a.role](a)


if __name__ == "__main__":
    main()
