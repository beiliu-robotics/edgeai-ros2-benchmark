# Per-frame latencies

`frames.csv.gz`: one row per processed frame in the measured window of every run found (1548 runs, 433 847 rows),
including the excluded runs; the 1385 used runs (392 148 frames) are those listed in `results/package/per_run.csv`.
Columns: `tag` (run, as in `results/package/per_run.csv`), `seq` (frame sequence number), `e2e_ms` (end-to-end latency,
camera publish to `cmd_vel`), `inf_ms` (inference call). Written by `analysis/make_run_table.py`.
