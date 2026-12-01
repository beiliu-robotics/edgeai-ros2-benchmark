#!/usr/bin/env python3
"""Host logger for ina_sampler.ino (ESP32 + 3x INA219).

Usage:
    python3 ina_logger.py --port /dev/cu.usbserial-1130 --out run01 [--duration 60] [--rshunt 0.1] [--rshunt-rpi5 0.018]

v2.1 (2026-11-11): --rshunt-rpi5 / --rshunt-jetson / --rshunt-camera override --rshunt for one channel
(RPi5 channel after the R022 stack-solder). The values used are written to <out>_rshunt.txt.

Writes  run01.csv          one row per 500 Hz sample (raw + converted values)
        run01_markers.csv  one row per marker (press Enter while running)
        run01_status.csv   the once-per-second status frames from the ESP32
        run01_sync.csv     one row per edge on the ESP32 sync input (v2 firmware ina_sampler_v2.ino): idx, t_us, t_s, level
Stops after --duration seconds or on Ctrl-C.

Conversions (INA219, config 0x399F, gain /8, 12-bit):
    shunt voltage = raw * 10 uV;  current = shunt voltage / rshunt
    bus voltage   = (raw >> 3) * 4 mV;  power = bus voltage * current
The raw values are always saved, so calibration can be applied later without re-measuring.
"""
import argparse, csv, select, struct, sys, time

SYNC = b"\xAA\x55"
SAMPLE_FMT = "<IIhhhHHHHB"      # t_us, seq, shunt[3], bus[3], dur_us, err
MARKER_FMT = "<IH"
STATUS_FMT = "<IIIHI"           # v2 firmware: + sync_dropped
STATUS_FMT_V1 = "<IIIH"         # v1 firmware
SYNC_FMT = "<IB"                # t_us, level
SAMPLE_LEN = struct.calcsize(SAMPLE_FMT)
MARKER_LEN = struct.calcsize(MARKER_FMT)
STATUS_LEN = struct.calcsize(STATUS_FMT)
STATUS_LEN_V1 = struct.calcsize(STATUS_FMT_V1)
SYNC_LEN = struct.calcsize(SYNC_FMT)
ROLES = ["rpi5", "jetson", "camera"]
BAUD = 921600


def crc8(data: bytes) -> int:
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c


class Parser:
    """Pulls frames out of a byte stream; counts CRC errors and skipped bytes."""

    def __init__(self):
        self.buf = bytearray()
        self.crc_errors = 0
        self.skipped = 0

    def feed(self, data: bytes):
        self.buf += data
        out = []
        while True:
            i = self.buf.find(SYNC)
            if i < 0:
                # keep a possible half sync byte at the end
                keep = 1 if self.buf.endswith(SYNC[:1]) else 0
                self.skipped += len(self.buf) - keep
                del self.buf[:len(self.buf) - keep]
                break
            if i > 0:
                self.skipped += i
                del self.buf[:i]
            if len(self.buf) < 4:
                break
            ftype, length = self.buf[2], self.buf[3]
            total = 5 + length
            if len(self.buf) < total:
                break
            body = bytes(self.buf[2:4 + length])
            if crc8(body) != self.buf[4 + length]:
                self.crc_errors += 1
                del self.buf[:2]           # drop this sync and look for the next one
                continue
            out.append((ftype, bytes(self.buf[4:4 + length])))
            del self.buf[:total]
        return out


class Unwrap:
    """32-bit microsecond counter -> monotonically increasing integer."""

    def __init__(self):
        self.last = None
        self.offset = 0

    def __call__(self, t):
        if self.last is not None and t < self.last and self.last - t > 2**31:
            self.offset += 2**32
        self.last = t
        return t + self.offset


def convert(shunt_raw, bus_raw, rshunt):
    v_shunt_mv = shunt_raw * 0.01
    i_ma = v_shunt_mv / rshunt
    v_bus = (bus_raw >> 3) * 0.004
    return i_ma, v_bus, v_bus * i_ma


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--out", required=True, help="output file prefix")
    ap.add_argument("--duration", type=float, default=0, help="seconds, 0 = until Ctrl-C")
    ap.add_argument("--rshunt", type=float, default=0.1, help="shunt resistance in ohm (all channels)")
    for r in ROLES:
        ap.add_argument(f"--rshunt-{r}", type=float, default=None, help=f"shunt resistance of the {r} channel")
    args = ap.parse_args()

    rsh = [getattr(args, f"rshunt_{r}") or args.rshunt for r in ROLES]
    with open(args.out + "_rshunt.txt", "w") as f:
        f.write(" ".join(f"{r}={v}" for r, v in zip(ROLES, rsh)) + "\n")
    print("rshunt (ohm): " + ", ".join(f"{r} {v}" for r, v in zip(ROLES, rsh)), file=sys.stderr)
    import serial  # pip install pyserial
    ser = serial.Serial(args.port, BAUD, timeout=0.05)
    ser.reset_input_buffer()
    ser.write(b"X")
    time.sleep(0.2)
    ser.reset_input_buffer()

    parser, unwrap = Parser(), Unwrap()
    f_s = open(args.out + ".csv", "w", newline="")
    f_m = open(args.out + "_markers.csv", "w", newline="")
    f_t = open(args.out + "_status.csv", "w", newline="")
    f_y = open(args.out + "_sync.csv", "w", newline="")
    ws, wm, wt, wy = csv.writer(f_s), csv.writer(f_m), csv.writer(f_t), csv.writer(f_y)
    n_sync = 0
    head = ["seq", "t_us", "t_s", "host_time", "dur_us", "err"]
    for r in ROLES:
        head += [f"{r}_shunt_raw", f"{r}_bus_raw", f"{r}_mA", f"{r}_V", f"{r}_mW"]
    ws.writerow(head)
    wm.writerow(["id", "t_us", "t_s", "host_time"])
    wt.writerow(["t_us", "dropped_queue", "missed_ticks", "max_dur_us", "sync_dropped"])
    wy.writerow(["idx", "t_us", "t_s", "level", "host_time"])

    t_first = None
    n = 0
    last_seq = None
    seq_gaps = 0
    sensor_errs = [0, 0, 0]          # read failures per sensor (rpi5, jetson, camera)
    t_start = time.time()
    t_report = t_start
    watch_stdin = True
    ser.write(b"G")
    print("logging; press Enter to insert a marker, Ctrl-C to stop", file=sys.stderr)
    try:
        while True:
            if args.duration and time.time() - t_start >= args.duration:
                break
            if watch_stdin and select.select([sys.stdin], [], [], 0)[0]:
                if sys.stdin.readline() == "":      # stdin closed: stop watching it
                    watch_stdin = False
                else:
                    ser.write(b"M")
            data = ser.read(4096)
            host_t = time.time()
            for ftype, payload in parser.feed(data):
                if ftype == 1 and len(payload) == SAMPLE_LEN:
                    t, seq, s0, s1, s2, b0, b1, b2, dur, err = struct.unpack(SAMPLE_FMT, payload)
                    tu = unwrap(t)
                    if t_first is None:
                        t_first = tu
                    if last_seq is not None and seq != last_seq + 1:
                        seq_gaps += seq - last_seq - 1
                    last_seq = seq
                    for k in range(3):
                        if err >> k & 1:
                            sensor_errs[k] += 1
                    row = [seq, tu, f"{(tu - t_first) / 1e6:.6f}", f"{host_t:.6f}", dur, err]
                    for (sh, bu), rs in zip(((s0, b0), (s1, b1), (s2, b2)), rsh):
                        i_ma, v, p = convert(sh, bu, rs)
                        row += [sh, bu, f"{i_ma:.3f}", f"{v:.3f}", f"{p:.2f}"]
                    ws.writerow(row)
                    n += 1
                elif ftype == 2 and len(payload) == MARKER_LEN:
                    t, mid = struct.unpack(MARKER_FMT, payload)
                    tu = unwrap(t)
                    wm.writerow([mid, tu, f"{(tu - (t_first or tu)) / 1e6:.6f}", f"{host_t:.6f}"])
                    print(f"marker {mid}", file=sys.stderr)
                elif ftype == 3 and len(payload) in (STATUS_LEN, STATUS_LEN_V1):
                    st = struct.unpack(STATUS_FMT if len(payload) == STATUS_LEN else STATUS_FMT_V1, payload)
                    wt.writerow(st if len(st) == 5 else st + ("",))
                elif ftype == 4 and len(payload) == SYNC_LEN:
                    t, level = struct.unpack(SYNC_FMT, payload)
                    tu = unwrap(t)
                    wy.writerow([n_sync, tu, f"{(tu - (t_first or tu)) / 1e6:.6f}", level, f"{host_t:.6f}"])
                    n_sync += 1
                    print(f"sync edge {n_sync} level {level}", file=sys.stderr)
            if time.time() - t_report >= 1.0:
                t_report = time.time()
                print(f"samples {n}  seq_gaps {seq_gaps}  crc_errors {parser.crc_errors}  "
                      f"skipped_bytes {parser.skipped}  read_errors rpi5/jetson/camera "
                      f"{sensor_errs[0]}/{sensor_errs[1]}/{sensor_errs[2]}", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        ser.write(b"X")
        for f in (f_s, f_m, f_t, f_y):
            f.close()
        ser.close()
        print(f"done: {n} samples, {n_sync} sync edges, seq gaps {seq_gaps}, crc errors {parser.crc_errors}, "
              f"read errors rpi5/jetson/camera {sensor_errs[0]}/{sensor_errs[1]}/{sensor_errs[2]}", file=sys.stderr)
        if any(sensor_errs) or seq_gaps or parser.crc_errors:
            print("WARNING: this run is NOT clean (read errors, gaps or CRC errors)", file=sys.stderr)


if __name__ == "__main__":
    main()
