# Result summaries (the numbers of thesis Chapter 6)

Produced after the experiments by `analysis/make_run_table.py` (per run, from the run files and the power analysis)
and `analysis/build_summary.py` (exclusion rules, pooled percentiles, run-level bootstrap CIs; B = 2000, seed 2026).

| File | Content |
|---|---|
| `run_table.csv` | All 1548 runs found (incl. trials and excluded rounds): latency percentiles, drop rate, per-hop medians, clock state, power |
| `block_table.csv` | Idle, idle-with-stressor and end-idle power of every block |
| `excluded_runs.csv` | The 163 runs not used, with the reason |
| `config_summary.csv` | One row per configuration (133): pooled p50/p95/p99 with CIs, jitter, drop and miss rates, per-hop medians, power and energy with CIs |
| `stress_effects.csv` | Load − no load: Δp50, Δp99, ΔΔE with CIs (default and locked clocks) |
| `locked_vs_default.csv` | Locked − default clocks at 640×480 |
| `crossover.csv` | RQ1: inference call vs the rest, crossover resolution per OP and model |
| `d2_vs_d3.csv` | Isolated detector call (Domain 2) vs full pipeline (Domain 3) |
| `live_vs_replay.csv` | Live camera vs replayed frames |

| `run_table_used.csv` | The 1385 used runs only |

The per-frame data used for the pooled percentiles is in `../frames/frames.csv.gz`; the Chapter 6 data package is in `../package/`.
`configs/configurations.csv` lists every configuration with its number of runs and source rounds.
