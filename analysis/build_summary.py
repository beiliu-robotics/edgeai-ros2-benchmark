#!/usr/bin/env python3
"""Step 2: apply the exclusion rules to run_table.csv and build the per-configuration results used in Ch.6.
  python3 build_summary.py --data data --out results
Inputs (from make_run_table.py): run_table.csv, block_table.csv, frames.csv.gz.
Statistics: pooled percentiles over all processed measured frames of a configuration (A11); 95 % CIs by run-level
bootstrap (resample runs with replacement, B = 2000, seed 2026; 4.6.2). Percentile = nearest rank s[int(f*n)].
"""
import argparse, os
import numpy as np, pandas as pd

B, SEED, DEADLINE = 2000, 2026, 1000 / 15
JET_MAIN = ["m1", "m2", "m3", "m4", "m5", "m6"]
PI_MAIN = ["p1", "p2", "p3", "p4b", "p5", "p6"]
DATASETS = {
    "D3_main": JET_MAIN + PI_MAIN,
    "D3_locked": ["c1", "c1p", "c1pb"],
    "live": ["L1b", "L1pa", "L1pc"],
    "live_load": ["L2b", "L2p"],
    "D2": ["d2j", "d2p", "d2p1"],
    "D1": ["d1j", "d1p"],
}
EXCLUDED = {  # round or block -> reason
    "tr1": "load trial; power invalid (Jetson GND reference not connected)",
    "tr2": "load trial (parameters); not a formal set",
    "pt1": "RPi5 load trial, latency only, harness not yet accepted",
    "d1": "diagnostic round (EMC check), not a formal set",
    "L1": "live camera delivered 11.2 Hz (exposure 450), rerun as L1b",
    "L2": "live camera delivered 11.2 Hz (exposure 450), rerun as L2b",
    "L1pb": "under-voltage with the harness (OP1 + camera), stopped after 3 runs; rerun as L1pc (latency only)",
    "p4": "no power data (logger started late); replaced by p4b",
    "c1p_OP1_performance_s1": "power alignment affected by a Mac clock step (+2 s); block rerun as c1pb",
    "c1p_OP2_performance_s1": "power alignment affected by a Mac clock step (+2 s); block rerun as c1pb",
}
NO_POWER = {"L1pc": "OP1 live with direct supply (harness caused under-voltage): latency only"}


def q(a, f):
    a = np.sort(np.asarray(a, float))
    return float(a[min(len(a) - 1, int(f * len(a)))]) if len(a) else np.nan


def boot_mean(v, rng):
    v = np.asarray(pd.to_numeric(v, errors="coerce").dropna(), float)
    if len(v) == 0:
        return np.nan, np.nan, np.nan
    if len(v) == 1:
        return float(v[0]), np.nan, np.nan
    idx = rng.integers(0, len(v), (B, len(v)))
    m = v[idx].mean(1)
    return float(v.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def boot_pooled(frame_lists, f, rng):
    """pooled percentile f over runs; CI by resampling runs"""
    if not frame_lists:
        return np.nan, np.nan, np.nan
    est = q(np.concatenate(frame_lists), f)
    if len(frame_lists) < 2:
        return est, np.nan, np.nan
    n = len(frame_lists)
    vals = [q(np.concatenate([frame_lists[i] for i in rng.integers(0, n, n)]), f) for _ in range(B)]
    return est, float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def boot_diff(a_lists, b_lists, f, rng, pooled=True):
    """difference b - a (b = treatment) of pooled percentile f, or of run means if pooled=False (lists of scalars)"""
    if pooled:
        est = q(np.concatenate(b_lists), f) - q(np.concatenate(a_lists), f)
        na, nb = len(a_lists), len(b_lists)
        d = [q(np.concatenate([b_lists[i] for i in rng.integers(0, nb, nb)]), f) -
             q(np.concatenate([a_lists[i] for i in rng.integers(0, na, na)]), f) for _ in range(B)]
    else:
        a, b = np.asarray(a_lists, float), np.asarray(b_lists, float)
        a, b = a[~np.isnan(a)], b[~np.isnan(b)]
        if len(a) < 2 or len(b) < 2:
            return np.nan, np.nan, np.nan
        est = b.mean() - a.mean()
        d = b[rng.integers(0, len(b), (B, len(b)))].mean(1) - a[rng.integers(0, len(a), (B, len(a)))].mean(1)
    return float(est), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def main():
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--data", default="data"); ap.add_argument("--out", default="results")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(SEED)
    r = pd.read_csv(f"{a.data}/run_table.csv")
    fr = pd.read_csv(f"{a.data}/frames.csv.gz")
    # ---- exclusion rules
    r["dataset"] = ""
    for ds, rounds in DATASETS.items():
        r.loc[r["round"].isin(rounds), "dataset"] = ds
    r["excluded"] = ""
    for k, why in EXCLUDED.items():
        r.loc[(r["round"] == k) | (r["block"] == k), "excluded"] = why
    r["power_note"] = ""
    for k, why in NO_POWER.items():
        r.loc[r["round"] == k, "power_note"] = why
    r.loc[r["dataset"] == "", "excluded"] = r.loc[r["dataset"] == "", "excluded"].replace("", "not part of a formal data set")
    r[r["excluded"] != ""][["tag", "round", "block", "excluded"]].to_csv(f"{a.out}/excluded_runs.csv", index=False)
    u = r[r["excluded"] == ""].copy()
    # idle-reference sensitivity (decision 2026-11-15): no-load runs use the start idle (or the lower one if start/end
    # differ > 2 %, --ref auto); the alternative reference is the other idle segment of the same block.
    bt = pd.read_csv(f"{a.data}/block_table.csv").set_index("block")
    def alt_dE(x):
        if x["stress"] == 1 or pd.isna(x["dE_frame_J"]) or x["block"] not in bt.index:
            return np.nan
        b_ = bt.loc[x["block"]]; ref = x["P_W"] - x["dP_W"]
        cands = [v for v in (b_.get("idle_W"), b_.get("end_idle_W")) if pd.notna(v)]
        if len(cands) < 2:
            return np.nan
        other = max(cands, key=lambda v: abs(v - ref))
        return (x["P_W"] - other) * x["window_s"] / x["frames_processed"]
    u["dE_alt_J"] = u.apply(alt_dE, axis=1)
    u["platform"] = np.where(u["op"].isin(["OP3", "OP4"]), "Jetson", "RPi5")
    u["clocks"] = np.where(u["state"].str.contains("locked") & ~u["state"].str.contains("unlocked") | (u["state"] == "performance"),
                           "locked", "default")
    u["cfg_model"] = u["model"]
    keys = ["dataset", "op", "cfg_model", "res", "stress", "cadence", "clocks"]
    u["cadence"] = u["cadence"].fillna("")
    fmap = {t: g["e2e_ms"].to_numpy(float) for t, g in fr.groupby("tag")}
    imap = {t: pd.to_numeric(g["inf_ms"], errors="coerce").dropna().to_numpy(float) for t, g in fr.groupby("tag")}
    rows = []
    for k, g in u.groupby(keys, dropna=False):
        lists = [fmap[t] for t in g["tag"] if t in fmap and len(fmap[t])]
        allf = np.concatenate(lists) if lists else np.array([])
        p50 = boot_pooled(lists, .5, rng); p99 = boot_pooled(lists, .99, rng)
        dE = boot_mean(g["dE_frame_J"], rng); dP = boot_mean(g["dP_W"], rng); P = boot_mean(g["P_W"], rng)
        off, proc = g["frames_offered"].sum(), g["frames_processed"].sum()
        late = int((allf > DEADLINE).sum())
        rows.append(dict(zip(keys, k), n_runs=len(g), rounds=" ".join(sorted(g["round"].unique())),
            frames_offered=int(off), frames_processed=int(proc), drop_rate=round(1 - proc / off, 4) if off else np.nan,
            throughput_hz=round(15 * proc / off, 3) if off else np.nan,
            e2e_p50=p50[0], e2e_p50_lo=p50[1], e2e_p50_hi=p50[2], e2e_p95=q(allf, .95),
            e2e_p99=p99[0], e2e_p99_lo=p99[1], e2e_p99_hi=p99[2], jitter_p99_p50=p99[0] - p50[0],
            run_p50_min=g["e2e_p50"].min(), run_p50_max=g["e2e_p50"].max(),
            late_rate=round(late / proc, 5) if proc else np.nan,
            miss_rate_incl_drops=round((off - proc + late) / off, 5) if off else np.nan,
            **{c: g[c].median() for c in ["cam_publish_p50", "cam_to_perc_p50", "pre_p50", "inf_p50", "post_p50",
               "perc_to_dec_p50", "dec_p50", "dec_to_ctrl_p50", "ctrl_p50", "non_inf_p50", "cam_interval_p50", "cam_interval_p99",
               "gpu_mhz_mean", "cpu123_mhz_mean", "tmax_c"]},
            ndet3_min=g["ndet3_share"].min(),
            P_W=P[0], dP_W=dP[0], dP_lo=dP[1], dP_hi=dP[2],
            dE_mJ=dE[0] * 1e3, dE_lo_mJ=dE[1] * 1e3, dE_hi_mJ=dE[2] * 1e3,
            E_frame_mJ=pd.to_numeric(g["E_frame_J"], errors="coerce").mean() * 1e3,
            dE_alt_ref_mJ=pd.to_numeric(g["dE_alt_J"], errors="coerce").mean() * 1e3,
            dE_sensitivity_pct=100 * (pd.to_numeric(g["dE_alt_J"], errors="coerce").mean() / dE[0] - 1) if dE[0] else np.nan,
            power_runs=int(pd.to_numeric(g["dE_frame_J"], errors="coerce").notna().sum()),
            power_cover_min=pd.to_numeric(g["power_cover"], errors="coerce").min(),
            power_note=";".join(sorted(set(g["power_note"]) - {""}))))
    cs = pd.DataFrame(rows).round(4)
    cs.to_csv(f"{a.out}/config_summary.csv", index=False)
    cs[keys + ["n_runs", "rounds"]].to_csv(f"{a.out}/configurations.csv", index=False)
    u.to_csv(f"{a.out}/run_table_used.csv", index=False)

    def lists_of(sel):
        return [fmap[t] for t in sel["tag"] if t in fmap and len(fmap[t])]

    # ---- stress effect (s1 - s0) per dataset / op / model / res
    out = []
    for ds in ["D3_main", "D3_locked"]:
        d = u[u["dataset"] == ds]
        for (op, m, res), g in d.groupby(["op", "cfg_model", "res"]):
            a0, a1 = g[g["stress"] == 0], g[g["stress"] == 1]
            if a0.empty or a1.empty:
                continue
            l0, l1 = lists_of(a0), lists_of(a1)
            d50 = boot_diff(l0, l1, .5, rng); d99 = boot_diff(l0, l1, .99, rng)
            dde = boot_diff(pd.to_numeric(a0["dE_frame_J"], errors="coerce") * 1e3, pd.to_numeric(a1["dE_frame_J"], errors="coerce") * 1e3, None, rng, pooled=False)
            out.append(dict(dataset=ds, op=op, model=m, res=res, n0=len(a0), n1=len(a1),
                            p50_s0=q(np.concatenate(l0), .5), p50_s1=q(np.concatenate(l1), .5), d_p50=d50[0], d_p50_lo=d50[1], d_p50_hi=d50[2],
                            p99_s0=q(np.concatenate(l0), .99), p99_s1=q(np.concatenate(l1), .99), d_p99=d99[0], d_p99_lo=d99[1], d_p99_hi=d99[2],
                            d_dE_mJ=dde[0], d_dE_lo=dde[1], d_dE_hi=dde[2]))
    pd.DataFrame(out).round(3).to_csv(f"{a.out}/stress_effects.csv", index=False)

    # ---- locked vs default (640x480, same stress)
    out = []
    for (op, m, s), g in u[u["dataset"].isin(["D3_main", "D3_locked"]) & (u["res"] == "640x480")].groupby(["op", "cfg_model", "stress"]):
        a0, a1 = g[g["dataset"] == "D3_main"], g[g["dataset"] == "D3_locked"]
        if a0.empty or a1.empty:
            continue
        d50 = boot_diff(lists_of(a0), lists_of(a1), .5, rng)
        out.append(dict(op=op, model=m, stress=s, p50_default=q(np.concatenate(lists_of(a0)), .5), p50_locked=q(np.concatenate(lists_of(a1)), .5),
                        d_p50=d50[0], d_lo=d50[1], d_hi=d50[2],
                        dE_default_mJ=pd.to_numeric(a0["dE_frame_J"], errors="coerce").mean() * 1e3,
                        dE_locked_mJ=pd.to_numeric(a1["dE_frame_J"], errors="coerce").mean() * 1e3))
    pd.DataFrame(out).round(3).to_csv(f"{a.out}/locked_vs_default.csv", index=False)

    # ---- crossover (D3 main, no stress): median over runs of inf_p50 and non_inf_p50
    out = []
    d = u[(u["dataset"] == "D3_main") & (u["stress"] == 0)]
    order = {"640x480": 0, "1280x720": 1, "1920x1080": 2}
    for (op, m), g in d.groupby(["op", "cfg_model"]):
        cross = "not reached"
        for res in sorted(g["res"].unique(), key=order.get):
            h = g[g["res"] == res]
            inf, non = h["inf_p50"].median(), h["non_inf_p50"].median()
            if cross == "not reached" and non > inf:
                cross = res
            out.append(dict(op=op, model=m, res=res, e2e_p50_median_of_runs=h["e2e_p50"].median(), inf_p50=inf, non_inf_p50=non,
                            non_inf_share=non / (inf + non), pre_p50=h["pre_p50"].median(), post_p50=h["post_p50"].median(),
                            cam_to_perc_p50=h["cam_to_perc_p50"].median()))
        for o in out:
            if o["op"] == op and o["model"] == m:
                o["crossover_res"] = cross
    pd.DataFrame(out).round(3).to_csv(f"{a.out}/crossover.csv", index=False)

    # ---- D2 (isolated call) vs D3 (pipeline), no stress, default clocks
    out = []
    d3 = cs[(cs["dataset"] == "D3_main") & (cs["stress"] == 0)]
    d2 = cs[cs["dataset"] == "D2"]
    for _, x in d3.iterrows():
        for cad in ["gap", "cont"]:
            y = d2[(d2["op"] == x["op"]) & (d2["cfg_model"] == x["cfg_model"]) & (d2["res"] == x["res"]) & (d2["cadence"] == cad)]
            if y.empty:
                continue
            y = y.iloc[0]
            out.append(dict(op=x["op"], model=x["cfg_model"], res=x["res"], d2_cadence=cad, d3_e2e_p50=x["e2e_p50"], d2_call_p50=y["e2e_p50"],
                            outside_call_ms=x["e2e_p50"] - y["e2e_p50"], d3_dE_mJ=x["dE_mJ"], d2_dE_mJ=y["dE_mJ"],
                            outside_call_mJ=x["dE_mJ"] - y["dE_mJ"]))
    pd.DataFrame(out).round(3).to_csv(f"{a.out}/d2_vs_d3.csv", index=False)

    # ---- live vs replay (640x480, default clocks)
    out = []
    rp = cs[(cs["dataset"] == "D3_main") & (cs["res"] == "640x480")]
    for ds in ["live", "live_load"]:
        for _, x in cs[cs["dataset"] == ds].iterrows():
            y = rp[(rp["op"] == x["op"]) & (rp["cfg_model"] == x["cfg_model"]) & (rp["stress"] == x["stress"])]
            if y.empty:
                continue
            y = y.iloc[0]
            out.append(dict(dataset=ds, op=x["op"], model=x["cfg_model"], stress=x["stress"], replay_p50=y["e2e_p50"], live_p50=x["e2e_p50"],
                            d_p50=x["e2e_p50"] - y["e2e_p50"], replay_p99=y["e2e_p99"], live_p99=x["e2e_p99"],
                            live_cam_interval_p50=x["cam_interval_p50"], live_cam_interval_p99=x["cam_interval_p99"],
                            replay_dE_mJ=y["dE_mJ"], live_dE_mJ=x["dE_mJ"], live_ndet3_min=x["ndet3_min"]))
    pd.DataFrame(out).round(3).to_csv(f"{a.out}/live_vs_replay.csv", index=False)
    print(f"used runs {len(u)}, configurations {len(cs)}, excluded runs {int((r['excluded'] != '').sum())}")
    print(cs.groupby("dataset").agg(configs=("n_runs", "size"), runs=("n_runs", "sum")).to_string())


if __name__ == "__main__":
    main()
