#!/usr/bin/env python3
"""Clock / temperature logger for pipeline runs (stdlib only, runs inside the container, no root needed).

Started by run_pipeline.py for every run (stopped with SIGINT). Writes <tag>_freq.csv with one row per sample:
    t_mono_ns   time.monotonic_ns()  = the same clock as all pipeline logs (CLOCK_MONOTONIC)
    t_unix      wall clock, for reference only
    cpuN_mhz    /sys/devices/system/cpu/cpuN/cpufreq/scaling_cur_freq   (RPi5 and Jetson)
    gpu_mhz, gpu_load   Jetson only: GPU devfreq cur_freq and /sys/devices/platform/17000000.gpu/load (0-1000)
    emc_mhz     Jetson only, only if /sys/kernel/debug/bpmp/debug/clk/emc/rate is readable (usually NOT inside the
                container: use clock_sampler.py on the host for EMC, or read it before/after with jetson_clocks --show)
    temp_<zone>_c   every /sys/class/thermal/thermal_zone*/temp
Also provides snapshot_state(): governors, min/max limits, GPU devfreq limits, temperatures, and (if the commands
exist in the container) vcgencmd get_throttled and nvpmodel -q. run_pipeline stores it in the metadata at the
start and at the end of every run.

Observer effect: this process uses some CPU (about 25 files read per sample). Default interval 10 ms; pin it to a
core the pipeline does not use (--pin freqlog=CPUS in run_pipeline.py) and mention it in Methods.

Stand-alone:  python3 freq_logger.py --out /work/runs/test_freq.csv --interval-ms 10   (Ctrl+C to stop)
"""
import argparse
import csv
import glob
import os
import shutil
import signal
import subprocess
import time


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return None


def discover():
    ch = []   # (column, path, divisor)
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        n = p.split("/")[5]                                  # "cpuN"
        ch.append((f"{n}_mhz", p, 1e3))
    ch.sort(key=lambda c: int(c[0][3:].split("_")[0]))
    gpu = [p for p in glob.glob("/sys/class/devfreq/*/cur_freq") if any(k in p.lower() for k in ("gpu", "ga10b"))]
    if len(gpu) == 1:
        ch.append(("gpu_mhz", gpu[0], 1e6))
    gl = "/sys/devices/platform/17000000.gpu/load"
    if os.path.exists(gl):
        ch.append(("gpu_load", gl, 1.0))
    emc = "/sys/kernel/debug/bpmp/debug/clk/emc/rate"
    if _read(emc) is not None:
        ch.append(("emc_mhz", emc, 1e6))
    for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")):
        typ = _read(os.path.join(os.path.dirname(z), "type")) or os.path.basename(os.path.dirname(z))
        ch.append((f"temp_{typ.replace(' ', '_')}_c", z, 1e3))
    return ch


def snapshot_state():
    s = {"t_unix": time.time(), "t_mono_ns": time.monotonic_ns()}
    cpus = {}
    for d in sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq")):
        n = d.split("/")[5]
        cpus[n] = {k: _read(f"{d}/{k}") for k in ("scaling_governor", "scaling_min_freq", "scaling_max_freq",
                                                  "scaling_cur_freq", "cpuinfo_max_freq")}
    s["cpu"] = cpus
    gdir = [p for p in glob.glob("/sys/class/devfreq/*") if any(k in p.lower() for k in ("gpu", "ga10b"))]
    if len(gdir) == 1:
        g = gdir[0]
        s["gpu_devfreq"] = {k: _read(f"{g}/{k}") for k in ("governor", "min_freq", "max_freq", "cur_freq")}
    s["temps_c"] = {}
    for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")):
        typ = _read(os.path.join(os.path.dirname(z), "type")) or os.path.basename(os.path.dirname(z))
        v = _read(z)
        if v and v.lstrip("-").isdigit():
            s["temps_c"][typ] = int(v) / 1000
    for name, cmd in (("vcgencmd_throttled", ["vcgencmd", "get_throttled"]),
                      ("vcgencmd_temp", ["vcgencmd", "measure_temp"]),
                      ("nvpmodel", ["nvpmodel", "-q"])):
        if shutil.which(cmd[0]):
            try:
                s[name] = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
            except Exception as e:
                s[name] = f"error: {e}"
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval-ms", type=float, default=10.0)
    a = ap.parse_args()
    ch = discover()
    handles = []
    for name, path, div in ch:
        try:
            handles.append(open(path, "r"))
        except Exception:
            handles.append(None)
    stop = False

    def _stop(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    iv = a.interval_ms / 1000.0
    rows = []
    nxt = time.perf_counter()
    while not stop:
        tm, tu = time.monotonic_ns(), time.time()
        raw = []
        for h in handles:
            if h is None:
                raw.append("")
                continue
            try:
                h.seek(0)
                raw.append(h.read().strip())
            except Exception:
                raw.append("")
        rows.append((tm, tu, raw))
        nxt += iv
        d = nxt - time.perf_counter()
        if d > 0:
            time.sleep(d)
        else:
            nxt = time.perf_counter()
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_mono_ns", "t_unix"] + [c[0] for c in ch])
        for tm, tu, raw in rows:
            out = []
            for (n, _, div), v in zip(ch, raw):
                try:
                    x = float(v) / div
                    out.append(f"{x:.0f}" if n == "gpu_load" else f"{x:.1f}")
                except ValueError:
                    out.append("")
            w.writerow([tm, f"{tu:.6f}"] + out)
    if len(rows) > 1:
        gaps = sorted((b[0] - a_[0]) / 1e6 for a_, b in zip(rows, rows[1:]))
        print(f"{len(rows)} samples, interval p50 {gaps[len(gaps)//2]:.2f} ms  p95 {gaps[int(.95*len(gaps))]:.2f} ms  "
              f"max {gaps[-1]:.1f} ms; channels: {', '.join(c[0] for c in ch)}")


if __name__ == "__main__":
    main()
