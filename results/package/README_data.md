# Ch.6 data package — README_data (CP1, 2026-11-16)

Built by `build_package.py` from `run_table.csv` / `block_table.csv` / `frames.csv.gz` (made by `make_run_table.py`)
and `config_summary.csv` / `excluded_runs.csv` (made by `build_summary.py`). No value in these files is typed by hand.

## Files

| File | Rows | Content |
|---|---|---|
| `runs_expected.csv` | 124 | One row per planned configuration, from the author's Ch.4 Table 4.6 (D1 had no planned counts, so it has no rows) |
| `runs_status.csv` | 139 | Planned vs used vs excluded runs per configuration; `status` = OK / MORE_RUNS / NOT_RUN / NOT_PLANNED, with `reason` |
| `per_run.csv` | 1385 | One row per used run (the formal data sets only) |
| `per_config.csv` | 133 | One row per configuration: pooled percentiles + bootstrap CIs, late / dropped / miss, energy, EDP |
| `k5_jetson_640_load_by_round.csv` | 24 | Jetson 640×480 with load, per round (check K5) |
| `k5_same_round_penalty.csv`, `k5_penalty_sensitivity.csv` | — | OP3 / OP4 load penalty using only the load runs of the rounds that also have no-load runs (m1–m2), with bootstrap CIs (B = 2000, seed 2026); computed from `per_run.csv` and the frame data after the package was built |
| `build_package.py` (in `analysis/`) | — | The script that writes the files above, except the two k5 penalty files |

## Data sets (column `dataset`)

| dataset | Rounds used | Meaning |
|---|---|---|
| D3_main | m1–m6 (Jetson), p1, p2, p3, p4b, p5, p6 (RPi5) | Main matrix: replay, 15 Hz, default clocks, with / without load |
| D3_locked | c1 (Jetson), c1p (RPi5, no-load blocks), c1pb (RPi5, load blocks) | Locked-clock control, 640×480 |
| live | L1b (Jetson), L1pa (OP2), L1pc (OP1, latency only) | Live camera, 640×480, no load |
| live_load | L2b (OP4), L2p (OP2) | Live camera + load, 640×480 |
| D2 | d2j (Jetson), d2p (OP2), d2p1 (OP1, cont only) | Isolated detector call, cadence cont / gap |
| D1 | d1j (Jetson), d1p (RPi5, labelled OP2) | DDS transport only; `res` = payload (64B, 64KB, 3 image sizes) |

Excluded (163 runs, listed in `excluded_runs.csv`): L1 (40), L2 (10) — camera at 11.2 Hz; L1pb (3) — under-voltage;
p4 (30) — no power data; c1p `OP1/OP2_performance_s1` (40) — Mac clock step, rerun as c1pb; pilots d1 (20), pt1 (20).

## Definitions

- Frames: the first `warmup_frames` (50) are dropped. `frames_offered` = camera frames after warm-up;
  `frames_processed` = frames that reached the control node.
- `frames_dropped` = offered − processed. `frames_late` = processed frames with L_e2e > 66.7 ms.
- `dropped_pct`, `late_pct`, `miss_pct`: all relative to **offered** frames, so `miss_pct = dropped_pct + late_pct`.
  `per_run.late_pct_of_processed` is relative to processed frames.
- L_e2e = control-node command time − camera sensor timestamp (same board, CLOCK_MONOTONIC).
- `e2e_p50/p95/p99_ms` (per_config): percentiles of **all frames of all runs pooled** (nearest rank).
  CI `_lo/_hi`: run-level bootstrap, B = 2000, seed 2026, 2.5 / 97.5 percentiles.
- `jitter_ms` = p99 − p50. `e2e_sd_ms` = SD of the pooled frames (auxiliary). `run_p50_sd_ms` = SD of the run p50s.
- Per-hop `*_p50_ms`: per_run = median of that hop over the run's frames; per_config = median of the run medians.
  Hops: cam_publish, cam_to_perc (transport incl. camera publish), pre, inf, post, perc_to_dec, dec, dec_to_ctrl, ctrl.
  `non_inf_p50_ms` = median of (L_e2e − inf) per frame ("non-inference latency").
  OP2 `inf` includes the PCIe transfer and the on-chip NMS; Jetson NMS is in `post`.
- `throughput_hz` = 15 Hz × processed / offered (nominal input rate). The live camera also delivers 15.0 Hz on average: its frame interval alternates between ≈ 64 ms and ≈ 68 ms (about 1 : 2), so `cam_interval_p50_ms` ≈ 68 ms although the mean is 66.67 ms.
- `late_pct`, `miss_pct`, `frames_late` are empty for D1 and D2 (no pipeline deadline).
- `P_W` = mean board power during the run window. `P_idle_ref_W` = idle reference, `idle_ref_used`:
  `start_idle` / `end_idle` (no load, `--ref auto`: lower idle if start and end differ by > 2 %),
  `idle_with_stressor` (load blocks), `none` (L1pc, no power).
  No-load blocks that did not use the start idle: `d2j_OP4_25W_unlocked_s0`, `c1p_OP2_performance_s0`.
- `dP_W` = P_W − P_idle_ref_W. `dE_frame_mJ` = dP · T_run / N_processed. `E_frame_mJ` = P · T_run / N_processed.
  Energy / power in per_config: mean over runs + run-level bootstrap CI.
- `edp_mJs` = dE_frame (mJ) × L_e2e p50 (s); CI by joint run-level bootstrap.
- `dE_alt_ref_mJ` / `dE_alt_ref_diff_pct`: dE with the other idle segment of the same block (no-load only; Table H).
- `energy_indicative_only` = True for OP2 locked, Jetson D2, RPi5 D1 (idle-reference sensitivity, Table H).
- `gpu_mhz_mean`, `cpu123_mhz_mean`: mean of the 0.5 s frequency samples inside the run window (CPU cores 1–3).
  `tmax_C`: highest temperature sample in the window. In per_config these three columns are the **median over runs**; for the overall maximum temperature use per_run.
- D2 rows: `e2e_*` is the isolated detector call time (no pipeline).
- D1 rows: `e2e_*` is the DDS transport time (publish start → arrival).

## sha256

```
eb2ee837aa786b8bfa3bbf28eb54ff5f63885ff2abe76987f988da71833c4d1b  runs_expected.csv
32614a048d98f2f240e5898f5b92bd9c4714a003043a4abefe4e553a6961dbb7  runs_status.csv
31f12ac1a8cb98abe177363143e1ba4fc5de12c66c1ad6ec34e8b82cc41f91ce  per_run.csv
ced15306955c158b7a43405f16ad8ab556790a4791a43d4b8c5501fca41c9924  per_config.csv
84394d80e1a6ea8cbf51b0c400a68928a9ff9f8b7d5b6819aee337b7855f5cc3  k5_jetson_640_load_by_round.csv
653a6e71631336f00a921ccbb57e426ff78f6a001fee174fec60859f9d19550d  build_package.py
```
