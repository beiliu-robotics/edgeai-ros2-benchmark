"""
GPU frequency sampler for Jetson (run on the HOST, not in the container).
Reads the GPU devfreq current frequency about every 1 ms and writes
(unix_time, freq_mhz) samples to a CSV when stopped with Ctrl+C.
"""
import csv
import glob
import sys
import time

OUT_CSV = "/home/user/work/gpu_freq_samples.csv"

candidates = glob.glob("/sys/class/devfreq/*/cur_freq")
gpu_nodes = [p for p in candidates if "gpu" in p.lower() or "ga10b" in p.lower()]

if len(gpu_nodes) != 1:
    print("Could not uniquely identify the GPU frequency file.")
    print("All devfreq cur_freq files found:")
    for p in candidates:
        print("  ", p)
    sys.exit(1)

path = gpu_nodes[0]
print("Using:", path)


def read_mhz():
    with open(path) as f:
        return int(f.read().strip()) / 1e6


LOAD_PATH = "/sys/devices/platform/17000000.gpu/load"


def read_load():
    with open(LOAD_PATH) as f:
        return int(f.read().strip())


print("Current frequency (MHz):", read_mhz())
print("Current load:", read_load())
print("Sampling... press Ctrl+C to stop and save.")

samples = []
try:
    while True:
        t = time.time()
        samples.append((t, read_mhz(), read_load()))
        time.sleep(0.001)
except KeyboardInterrupt:
    pass

with open(OUT_CSV, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["t_unix", "freq_mhz", "load"])
    w.writerows(samples)

print(f"Saved {len(samples)} samples to {OUT_CSV}")
