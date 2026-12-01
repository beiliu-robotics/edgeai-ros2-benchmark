#!/usr/bin/env python3
"""Chapter 6 figures (Fig 6.1-6.6). Style: ch6_writing_spec_final §10 (figure style A).

Inputs (CP1 package v2 + frame data):
  package/per_config.csv, package/per_run.csv, results/stress_effects.csv, data/frames.csv.gz
Run from the merge folder:  python3 figs/make_figures_ch6.py
Output: figs/out/fig6_<n>.pdf (vector) + .png (300 dpi) + fig_numbers.csv (values plotted)
"""
import os
import numpy as np, pandas as pd
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

OUT = "figs/out"; os.makedirs(OUT, exist_ok=True)
mpl.rcParams.update({
    "font.family": ["Arial", "Liberation Sans"], "font.size": 8,
    "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "legend.fontsize": 7.5, "legend.frameon": False,
    "axes.edgecolor": "#5B6B7F", "axes.labelcolor": "#2B2F36", "text.color": "#2B2F36",
    "xtick.color": "#5B6B7F", "ytick.color": "#5B6B7F",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#E3E6EA", "grid.linewidth": 0.5,
    "axes.axisbelow": True, "lines.linewidth": 1.5, "lines.markersize": 5,
    "savefig.dpi": 300, "savefig.bbox": "tight", "pdf.fonttype": 42, "hatch.linewidth": 0.5,
})
INK, INK2 = "#2B2F36", "#5B6B7F"
OP_STYLE = {"OP1": dict(color="#9B59B6", marker="o"), "OP2": dict(color="#1BAF7A", marker="s"),
            "OP3": dict(color="#4A9BE8", marker="^"), "OP4": dict(color="#1F4FA0", marker="D")}
OP_NAME = {"OP1": "OP1 RPi5 CPU", "OP2": "OP2 RPi5 + Hailo-8",
           "OP3": "OP3 Jetson 15 W", "OP4": "OP4 Jetson 25 W"}
SEG = [("transport", "Transport", "#8A94A3", None), ("pre", "Pre-processing", "#F3D9C4", None),
       ("inference", "Inference", "#E8833A", None), ("post", "Post-processing", "#F3D9C4", "////"),
       ("other", "Decision + control", "#DCE4EE", None)]
RES = ["640x480", "1280x720", "1920x1080"]
RES_LBL = {"640x480": "640×480", "1280x720": "1280×720", "1920x1080": "1920×1080",
           "64B": "64 B", "64KB": "64 KB"}
CM = 1 / 2.54
DEADLINE = 66.7
nums = []  # (figure, item, value)


def save(fig, name):
    fig.savefig(f"{OUT}/{name}.pdf"); fig.savefig(f"{OUT}/{name}.png"); plt.close(fig)


def logfmt(ax, axis="x"):
    f = mpl.ticker.FuncFormatter(lambda v, _: f"{v:g}")
    (ax.xaxis if axis == "x" else ax.yaxis).set_major_formatter(f)
    (ax.xaxis if axis == "x" else ax.yaxis).set_minor_formatter(mpl.ticker.NullFormatter())


c = pd.read_csv("package/per_config.csv"); c["cadence"] = c.cadence.fillna("")
r = pd.read_csv("package/per_run.csv"); r["cadence"] = r.cadence.fillna("")
se = pd.read_csv("results/stress_effects.csv")
fr = pd.read_csv("data/frames.csv.gz", usecols=["tag", "e2e_ms"])


def cfg(**k):
    s = c
    for a, b in k.items():
        s = s[s[a] == b]
    assert len(s) == 1, (k, len(s))
    return s.iloc[0]


def frames(**k):
    s = r
    for a, b in k.items():
        s = s[s[a] == b]
    return fr[fr.tag.isin(set(s.tag))].e2e_ms.to_numpy(float), len(s)


# ------------------------------------------------------------------ Fig 6.1 breakdown
fig, axs = plt.subplots(2, 2, figsize=(16 * CM, 11.5 * CM))
for ax, op in zip(axs.flat, ["OP1", "OP2", "OP3", "OP4"]):
    for i, res in enumerate(RES):
        x = cfg(dataset="D3_main", op=op, model="yolov8s", res=res, stress=0)
        vals = {"transport": x.cam_to_perc_p50_ms + x.perc_to_dec_p50_ms + x.dec_to_ctrl_p50_ms,
                "pre": x.pre_p50_ms, "inference": x.inf_p50_ms, "post": x.post_p50_ms,
                "other": x.dec_p50_ms + x.ctrl_p50_ms}
        b = 0
        for key, lbl, col, hat in SEG:
            ax.bar(i, vals[key], bottom=b, width=0.55, color=col, hatch=hat, edgecolor="white", linewidth=1)
            b += vals[key]
            nums.append(("6.1", f"{op} {res} {key}", round(vals[key], 3)))
        e2e = x.e2e_p50_ms
        ax.plot([i - 0.36, i + 0.36], [e2e, e2e], color=INK, lw=1.6, solid_capstyle="butt")
        ratio = x.non_inf_p50_ms / x.inf_p50_ms
        ax.text(i, max(b, e2e) * 1.02 + 0.01 * ax.get_ylim()[1], f"{ratio:.2f}", ha="center", va="bottom",
                fontsize=7.5, color=INK, fontweight="bold" if ratio > 1 else "normal")
        nums.append(("6.1", f"{op} {res} e2e_p50", round(e2e, 3)))
        nums.append(("6.1", f"{op} {res} non_inf/inf", round(ratio, 3)))
    ax.set_xticks(range(3), [RES_LBL[x] for x in RES])
    ax.set_title(OP_NAME[op], fontsize=8, loc="left", color=INK, fontweight="bold")
    ax.set_ylabel("Latency (ms)")
    ax.set_xlim(-0.6, 2.6)
    ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
handles = [Patch(facecolor=col, hatch=hat, edgecolor="white", label=lbl) for _, lbl, col, hat in SEG]
handles.append(Line2D([], [], color=INK, lw=1.6, label="End-to-end p50"))
fig.legend(handles=handles, loc="lower center", ncol=6, bbox_to_anchor=(0.5, 0.035), handlelength=1.4,
           columnspacing=1.0)
fig.text(0.5, 0.0, "Number above each bar = non-inference latency / inference time (bold: > 1)", ha="center",
         va="bottom", fontsize=7, color=INK2)
fig.tight_layout(rect=(0, 0.09, 1, 1), h_pad=1.2, w_pad=1.5)
save(fig, "fig6_1_latency_breakdown")

# ------------------------------------------------------------------ Fig 6.2 D2 vs D3
fig, (a1, a2) = plt.subplots(1, 2, figsize=(16 * CM, 6.5 * CM), gridspec_kw=dict(width_ratios=[3, 1.25]))
for ax, ops in ((a1, ["OP2", "OP3", "OP4"]), (a2, ["OP1"])):
    for i, op in enumerate(ops):
        cad = "cont" if op == "OP1" else "gap"
        d2 = cfg(dataset="D2", op=op, model="yolov8s", res="640x480", cadence=cad)
        d3 = cfg(dataset="D3_main", op=op, model="yolov8s", res="640x480", stress=0)
        col = OP_STYLE[op]["color"]
        for dx, row, kw in ((-0.19, d2, dict(color=col, alpha=0.35)), (0.19, d3, dict(color=col))):
            ax.bar(i + dx, row.e2e_p50_ms, width=0.36, edgecolor="white", linewidth=1, **kw)
            ax.errorbar(i + dx, row.e2e_p50_ms, yerr=[[row.e2e_p50_ms - row.e2e_p50_lo_ms],
                                                        [row.e2e_p50_hi_ms - row.e2e_p50_ms]],
                        fmt="none", ecolor=INK, elinewidth=0.8, capsize=2)
        diff = d3.e2e_p50_ms - d2.e2e_p50_ms
        top = d3.e2e_p50_hi_ms
        ax.text(i + 0.19, top * 1.03, f"+{diff:.1f} ms", ha="center", va="bottom", fontsize=7.5, color=INK)
        nums += [("6.2", f"{op} D2 {cad} p50", round(d2.e2e_p50_ms, 3)), ("6.2", f"{op} D3 p50", round(d3.e2e_p50_ms, 3)),
                 ("6.2", f"{op} overhead", round(diff, 3))]
    ax.set_xticks(range(len(ops)), [OP_NAME[o] for o in ops])
    ax.set_ylabel("p50 latency (ms)")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
    ax.set_xlim(-0.6, len(ops) - 0.4)
a1.legend(handles=[Patch(facecolor="#8A94A3", alpha=0.35, label="D2: isolated detection time"),
                   Patch(facecolor="#8A94A3", label="D3: full pipeline (end-to-end)")], loc="upper left")
fig.tight_layout(w_pad=2)
save(fig, "fig6_2_isolated_vs_pipeline")

# ------------------------------------------------------------------ Fig 6.3 D1 ECDF
D1_STYLE = {"OP2": dict(color=INK, ls="-", label="RPi5"), "OP3": dict(color=OP_STYLE["OP3"]["color"], ls="-", label="Jetson 15 W (OP3)"),
            "OP4": dict(color=OP_STYLE["OP4"]["color"], ls="--", label="Jetson 25 W (OP4)")}
fig, axs = plt.subplots(1, 3, figsize=(16 * CM, 6 * CM), sharey=True)
for ax, res in zip(axs, RES):
    for op in ("OP2", "OP3", "OP4"):
        v, n = frames(dataset="D1", op=op, res=res)
        v = np.sort(v); y = np.arange(1, len(v) + 1) / len(v)
        ax.step(v, y, where="post", lw=1.3, **{k: D1_STYLE[op][k] for k in ("color", "ls")}, label=D1_STYLE[op]["label"])
        nums.append(("6.3", f"{op} {res} n_msgs", len(v)))
        if op != "OP2" and res == "640x480":
            nums.append(("6.3", f"{op} 640 share < 8 ms", round(float((v < 8).mean()), 4)))
    ax.set_xscale("log"); logfmt(ax); ax.set_xlim(1, 60)
    ax.set_xticks([1, 2, 5, 10, 20, 50])
    ax.grid(True, axis="x", color="#E3E6EA", lw=0.5)
    ax.set_title(RES_LBL[res] + " image", fontsize=8, loc="left", color=INK, fontweight="bold")
    ax.set_xlabel("Transport latency (ms, log scale)")
axs[0].set_ylabel("Fraction of messages ≤ x")
h, l = axs[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, bbox_to_anchor=(0.5, -0.02))
fig.tight_layout(rect=(0, 0.08, 1, 1), w_pad=1)
save(fig, "fig6_3_dds_transport_ecdf")

# ------------------------------------------------------------------ Fig 6.4 latency-energy scatter
fig, ax = plt.subplots(figsize=(16 * CM, 9 * CM))
for op in ["OP1", "OP2", "OP3", "OP4"]:
    st = OP_STYLE[op]; xs, ys = [], []
    for res in RES:
        x = cfg(dataset="D3_main", op=op, model="yolov8s", res=res, stress=0)
        xs.append(x.e2e_p50_ms); ys.append(x.dE_frame_mJ)
        ax.errorbar(x.e2e_p50_ms, x.dE_frame_mJ,
                    xerr=[[x.e2e_p50_ms - x.e2e_p50_lo_ms], [x.e2e_p50_hi_ms - x.e2e_p50_ms]],
                    yerr=[[x.dE_frame_mJ - x.dE_frame_lo_mJ], [x.dE_frame_hi_mJ - x.dE_frame_mJ]],
                    fmt="none", ecolor=st["color"], elinewidth=0.8, capsize=2, zorder=2)
        nums += [("6.4", f"{op} {res} p50", round(x.e2e_p50_ms, 3)), ("6.4", f"{op} {res} dE", round(x.dE_frame_mJ, 3))]
    face = "white" if op == "OP1" else st["color"]
    ax.plot(xs, ys, color=st["color"], lw=0.8, alpha=0.6, zorder=1)
    ax.scatter(xs, ys, marker=st["marker"], s=60 if op == "OP4" else 34, facecolor=face, edgecolor=st["color"],
               linewidth=1.2, zorder=4 if op == "OP3" else 3, label=OP_NAME[op])
    if op == "OP2":
        for xx, yy, res in zip(xs, ys, RES):
            ax.annotate(RES_LBL[res], (xx, yy), xytext=(6, -8), textcoords="offset points", fontsize=6.5, color=INK2)
ax.set_xscale("log"); ax.set_yscale("log"); logfmt(ax, "x"); logfmt(ax, "y")
ax.set_xlim(10, 1000); ax.set_ylim(30, 6000)
ax.grid(True, axis="x", color="#E3E6EA", lw=0.5)
ax.set_xlabel("End-to-end latency p50 (ms, log scale)")
ax.set_ylabel("ΔE per processed frame (mJ, log scale)")
ax.annotate("OP1 (hollow): per processed frame;\n84–87 % of frames dropped", (468, 2986), xytext=(130, 1100),
            fontsize=7, color=INK2, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6))
ax.text(0.99, 0.02, "Each OP: 640×480, 1280×720, 1920×1080 from left to right", transform=ax.transAxes,
        ha="right", va="bottom", fontsize=7, color=INK2)
ax.legend(loc="upper left")
fig.tight_layout()
save(fig, "fig6_4_latency_energy")

# ------------------------------------------------------------------ Fig 6.5 load penalty
fig = plt.figure(figsize=(16 * CM, 6.8 * CM))
gs = fig.add_gridspec(1, 3, width_ratios=[1, 1, 1.35], wspace=0.45)
axp50, axp99, axb = fig.add_subplot(gs[0]), fig.add_subplot(gs[1]), fig.add_subplot(gs[2])
ops3 = ["OP2", "OP3", "OP4"]
for ax, k, lbl in ((axp50, "p50", "Δ p50 (ms)"), (axp99, "p99", "Δ p99 (ms)")):
    for i, op in enumerate(ops3):
        st = OP_STYLE[op]
        for dx, ds, face in ((-0.15, "D3_main", st["color"]), (0.15, "D3_locked", "white")):
            row = se[(se.dataset == ds) & (se.op == op) & (se.model == "yolov8s") & (se.res == "640x480")].iloc[0]
            v, lo, hi = row[f"d_{k}"], row[f"d_{k}_lo"], row[f"d_{k}_hi"]
            ax.errorbar(i + dx, v, yerr=[[v - lo], [hi - v]], fmt="none", ecolor=st["color"], elinewidth=0.8, capsize=2)
            ax.scatter(i + dx, v, marker=st["marker"], s=34, facecolor=face, edgecolor=st["color"], linewidth=1.2, zorder=3)
            nums.append(("6.5a", f"{op} {ds} d_{k}", round(v, 3)))
    ax.axhline(0, color=INK2, lw=0.6)
    ax.set_xticks(range(3), ops3); ax.set_xlim(-0.5, 2.5)
    ax.set_ylabel(lbl); ax.set_ylim(-1, 12.5)
axp50.set_title("(a) 640×480, default vs locked", fontsize=8, loc="left", color=INK, fontweight="bold")
fig.legend(handles=[Line2D([], [], marker="o", ls="none", color=INK2, markerfacecolor=INK2, label="Default clocks"),
                      Line2D([], [], marker="o", ls="none", color=INK2, markerfacecolor="white", label="Locked clocks")],
             loc="lower left", bbox_to_anchor=(0.08, -0.04), ncol=2, handletextpad=0.3)
px = np.arange(3)
for j, op in enumerate(ops3):
    st = OP_STYLE[op]; v, lo, hi = [], [], []
    for res in RES:
        row = se[(se.dataset == "D3_main") & (se.op == op) & (se.model == "yolov8s") & (se.res == res)].iloc[0]
        v.append(row.d_p50); lo.append(row.d_p50_lo); hi.append(row.d_p50_hi)
        nums.append(("6.5b", f"{op} {res} d_p50", round(row.d_p50, 3)))
    off = (j - 1) * 0.06
    axb.errorbar(px + off, v, yerr=[np.subtract(v, lo), np.subtract(hi, v)], color=st["color"], marker=st["marker"],
                 ms=5, lw=1.5, elinewidth=0.8, capsize=2, label=op)
    axb.annotate(op, (px[-1] + off, v[-1]), xytext=(6, 0), textcoords="offset points", va="center", fontsize=7.5, color=INK)
axb.axhline(0, color=INK2, lw=0.6)
axb.set_xticks(px, [RES_LBL[x] for x in RES]); axb.set_xlim(-0.3, 2.45)
axb.set_ylabel("Δ p50 (ms)")
axb.set_title("(b) Default clocks, by resolution", fontsize=8, loc="left", color=INK, fontweight="bold")
fig.subplots_adjust(bottom=0.2)
save(fig, "fig6_5_load_penalty")

# ------------------------------------------------------------------ Fig 6.6 ECDF main configuration
fig, (aa, ab) = plt.subplots(1, 2, figsize=(16 * CM, 6.5 * CM), gridspec_kw=dict(width_ratios=[1.6, 1]))
for op in ["OP2", "OP3", "OP4"]:
    for s_, ls in ((0, "-"), (1, "--")):
        v, n = frames(dataset="D3_main", op=op, model="yolov8s", res="640x480", stress=s_)
        v = np.sort(v); y = np.arange(1, len(v) + 1) / len(v)
        aa.step(v, y, where="post", color=OP_STYLE[op]["color"], ls=ls, lw=1.3)
        nums.append(("6.6", f"{op} s{s_} frames/runs", f"{len(v)}/{n}"))
for op, x0 in (("OP2", 14.2), ("OP3", 31.0), ("OP4", 41.5)):
    pass
aa.axvline(DEADLINE, color=INK, lw=0.8, ls=":")
aa.text(DEADLINE - 1, 0.6, "deadline 66.7 ms", rotation=90, ha="right", va="bottom", fontsize=7, color=INK2)
aa.set_xlim(0, 72); aa.set_ylim(0, 1.02)
aa.set_xlabel("End-to-end latency (ms)"); aa.set_ylabel("Fraction of processed frames ≤ x")
aa.set_title("(a) OP2–OP4", fontsize=8, loc="left", color=INK, fontweight="bold")
aa.grid(True, axis="x", color="#E3E6EA", lw=0.5)
leg = [Line2D([], [], color=OP_STYLE[o]["color"], lw=1.5, label=o) for o in ["OP2", "OP3", "OP4"]]
leg += [Line2D([], [], color=INK2, lw=1.3, ls="-", label="No load"), Line2D([], [], color=INK2, lw=1.3, ls="--", label="Load")]
aa.legend(handles=leg, loc="lower right", bbox_to_anchor=(0.88, 0.0))
for s_, ls in ((0, "-"), (1, "--")):
    v, n = frames(dataset="D3_main", op="OP1", model="yolov8s", res="640x480", stress=s_)
    off = cfg(dataset="D3_main", op="OP1", model="yolov8s", res="640x480", stress=s_)
    v = np.sort(v); y = np.arange(1, len(v) + 1) / len(v)
    ab.step(v, y, where="post", color=OP_STYLE["OP1"]["color"], ls=ls, lw=1.3)
    nums.append(("6.6", f"OP1 s{s_} processed/offered", f"{len(v)}/{int(off.frames_offered)}"))
    lbl = f"{'No load (solid)' if s_ == 0 else 'Load (dashed)'}\nn = {len(v)}\n{off.dropped_pct:.0f} % dropped"
    ab.text(1600, 0.25 if s_ == 0 else 0.62, lbl, fontsize=6.5, color=INK2, ha="left", va="center")
ab.axvline(DEADLINE, color=INK, lw=0.8, ls=":")
ab.text(DEADLINE + 25, 0.97, "deadline", rotation=90, ha="left", va="top", fontsize=7, color=INK2)
ab.set_xlim(0, 2600); ab.set_ylim(0, 1.02)
ab.set_xlabel("End-to-end latency (ms)")
ab.set_title("(b) OP1 (different x-axis)", fontsize=8, loc="left", color=INK, fontweight="bold")
ab.grid(True, axis="x", color="#E3E6EA", lw=0.5)
fig.tight_layout(w_pad=2)
save(fig, "fig6_6_ecdf_main")

pd.DataFrame(nums, columns=["figure", "item", "value"]).to_csv(f"{OUT}/fig_numbers.csv", index=False)
print("done", len(nums))
