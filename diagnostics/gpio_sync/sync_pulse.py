#!/usr/bin/env python3
"""Device side of the time sync: toggles one GPIO pin and logs the device clock at every edge.

Run it on the HOST of the device under test (not in the container: CLOCK_MONOTONIC is the same kernel clock, so the
timestamps are valid for the pipeline logs too). Call it once right BEFORE the run (label start) and once right AFTER
it (label end); the two pulse trains let sync_fit.py estimate both the clock offset and the clock drift.

    Jetson (Jetson.GPIO, 40-pin header pin 7 by default):
        sudo python3 sync_pulse.py --backend jetson --pin 7  --label start --out sync_dev_RUN.csv
    RPi5 (python3-gpiod 2.x, BCM GPIO17 = header pin 11 by default):
        sudo python3 sync_pulse.py --backend gpiod  --pin 17 --label start --out sync_dev_RUN.csv
    Without hardware (test of the logging only):  --backend dummy

Wiring: device GPIO pin -> ESP32 GPIO25, and a GROUND wire between the two boards. 3.3 V logic only.
Each call writes 2*pulses rows (rising and falling edge): label, idx, level, t_before_ns, t_after_ns, where the two
times are time.monotonic_ns() taken just before and just after the pin write; the edge happened in between, the
fit uses the midpoint (uncertainty = half the difference, normally well below 0.1 ms).
"""
import argparse
import csv
import glob
import os
import time


class Dummy:
    def __init__(self, pin): pass
    def set(self, level): pass
    def close(self): pass


class JetsonBackend:
    def __init__(self, pin):
        import Jetson.GPIO as GPIO
        self.GPIO, self.pin = GPIO, pin
        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)

    def set(self, level):
        self.GPIO.output(self.pin, self.GPIO.HIGH if level else self.GPIO.LOW)

    def close(self):
        self.GPIO.output(self.pin, self.GPIO.LOW)
        self.GPIO.cleanup(self.pin)


class GpiodBackend:
    """python3-gpiod 2.x (Debian 13 / Raspberry Pi OS trixie). On the Pi 5 the header pins are on the RP1 chip."""
    def __init__(self, pin):
        import gpiod
        from gpiod.line import Direction, Value
        self.V = Value
        path = None
        for p in sorted(glob.glob("/dev/gpiochip*")):
            try:
                with gpiod.Chip(p) as c:
                    if "rp1" in c.get_info().label.lower():
                        path = p
                        break
            except Exception:
                pass
        path = path or "/dev/gpiochip4"
        self.pin = pin
        self.req = gpiod.request_lines(path, consumer="sync_pulse", config={
            pin: gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)})
        print("gpiod chip", path)

    def set(self, level):
        self.req.set_value(self.pin, self.V.ACTIVE if level else self.V.INACTIVE)

    def close(self):
        self.req.set_value(self.pin, self.V.INACTIVE)
        self.req.release()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["jetson", "gpiod", "dummy"], required=True)
    ap.add_argument("--pin", type=int, default=None, help="Jetson: board pin (default 7); gpiod: BCM line (default 17)")
    ap.add_argument("--label", choices=["start", "end"], required=True)
    ap.add_argument("--out", required=True, help="CSV, rows are appended (header written if the file is new)")
    ap.add_argument("--pulses", type=int, default=5)
    ap.add_argument("--high-ms", type=float, default=20.0)
    ap.add_argument("--low-ms", type=float, default=20.0)
    a = ap.parse_args()
    pin = a.pin if a.pin is not None else (7 if a.backend == "jetson" else 17)
    be = {"jetson": JetsonBackend, "gpiod": GpiodBackend, "dummy": Dummy}[a.backend](pin)
    new = not os.path.exists(a.out)
    rows = []
    try:
        time.sleep(0.05)
        for i in range(a.pulses):
            for level, dwell in ((1, a.high_ms), (0, a.low_ms)):
                t0 = time.monotonic_ns()
                be.set(level)
                t1 = time.monotonic_ns()
                rows.append([a.label, len(rows), level, t0, t1])
                time.sleep(dwell / 1000.0)
    finally:
        be.close()
    with open(a.out, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["label", "idx", "level", "t_before_ns", "t_after_ns"])
        w.writerows(rows)
    d = [(r[4] - r[3]) / 1e3 for r in rows]
    print(f"{len(rows)} edges logged to {a.out}; pin write took {min(d):.0f}-{max(d):.0f} us")


if __name__ == "__main__":
    main()
