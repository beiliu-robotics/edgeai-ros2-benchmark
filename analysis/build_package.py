#!/usr/bin/env python3
"""Build the Ch.6 data package (CP1).

Inputs : data/run_table.csv, data/block_table.csv, data/frames.csv.gz,
         results/run_table_used.csv, results/config_summary.csv, results/excluded_runs.csv
Outputs: package/runs_expected.csv, runs_status.csv, per_run.csv, per_config.csv, README_data.md (with sha256)

runs_expected follows the author's Ch.4 Table 4.6 row by row (D1 had no planned counts: '?').
Statistics: pooled-frame percentiles; run-level bootstrap (B = 2000, seed 2026) for CIs, as in build_summary.py.
EDP = dE_frame (mJ) x L_e2e p50 (s), CI by joint run-level bootstrap.
"""
import hashlib, os, sys
import numpy as np, pandas as pd

B, SEED, DEADLINE = 2000, 2026, 66.7
OPS = ["OP1", "OP2", "OP3", "OP4"]
MODELS = ["yolov8n", "yolov8s"]
RES = ["640x480", "1280x720", "1920x1080"]
OUT = "package"
os.makedirs(OUT, exist_ok=True)


def q(a, f):
    s = np.sort(np.asarray(a, float)); n = len(s)
    return float(s[min(int(f * n), n - 1)]) if n else np.nan


# ---------------------------------------------------------------- 1. runs_expected (Ch.4 Table 4.6)
exp = []
def add(set_, dom, ds, op, m, res, stress, cad, clocks, runs):
    exp.append(dict(plan_set=set_, domain=dom, dataset=ds, op=op, model=m, res=res, stress=stress,
                    cadence=cad, clocks=clocks, planned_runs=runs))
for op in OPS:
    for m in MODELS:
        for res in RES:
            for s in (0, 1):
                if op != "OP1" and s == 1:
                    add("Main matrix, key cases", "D3", "D3_main", op, m, res, s, "", "default", 30)
                else:
                    add("Main matrix, other cases", "D3", "D3_main", op, m, res, s, "", "default", 10)
for op in OPS:
    for m in MODELS:
        add("Live-camera reference", "D3", "live", op, m, "640x480", 0, "", "default", 10)
for op in ("OP2", "OP4"):
    for m in MODELS:
        add("Live camera + load check", "D3", "live_load", op, m, "640x480", 1, "", "default", 5)
for op in OPS:
    for m in MODELS:
        for s in (0, 1):
            add("Locked-clock control", "D3", "D3_locked", op, m, "640x480", s, "", "locked", 10)
for op, runs, name in (("OP3", 5, "Isolated inference, Jetson"), ("OP4", 5, "Isolated inference, Jetson"),
                       ("OP1", 3, "Isolated inference, RPi5"), ("OP2", 3, "Isolated inference, RPi5")):
    for m in MODELS:
        for res in RES:
            for c in ("cont", "gap"):
                add(name, "D2", "D2", op, m, res, 0, c, "default", runs)
E = pd.DataFrame(exp)
E.to_csv(f"{OUT}/runs_expected.csv", index=False)

# ---------------------------------------------------------------- 2. per_run
r = pd.read_csv("results/run_table_used.csv")
bt = pd.read_csv("data/block_table.csv").set_index("block")
fr = pd.read_csv("data/frames.csv.gz")
fmap = {t: g["e2e_ms"].to_numpy(float) for t, g in fr.groupby("tag")}
r["cadence"] = r["cadence"].fillna("")
r["model"] = r["cfg_model"]

def idle_ref(x):
    if pd.isna(x["dP_W"]) or x["block"] not in bt.index:
        return pd.Series({"P_idle_ref_W": np.nan, "idle_ref_used": "none"})
    ref = x["P_W"] - x["dP_W"]; b = bt.loc[x["block"]]
    cands = {"start_idle": b["idle_W"], "end_idle": b["end_idle_W"], "idle_with_stressor": b["idle_stress_W"]}
    cands = {k: v for k, v in cands.items() if pd.notna(v)}
    k = min(cands, key=lambda k: abs(cands[k] - ref))
    return pd.Series({"P_idle_ref_W": round(ref, 4), "idle_ref_used": k if abs(cands[k] - ref) < 2e-3 else "unmatched"})
r = pd.concat([r, r.apply(idle_ref, axis=1)], axis=1)

pr = pd.DataFrame({
    "tag": r.tag, "round": r["round"], "block": r.block, "dataset": r.dataset, "op": r.op, "platform": r.platform,
    "model": r.model, "res": r.res, "stress": r.stress, "cadence": r.cadence, "clocks": r.clocks, "mode": r["mode"],
    "rep": r.rep, "warmup_frames": r.warmup,
    "frames_offered": r.frames_offered, "frames_processed": r.frames_processed,
    "frames_dropped": r.frames_offered - r.frames_processed, "frames_late": r.miss_late,
})
pr["dropped_pct"] = 100 * pr.frames_dropped / pr.frames_offered
pr["late_pct"] = 100 * pr.frames_late / pr.frames_offered
pr["miss_pct"] = pr.dropped_pct + pr.late_pct
pr["late_pct_of_processed"] = 100 * pr.frames_late / pr.frames_processed
pr["e2e_mean_ms"] = r.e2e_mean
pr["e2e_sd_ms"] = [np.std(fmap[t], ddof=1) if t in fmap and len(fmap[t]) > 1 else np.nan for t in r.tag]
for k in ("p50", "p95", "p99", "max"):
    pr[f"e2e_{k}_ms"] = r[f"e2e_{k}"]
pr["jitter_ms"] = r.jitter_p99_p50
for h in ("cam_publish", "cam_to_perc", "pre", "inf", "post", "perc_to_dec", "dec", "dec_to_ctrl", "ctrl", "non_inf"):
    pr[f"{h}_p50_ms"] = r[f"{h}_p50"]
pr["cam_interval_p50_ms"] = r.cam_interval_p50; pr["cam_interval_p99_ms"] = r.cam_interval_p99
pr["ndet3_share"] = r.ndet3_share
pr["gpu_mhz_mean"] = r.gpu_mhz_mean; pr["cpu123_mhz_mean"] = r.cpu123_mhz_mean; pr["tmax_C"] = r.tmax_c
pr["P_W"] = r.P_W; pr["P_idle_ref_W"] = r.P_idle_ref_W; pr["idle_ref_used"] = r.idle_ref_used; pr["dP_W"] = r.dP_W
pr["E_frame_mJ"] = r.E_frame_J * 1e3; pr["dE_frame_mJ"] = r.dE_frame_J * 1e3; pr["dE_alt_ref_mJ"] = r.dE_alt_J * 1e3
pr["edp_mJs"] = pr.dE_frame_mJ * pr.e2e_p50_ms / 1e3
pr["power_window_s"] = r.window_s; pr["power_cover"] = r.power_cover; pr["power_note"] = r.power_note.fillna("")
nodl = pr.dataset.isin(["D1", "D2"])
pr.loc[nodl, ["frames_late", "late_pct", "miss_pct", "late_pct_of_processed"]] = np.nan
pr = pr.round(5)
pr.to_csv(f"{OUT}/per_run.csv", index=False)

# ---------------------------------------------------------------- 3. per_config
c = pd.read_csv("results/config_summary.csv")
c["cadence"] = c["cadence"].fillna("")
keys = ["dataset", "op", "cfg_model", "res", "stress", "cadence", "clocks"]
rng = np.random.default_rng(SEED)
extra = []
for _, row in c.iterrows():
    sel = r[(r.dataset == row.dataset) & (r.op == row.op) & (r.cfg_model == row.cfg_model) & (r.res == row.res)
            & (r.stress == row.stress) & (r.cadence == row.cadence) & (r.clocks == row.clocks)]
    lists = [fmap[t] for t in sel.tag if t in fmap and len(fmap[t])]
    allf = np.concatenate(lists) if lists else np.array([])
    off, proc = sel.frames_offered.sum(), sel.frames_processed.sum()
    late = int((allf > DEADLINE).sum())
    d = dict(zip(keys, row[keys]))
    d.update(frames_dropped=int(off - proc), frames_late=late,
             dropped_pct=100 * (off - proc) / off, late_pct=100 * late / off, miss_pct=100 * (off - proc + late) / off,
             e2e_mean_ms=allf.mean() if len(allf) else np.nan, e2e_sd_ms=allf.std(ddof=1) if len(allf) > 1 else np.nan,
             run_p50_sd_ms=sel.e2e_p50.std(ddof=1))
    # E_frame CI and EDP (joint run-level bootstrap)
    dE = (sel.dE_frame_J * 1e3).to_numpy(float); Ef = (sel.E_frame_J * 1e3).to_numpy(float)
    ok = ~np.isnan(dE)
    if ok.sum() >= 2 and len(lists) == len(sel):
        n = len(sel); p50 = q(allf, .5)
        d["E_frame_mJ_mean"] = Ef[ok].mean()
        Pw = sel.P_W.to_numpy(float)
        d["edp_mJs"] = dE[ok].mean() * p50 / 1e3
        bs_e, bs_edp, bs_p = [], [], []
        for _ in range(B):
            idx = rng.integers(0, n, n)
            de = dE[idx]; ef = Ef[idx]
            bs_e.append(np.nanmean(ef)); bs_p.append(np.nanmean(Pw[idx]))
            bs_edp.append(np.nanmean(de) * q(np.concatenate([lists[i] for i in idx]), .5) / 1e3)
        d["E_frame_lo_mJ"], d["E_frame_hi_mJ"] = np.percentile(bs_e, [2.5, 97.5])
        d["edp_lo_mJs"], d["edp_hi_mJs"] = np.percentile(bs_edp, [2.5, 97.5])
        d["P_lo_W"], d["P_hi_W"] = np.percentile(bs_p, [2.5, 97.5])
    extra.append(d)
X = pd.DataFrame(extra)
pc = c.merge(X, on=keys, how="left")
ren = {"cfg_model": "model", "e2e_p50": "e2e_p50_ms", "e2e_p50_lo": "e2e_p50_lo_ms", "e2e_p50_hi": "e2e_p50_hi_ms",
       "e2e_p95": "e2e_p95_ms", "e2e_p99": "e2e_p99_ms", "e2e_p99_lo": "e2e_p99_lo_ms", "e2e_p99_hi": "e2e_p99_hi_ms",
       "jitter_p99_p50": "jitter_ms", "run_p50_min": "run_p50_min_ms", "run_p50_max": "run_p50_max_ms",
       "late_rate": "late_frac_of_processed", "miss_rate_incl_drops": "miss_frac", "drop_rate": "drop_frac",
       "cam_interval_p50": "cam_interval_p50_ms", "cam_interval_p99": "cam_interval_p99_ms",
       "tmax_c": "tmax_C", "dP_lo": "dP_lo_W", "dP_hi": "dP_hi_W", "E_frame_mJ": "E_frame_mJ_check",
       "dE_sensitivity_pct": "dE_alt_ref_diff_pct"}
for h in ("cam_publish", "cam_to_perc", "pre", "inf", "post", "perc_to_dec", "dec", "dec_to_ctrl", "ctrl", "non_inf"):
    ren[f"{h}_p50"] = f"{h}_p50_ms"
pc = pc.rename(columns=ren)
pc = pc.rename(columns={"E_frame_mJ_mean": "E_frame_mJ", "dE_mJ": "dE_frame_mJ", "dE_lo_mJ": "dE_frame_lo_mJ",
                        "dE_hi_mJ": "dE_frame_hi_mJ"})
chk = (pc.E_frame_mJ - pc.E_frame_mJ_check).abs().max()
assert not chk > 1e-3, chk
pc = pc.drop(columns=["E_frame_mJ_check", "drop_frac", "late_frac_of_processed", "miss_frac"])

# indicative-only flags (results summary Table H)
pc["energy_indicative_only"] = ((pc.dataset == "D3_locked") & (pc.op == "OP2")) | \
    ((pc.dataset == "D2") & pc.op.isin(["OP3", "OP4"])) | ((pc.dataset == "D1") & (pc.op == "OP2"))
front = ["dataset", "op", "model", "res", "stress", "cadence", "clocks", "n_runs", "rounds", "frames_offered",
         "frames_processed", "frames_dropped", "frames_late", "dropped_pct", "late_pct", "miss_pct", "throughput_hz",
         "e2e_p50_ms", "e2e_p50_lo_ms", "e2e_p50_hi_ms", "e2e_p95_ms", "e2e_p99_ms", "e2e_p99_lo_ms", "e2e_p99_hi_ms",
         "jitter_ms", "e2e_mean_ms", "e2e_sd_ms", "run_p50_min_ms", "run_p50_max_ms", "run_p50_sd_ms",
         "P_W", "P_lo_W", "P_hi_W", "dP_W", "dP_lo_W", "dP_hi_W", "dE_frame_mJ", "dE_frame_lo_mJ", "dE_frame_hi_mJ",
         "E_frame_mJ", "E_frame_lo_mJ", "E_frame_hi_mJ", "edp_mJs", "edp_lo_mJs", "edp_hi_mJs",
         "dE_alt_ref_mJ", "dE_alt_ref_diff_pct", "energy_indicative_only", "power_runs", "power_cover_min", "power_note"]
pc = pc[front + [x for x in pc.columns if x not in front]]
nodl = pc.dataset.isin(["D1", "D2"])
pc.loc[nodl, ["frames_late", "late_pct", "miss_pct"]] = np.nan
pc = pc.round(5)
pc.to_csv(f"{OUT}/per_config.csv", index=False)

# ---------------------------------------------------------------- 4. runs_status
allr = pd.read_csv("data/run_table.csv"); allr["cadence"] = allr["cadence"].fillna("")
ex = pd.read_csv("results/excluded_runs.csv").merge(allr[["tag", "op", "model", "res", "stress", "cadence", "state"]], on="tag")
EXMAP = {"L1": "live", "L1pb": "live", "L2": "live_load", "c1p": "D3_locked", "p4": "D3_main"}
ex["dataset"] = ex["round"].map(EXMAP).fillna("pilot")
ex["clocks"] = np.where(ex.dataset == "D3_locked", "locked", "default")
exc = ex[ex.dataset != "pilot"].groupby(["dataset", "op", "model", "res", "stress", "cadence", "clocks"]) \
    .agg(excluded_runs=("tag", "size"), excluded_rounds=("round", lambda s: "+".join(sorted(set(s))))).reset_index()
used = pc[keys[:1] + ["op", "model", "res", "stress", "cadence", "clocks", "n_runs", "rounds"]].rename(columns={"n_runs": "used_runs"})
k2 = ["dataset", "op", "model", "res", "stress", "cadence", "clocks"]
S = E.merge(used, on=k2, how="outer").merge(exc, on=k2, how="left")
S["excluded_runs"] = S.excluded_runs.fillna(0).astype(int); S["excluded_rounds"] = S.excluded_rounds.fillna("")
S["used_runs"] = S.used_runs.fillna(0).astype(int)

def status(x):
    if pd.isna(x.planned_runs):
        return "NOT_PLANNED", "D1 had no run counts in Table 4.6 ('?')" if x.dataset == "D1" else "not in Table 4.6"
    if x.used_runs == 0:
        if x.dataset == "D2" and x.op == "OP1" and x.cadence == "gap":
            return "NOT_RUN", "OP1 D2 run with cont cadence only (author decision 2026-11-11: one OP1 call takes about 0.4 s, longer than the 1/15 s tick, so gap would equal cont)"
        return "NOT_RUN", ""
    if x.used_runs == x.planned_runs:
        return "OK", ""
    if x.used_runs > x.planned_runs:
        if x.dataset == "D2":
            return "MORE_RUNS", "D2 RPi5 run with 5 runs per configuration like the Jetson (planned 3)"
        return "MORE_RUNS", ""
    return "FEWER_RUNS", ""
S[["status", "reason"]] = S.apply(lambda x: pd.Series(status(x)), axis=1)
S.loc[(S.excluded_runs > 0) & (S.reason == ""), "reason"] = "excluded runs replaced by a rerun"
order = {d: i for i, d in enumerate(["D3_main", "D3_locked", "live", "live_load", "D2", "D1"])}
S["_o"] = S.dataset.map(order); S = S.sort_values(["_o", "op", "model", "res", "stress", "cadence"]).drop(columns="_o")
S.to_csv(f"{OUT}/runs_status.csv", index=False)

# pilot / not-formal exclusions summary
pil = ex[ex.dataset == "pilot"].groupby("round").size()

# ---------------------------------------------------------------- 5. console summary
print("runs_expected: configs", len(E), "runs", int(E.planned_runs.sum()))
agg = S.groupby("dataset").agg(cfg_planned=("planned_runs", lambda s: s.notna().sum()),
                               cfg_used=("used_runs", lambda s: (s > 0).sum()),
                               runs_planned=("planned_runs", "sum"), runs_used=("used_runs", "sum"),
                               runs_excluded=("excluded_runs", "sum"))
print(agg.reindex(order).to_string())
print("pilot / non-formal excluded:", dict(pil), "total excluded", len(ex))
print(S.status.value_counts().to_string())
print("idle_ref_used:", pr.idle_ref_used.value_counts().to_dict())
print("non-start idle, no load:", sorted(set(pr[(pr.stress == 0) & (pr.idle_ref_used == "end_idle")].block)))
