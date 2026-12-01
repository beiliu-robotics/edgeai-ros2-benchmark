# Figures of thesis Chapter 6

`make_figures_ch6.py` draws Figures 6.1–6.6 (PDF and PNG) and writes `fig_numbers.csv`, the values plotted.
It is kept as run and reads its inputs relative to the working directory:

| Path read by the script | File in this repository |
|---|---|
| `package/per_config.csv`, `package/per_run.csv` | `results/package/` |
| `results/*.csv` (incl. `run_table_used.csv`) | `results/summary/` |
| `data/frames.csv.gz` | `results/frames/frames.csv.gz` |
| `data/run_table.csv`, `data/block_table.csv` | `results/summary/` |

To run it, create a working directory with these three folders (copies or symbolic links) and start the script there.
