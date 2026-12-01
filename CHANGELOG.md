# Changelog — which code version produced which data

The tag `v1.0-thesis` contains the **last** version of every script, collected from the devices after the
experiments (see `provenance/`). Several scripts changed during the campaign (Nov 2026). Every change below
only **added** logging, waiting time, checks or new modes; none changed how a pipeline run measures latency or
how a run's energy is computed. Rounds that used an older version are listed so that each data set can be traced.

## Jetson orchestration (`orchestration/jetson/runner_jetson.sh`; older versions in `history/`)

| Version | Change | Rounds (data) |
|---|---|---|
| v1 (2026-11-04) | First block runner: settle → idle → (stressor + idle) → randomised runs → end idle; events with wall clock and CLOCK_MONOTONIC | trial tr1 (latency only), tr2 |
| v2 (2026-11-05) | `round_jetson.sh` (several blocks in random order), `LC_ALL=C` (decimal point in logs), Mac session script | main matrix m1 |
| v2.1 (2026-11-05) | End idle starts 30 s after the stressor stops (`POST_STRESS=30`); clock offset every 10 min (Mac side). `v3` has the identical runner and adds `go_round.sh` and a self-terminating Mac session | m2, m3, m4, m5, m6 |
| v3 + on-device patch (2026-11-06) | Host-side EMC clock (0.5 s) and `tegrastats` logging added on the device (patch script not kept; the same lines are in v4) | d1 (diagnostic), c1 (locked control) |
| v4 (2026-11-07) | `BENCH=1`: Domain 2 isolated inference runs (`domain_tests/bench_infer.py`), cadences cont / gap | d2j (Domain 2) |
| v5 (2026-11-07) | `MODE=pipe|bench|dds|live`: live camera runs, Domain 1 DDS probe (`domain_tests/dds_probe.py`) | L1, L2 (excluded: camera delivered 11.2 Hz), d1j (Domain 1) |
| final (2026-11-08) | v5 with the live exposure set by `${LIVE_EXP:-300}` instead of 450 (only change; diff against `history/runner_jetson_v5.sh`) | L1b, L2b (live reference, live + load) |

## RPi5 orchestration (`orchestration/rpi5/`)

| Version | Change | Rounds (data) |
|---|---|---|
| runner v1 + `trial_rpi5.sh` (2026-11-05) | First Pi block runner (no power: harness not yet accepted) | pt1 (load trial, latency only) |
| v6 (2026-11-12) | Live exposure 300; block stops when `get_throttled` changes; non-live blocks refuse to start with the camera plugged in; OP1 runs 1000 frames (950 measured); `round_rpi5.sh` requires `get_throttled = 0x0` and NTP sync; `chain_rpi5.sh` | p1, p2, p3, p4 (excluded: no power), p5, p6 |
| v6 + 150 s pause between chained rounds (2026-11-13 00:10) | so that the Mac logger of the next round is running before its idle segment | same rounds as above |
| v6.1 (2026-11-13 08:45) | Chain round names L1pa, L1pb, p4b; `session_mac_chain.sh` (one power log for a whole chain, tolerant to ssh drops) | p4b, c1p, c1pb, d2p, d2p1, d1p, L1pa, L1pb (excluded: under-voltage), L1pc, L2p |

## Power logging and analysis

| File | Change | Effect on data |
|---|---|---|
| `power/ina_logger_v2.py` v2 → v2.1 (2026-11-12) | `--rshunt-rpi5/-jetson/-camera` per-channel shunt values (written to `<out>_rshunt.txt`) | RPi5 channel uses R_eff = 0.01759 Ω after the shunt change; Jetson channel unchanged (0.1 Ω). v2 kept as `diagnostics/power_pilot/ina_logger_v2_original.py` |
| `power/firmware/ina_sampler_v2.ino` | flashed once (2026-10-28), not changed afterwards | all power data |
| `analysis/block_power.py` (2026-11-07) | `--ref auto`: for no-stress blocks, if start and end idle differ by > 2 %, the lower idle is the reference; per-segment coverage | applied to every analysis |
| `analysis/analyze_round_pi.sh` v6.1 | optional second argument: power log file (for chained rounds) | RPi5 analysis |

## Accuracy check

| File | Note |
|---|---|
| `accuracy/coco_infer.py` | The RPi5 copy (in this repo) guards `close()` with `getattr` (2026-11-13), used for the Hailo-8 runs. The Jetson runs (TensorRT FP16, ONNX FP32) used the same file without this guard; the Ultralytics path is identical. |

## Analysis written after the experiments

`analysis/make_run_table.py` and `analysis/build_summary.py` were written after all data were collected (2026-11-15). They only read the run files and the power analyses; the exclusion rules are listed in `build_summary.py` and `results/summary/excluded_runs.csv`.
