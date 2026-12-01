#!/usr/bin/env python3
"""Fit the clock relation between the device (CLOCK_MONOTONIC) and the ESP32 (esp_timer) from the sync edges.

    python3 sync_fit.py --dev sync_dev_RUN.csv --esp RUN_sync.csv [--json sync_fit_RUN.json]

--dev  written by sync_pulse.py (start and end trains, appended to one file)
--esp  written by ina_logger_v2.py (run01_sync.csv: idx, t_us, t_s, level, host_time)
The edges are paired in order; extra ESP edges (noise when the wire is plugged in, ...) are tolerated by trying all
shifts and keeping the one whose offsets agree best, with equal levels. Model:  t_esp_us = a + b * (t_dev_us - x0)
(least squares over all paired edges, x0 = first device edge, so a is the offset at the start of the run and
(b - 1) * 1e6 is the drift in ppm). The residuals are printed: they are the sync error you can claim (plus the pin
write uncertainty). Use dev_to_esp_us(t_dev_ns) from this module to put device timestamps on the ESP32 time base.
"""
import argparse
import csv
import json
import statistics as st


def load_dev(path):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    ev = [(0.5 * (int(r["t_before_ns"]) + int(r["t_after_ns"])) / 1e3, int(r["level"]),
           (int(r["t_after_ns"]) - int(r["t_before_ns"])) / 2e3) for r in rows]   # (t_us, level, +- us)
    return sorted(ev)


def load_esp(path):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    return sorted((float(r["t_us"]), int(r["level"])) for r in rows)


def pair(dev, esp, min_overlap=6):
    """Pair device and ESP32 edges in order. Prefer shifts where EVERY device edge has an ESP32 partner with the same
    level (extra ESP32 edges are ignored); the score is the largest residual of a straight-line fit, because the two
    clocks drift apart over the run. Partial overlaps are only used if no full match exists."""
    cands = []
    for shift in range(-(len(dev) - min_overlap), len(esp) - min_overlap + 1):
        pairs, ok = [], True
        for i, d in enumerate(dev):
            j = i + shift
            if 0 <= j < len(esp):
                if esp[j][1] != d[1]:
                    ok = False
                    break
                pairs.append((d, esp[j]))
        if not ok or len(pairs) < min_overlap:
            continue
        _, _, _, res = fit(pairs)
        cands.append((len(pairs) < len(dev), max(abs(r) for r in res), shift, pairs))
    if not cands:
        return None
    cands.sort(key=lambda c: (c[0], c[1]))
    c = cands[0]
    if c[0]:
        print("WARNING: only a partial match of the device edges was found")
    return (c[1], c[2], c[3])


def fit(pairs):
    x = [d[0] for d, e in pairs]
    y = [e[0] for d, e in pairs]
    x0 = x[0]
    xs = [v - x0 for v in x]
    mx, my = st.mean(xs), st.mean(y)
    sxx = sum((v - mx) ** 2 for v in xs)
    b = sum((v - mx) * (w - my) for v, w in zip(xs, y)) / sxx if sxx > 0 else 1.0
    a = my - b * mx
    res = [w - (a + b * v) for v, w in zip(xs, y)]
    return a, b, x0, res


def dev_to_esp_us(fit_json, t_dev_ns):
    return fit_json["a_us"] + fit_json["b"] * (t_dev_ns / 1e3 - fit_json["x0_us"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", required=True)
    ap.add_argument("--esp", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    dev, esp = load_dev(a.dev), load_esp(a.esp)
    print(f"device edges {len(dev)}, ESP32 edges {len(esp)}")
    best = pair(dev, esp)
    if best is None:
        raise SystemExit("could not pair the edges (levels/intervals do not match); check wiring, ground and the files")
    _, shift, pairs = best
    a_us, b, x0, res = fit(pairs)
    ppm = (b - 1) * 1e6
    unc = max(d[2] for d, e in pairs)
    print(f"paired {len(pairs)} edges (ESP32 list shifted by {shift}); offset at first edge {a_us:.1f} us, "
          f"drift {ppm:+.1f} ppm")
    print(f"residuals: std {st.pstdev(res):.1f} us, max |r| {max(abs(r) for r in res):.1f} us; "
          f"pin-write uncertainty up to +-{unc:.1f} us")
    span_s = (pairs[-1][0][0] - pairs[0][0][0]) / 1e6
    print(f"time span of the paired edges {span_s:.1f} s" + ("  (WARNING: <5 s, drift is not determined)" if span_s < 5 else ""))
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"a_us": a_us, "b": b, "x0_us": x0, "drift_ppm": ppm, "n_edges": len(pairs),
                       "resid_std_us": st.pstdev(res), "resid_max_us": max(abs(r) for r in res)}, f, indent=1)
        print("wrote", a.json)


if __name__ == "__main__":
    main()
