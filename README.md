# edgeai-ros2-benchmark

Code and data of the Master's thesis *System-Level Benchmarking of Edge AI Hardware for ROS 2 Mobile Robots: Latency and
Energy of CPU, NPU and GPU Platforms in a ROS 2 Pipeline* (Bei Liu, Jamk University of Applied Sciences, 2026).
The thesis compares three edge AI hardware setups inside one 4-node ROS 2 perception-to-control pipeline
(camera → perception → decision → control) and measures end-to-end latency, jitter, throughput and board power:

| OP | Platform | Inference |
|---|---|---|
| OP1 | Raspberry Pi 5, CPU only | ONNX Runtime 1.23.0, FP32 |
| OP2 | Raspberry Pi 5 + Hailo-8 (AI HAT+) | HailoRT 4.23.0, INT8 HEF (Hailo Model Zoo v2.18.0) |
| OP3 / OP4 | Jetson Orin Nano Super, 15 W / 25 W | TensorRT 10.7.0, FP16 |

**The tag `v1.0-thesis` is the code that produced the thesis data** ("as run"). The files were collected from the
devices after the experiments and are byte-identical to the versions used, except for host names and user names
(12 files; see `provenance/`). Scripts changed during the campaign; `CHANGELOG.md` lists which version produced
which data set. Later refactoring, if any, goes to `v1.1`.

## Layout

| Folder | Content |
|---|---|
| `docker/` | Container images for both boards |
| `pipeline/` | The four ROS 2 nodes, the run launcher, the clock logger |
| `domain_tests/` | Domain 1 (DDS transport) and Domain 2 (isolated inference) |
| `orchestration/` | Block / round / chain runners for each board and the Mac-side power sessions |
| `power/` | ESP32 + 3× INA219 firmware, Mac logger, RPi5 shunt calibration |
| `analysis/` | Per-run latency analysis, run-level energy, clock-state and live checks |
| `frames/` | Replay frame capture, derivation, acceptance check and their records |
| `models/` | TensorRT engine build (weights are not included, see `models/README.md`) |
| `accuracy/` | COCO val2017 500-image accuracy check |
| `diagnostics/` | Pilot and trouble-shooting scripts referred to in Chapter 5 |
| `configs/` | Configuration list with the number of runs per configuration |
| `results/summary/` | Per-run and per-configuration result tables (first summary of all runs) |
| `results/package/` | Data package used for the numbers, tables and figures of thesis Chapter 6 (`per_config.csv`, `per_run.csv`) |
| `results/frames/` | Per-frame end-to-end and inference latency of every run |
| `figures/` | Script that draws Figures 6.1–6.6 and the numbers behind them |
| `provenance/` | Hashes of every collected file and where it came from |

Full file list with purposes: `FILEMAP.md`. The thesis refers to this repository in Appendix 1.

## Data
133 configurations, 1385 used runs (163 further runs excluded, listed with the reason in `results/summary/excluded_runs.csv`).
The numbers in thesis Chapter 6 come from `results/package/` (see its `README_data.md`); no value there is typed by hand.

## Not included
- Model weights and compiled models (`.pt`, `.onnx`, `.engine`, `.hef`): third-party licences and size. Sources,
  versions, hashes and conversion commands are in `models/README.md`.
- COCO images: download from cocodataset.org; `accuracy/coco_subset.py` rebuilds the same subset (seed 2026).
- Raw run logs (per-node timestamps, clock logs) and the 500 Hz power traces; the per-frame latencies and the
  run-level power and energy derived from them are included (`results/frames/`, `results/package/`). The raw logs
  are available from the author on request.
- Host names, user names and network settings of the test setup (placeholders: `user@jetson.local`, `user@rpi5.local`).

## Running (outline)
1. Build the image on each board (`docker/`); place the model files in `~/work` as listed in `models/README.md`.
2. Flash `power/firmware/ina_sampler_v2.ino` to the ESP32; connect the INA219 channels (thesis Ch. 4–5).
3. On the Mac: `bash orchestration/jetson/session_mac.sh <round>` (or the RPi5 session scripts); on the board:
   `bash orchestration/jetson/go_round.sh` / `orchestration/rpi5/chain_rpi5.sh` (usage in each file's header).
4. Analysis: `analysis/analyze_round.sh` / `analyze_round_pi.sh`.

The scripts assume the folder layout of the test setup (`~/work/pipeline`, `~/work/runs`, `~/tb` on the Mac).

## License
Copyright (C) 2026 Bei Liu.

- **Code** (scripts, nodes, Dockerfiles, firmware): GNU Affero General Public License v3.0, see `LICENSE`.
  The perception node uses Ultralytics, which is licensed under AGPL-3.0.
- **Data** (`results/`, `configs/`, `figures/fig_numbers.csv`): Creative Commons Attribution 4.0 International
  (CC BY 4.0), see `LICENSE-DATA`. Please cite the thesis or this repository when you use them.
- Third-party software used by the code (Ultralytics, TensorRT, HailoRT, ONNX Runtime, ROS 2) keeps its own licence;
  none of it is included in this repository.
