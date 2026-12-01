# Provenance

`MANIFEST_<machine>.txt`: sha256, size and modification time of every file as collected on 2026-11-15 from
`jetson` (Jetson Orin Nano), `rpi5` (Raspberry Pi 5), `mac_logger` (Mac that ran the power logger and analysis)
and `mac_dev` (Mac used for firmware development and flashing). Collected only: code, Dockerfiles and small records.

`SOURCE_MAP.csv`: for every file in this repository, the machine and path it came from, its as-run sha256 and its
sha256 here. `changed = yes` only where host names or user names were replaced by placeholders (12 files).
Files in `orchestration/jetson/history/` are earlier versions as distributed during the campaign (not collected from a device).

Collected but not included: backup copies of the pipeline folder (identical or superseded), HailoRT build helper
scripts (third-party), personal helper scripts on the logger Mac (backup, notification, watch scripts), and a one-off
patch script already applied to `analysis/block_power.py`.

`ADDED_2026-12-01.sha256`: hashes of the analysis outputs and scripts added after the first collection (Chapter 6 data
package, per-frame latencies, figure script). They were produced on the analysis computer after the experiments, not on
the test boards, and are byte-identical to the files used for the thesis.
