# File map

Thesis column: the chapter of the thesis that describes the file.
Grouped rows: `models/build_records/*` (2 models × log + json), `frames/metadata/*` (scene10b records; earlier rejected scenes in `rejected_scenes/`), `orchestration/jetson/history/*` (runner v1–v5), `diagnostics/pilot_jetson/*` (11 pilot scripts).

| Folder | File | Purpose | Thesis |
|---|---|---|---|
| (root) | README.md, CHANGELOG.md, FILEMAP.md, CITATION.cff | Overview, script versions per data set, this file map, citation | — |
| (root) | LICENSE, LICENSE-DATA | AGPL-3.0 for the code, CC BY 4.0 for the data | — |
| accuracy/ | coco_eval.py | mAP50-95 / mAP50 and difference to the FP32 reference | Ch.5 |
| accuracy/ | coco_infer.py | Runs a deployed model file over the subset, COCO-format detections | Ch.5 |
| accuracy/ | coco_subset.py | Fixed 500-image COCO val2017 subset (seed 2026) | Ch.5 |
| analysis/ | analyze_round.sh | Copies a Jetson round and runs the power analysis | Ch.5 |
| analysis/ | analyze_round_pi.sh | Same for an RPi5 round | Ch.5 |
| analysis/ | analyze_run.py | Per-run latency analysis (per-hop breakdown, percentiles) | Ch.4 |
| analysis/ | block_power.py | Cuts the power trace into idle segments and run windows; E_frame and dE_frame | Ch.4 |
| analysis/ | check_crosstalk.py | Checks for messages from the other board (ROS domain separation) | Ch.5 |
| analysis/ | clock_offset.py | Measures the board - Mac clock offset over ssh | Ch.4 |
| analysis/ | freq_summary.py | Clock state inside each run's measured window | Ch.6 |
| analysis/ | live_check.py | Camera frame interval and e2e of live runs | Ch.6 |
| analysis/ | make_run_table.py | Merged per-run table from all run files and power analyses (written after the experiments) | Ch.6 |
| analysis/ | build_summary.py | Exclusion rules, per-configuration statistics with bootstrap CIs, comparison tables (written after the experiments) | Ch.6 |
| analysis/ | summarize_power.py | One line per block x model x resolution | Ch.6 |
| analysis/ | summarize_runs.py | One row per run and repeatability per configuration | Ch.4 |
| diagnostics/ | ab_hailo.sh | Same for OP2 (Hailo) | Ch.5 |
| diagnostics/ | ab_test.sh | A/B under-voltage test, CPU baseline (harness vs direct supply) | Ch.5 |
| diagnostics/ | check_trt.py | Which TensorRT library the container loads | Ch.5 |
| diagnostics/ | check_ultra.py | Ultralytics / TensorRT versions in the container | Ch.5 |
| diagnostics/ | core_probe.py | Are all CPU cores equal? (RPi5 core layout) | Ch.5 |
| diagnostics/ | hailo_selftest.py | Stand-alone Hailo backend test | Ch.5 |
| diagnostics/ | idle_locked.sh | Idle power with default and locked clocks (Jetson) | Ch.5 |
| diagnostics/ | ort_threads.py | ONNX Runtime thread count under CPU affinity | Ch.5 |
| diagnostics/ | soak01.sh | 30 min soak run with power trace (Jetson) | Ch.5 |
| diagnostics/gpio_sync/ | sync_fit.py | Offset/drift fit for the GPIO sync method (abandoned) | Ch.5 |
| diagnostics/gpio_sync/ | sync_pulse.py | GPIO sync pulses (method abandoned: Jetson pin 7 reaches only about 1 V) | Ch.5 |
| diagnostics/pilot_jetson/ | * | Pilot Domain 2 / clock-behaviour scripts on the Jetson (FP32 pilot, background only) | Ch.5 |
| diagnostics/power_pilot/ | ina_logger.py | First power logger (v1), power chain bring-up | Ch.5 |
| diagnostics/power_pilot/ | ina_logger_v2_original.py | Logger v2 before the per-channel shunt option | Ch.5 |
| diagnostics/power_pilot/ | run_logger.sh | Short logger runs with summary (bring-up) | Ch.5 |
| diagnostics/power_pilot/ | series.py | Coarse time series of one logger channel | Ch.5 |
| docker/ | Dockerfile.jetson | Container image for the Jetson (ROS 2 Humble, Ultralytics 8.4.164, TensorRT 10.7.0) | Ch.5 |
| docker/ | Dockerfile.rpi5 | Container image for the RPi5 (ROS 2 Humble, HailoRT 4.23.0 built from source, ONNX Runtime 1.23.0) | Ch.5 |
| docker/build_logs/ | build_rpi5.log | Build log of the RPi5 image | Ch.5 |
| domain_tests/ | bench_infer.py | Domain 2: isolated detector call, cadence cont / gap | Ch.4 |
| domain_tests/ | dds_probe.py | Domain 1: ROS 2 message transport between two processes | Ch.4 |
| frames/ | capture_frames.py | Captures the replay frame with the C922 (manual exposure, white balance, focus) | Ch.4, Ch.5 |
| frames/ | derive_frames.py | Derives 1280x720 and 640x480 from the 1920x1080 capture | Ch.4, Ch.5 |
| frames/ | det_check.py | Quick detection check on candidate frames | Ch.5 |
| frames/ | fps_check.sh | Measures the camera frame rate for several exposure values | Ch.5 |
| frames/ | frame_check.py | Acceptance check: same detections in all frames, confidence >= 0.5 | Ch.5 |
| frames/metadata/ | * | Capture / derivation / acceptance record of the replay frame scene10b | Ch.5 |
| models/ | build_engine.py | Export call (Ultralytics, quantize=16) and engine record (hashes, versions) | Ch.5 |
| models/ | build_engine.sh | Builds the TensorRT FP16 engines at 25 W with locked clocks | Ch.5 |
| models/ | compare_engines.py | FP32 vs FP16 detection sanity check | Ch.5 |
| models/build_records/yolov8n/ | * | Engine build log and record (hashes, versions, build state) | Ch.5 |
| models/build_records/yolov8s/ | * | Engine build log and record (hashes, versions, build state) | Ch.5 |
| orchestration/jetson/ | batch_jetson.sh | Pilot repeatability batches (test mode) | Ch.5 |
| orchestration/jetson/ | go_round.sh | Starts a round in the background | Ch.5 |
| orchestration/jetson/ | round_jetson.sh | Runs several blocks in random order | Ch.5 |
| orchestration/jetson/ | runner_jetson.sh | Runs one block on the Jetson (idle segments, stressor, randomised runs, clock state) | Ch.4, Ch.5 |
| orchestration/jetson/ | session_mac.sh | Mac side of a Jetson round: wiring check, clock offsets, power logger | Ch.5 |
| orchestration/jetson/ | trial_jetson.sh | Load trial and 720p/1080p feasibility (Jetson) | Ch.5 |
| orchestration/jetson/history/ | * | Earlier runner version as distributed (see CHANGELOG) | — |
| orchestration/rpi5/ | batch_rpi5.sh | Pilot repeatability batches (test mode) | Ch.5 |
| orchestration/rpi5/ | chain_rpi5.sh | Runs several rounds back to back | Ch.5 |
| orchestration/rpi5/ | go_round_rpi5.sh | Starts one round in the background | Ch.5 |
| orchestration/rpi5/ | round_rpi5.sh | Runs several blocks in random order; requires get_throttled 0x0 and NTP sync | Ch.5 |
| orchestration/rpi5/ | runner_rpi5.sh | Runs one block on the RPi5; stops on get_throttled change (v6) | Ch.4, Ch.5 |
| orchestration/rpi5/ | session_mac_chain.sh | Mac side of a chain of RPi5 rounds (one power log) | Ch.5 |
| orchestration/rpi5/ | session_mac_pi.sh | Mac side of one RPi5 round | Ch.5 |
| orchestration/rpi5/ | trial_rpi5.sh | Load trial and feasibility (RPi5) | Ch.5 |
| pipeline/ | camera_node.py | Camera node: live C922 (V4L2 controls set and read back) or in-memory replay frame at 15 FPS; t_sensor | Ch.4, Ch.5 |
| pipeline/ | common.py | Shared helpers; CLOCK_MONOTONIC time base, QoS | Ch.4 |
| pipeline/ | control_node.py | Control node: publishes cmd_vel; end of L_e2e | Ch.4 |
| pipeline/ | decision_node.py | Decision node (rule on the detections) | Ch.4 |
| pipeline/ | freq_logger.py | CPU/GPU clock, GPU load and temperature logger (10 ms) during each run | Ch.4 |
| pipeline/ | hailo_backend.py | HailoRT backend for OP2 (on-chip NMS, host filter conf 0.25) | Ch.4, Ch.5 |
| pipeline/ | perception_node.py | Detector node: pre-process, inference, post-process timestamps (Ultralytics or Hailo backend) | Ch.4, Ch.5 |
| pipeline/ | run_pipeline.py | Starts the 4 nodes of one run (pinning, frames, model, metadata) and writes the run files | Ch.4, Ch.5 |
| power/ | calib_fit.py | Effective shunt resistance from shunt voltage and reference current | Ch.5 |
| power/ | calib_load.sh | Steady load phases for the RPi5 shunt calibration | Ch.5 |
| power/ | ina_logger_v2.py | Mac logger for the ESP32 stream (v2.1: per-channel shunt values) | Ch.4, Ch.5 |
| power/firmware/ | ina_sampler_v2.ino | ESP32 firmware: 3x INA219 at 500 Hz, framed serial output | Ch.4, Ch.5 |
| configs/ | configurations.csv | All configurations with number of runs and source rounds | Ch.5 |
| results/summary/ | * | First summary of all runs and comparison tables (see its README) | Ch.6 |
| results/package/ | per_config.csv, per_run.csv | Data package behind the numbers of Chapter 6 (see README_data.md) | Ch.6 |
| results/package/ | runs_expected.csv, runs_status.csv | Planned vs used vs excluded runs per configuration | Ch.5 |
| results/package/ | k5_*.csv | OP4 load runs by round and same-round load penalty | Ch.6 |
| results/frames/ | frames.csv.gz | Per-frame end-to-end and inference latency of every run (used runs: see per_run.csv) | Ch.6 |
| analysis/ | build_package.py | Builds results/package/ from the run and block tables (written after the experiments) | Ch.6 |
| figures/ | make_figures_ch6.py | Draws Figures 6.1–6.6 | Ch.6 |
| figures/ | fig_numbers.csv | The numbers plotted in Figures 6.1–6.6 | Ch.6 |
