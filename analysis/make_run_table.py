#!/usr/bin/env python3
"""Merged per-run table for the thesis analysis (stdlib only; run on the logger Mac).

  python3 make_run_table.py --runs ~/thesis_backup/jetson_runs ~/thesis_backup/pi_runs --power-dir ~/tb --out ~/merge_out

Reads every <tag>_meta.json in the --runs folders (pipeline, live, bench = Domain 2, dds = Domain 1 runs) and
every <round>_power.csv in --power-dir (written by block_power.py via analyze_round*.sh). Writes to --out:
  run_table.csv     one row per run: identifiers, frame counts, drop rate, e2e percentiles, jitter, deadline misses,
                    per-hop medians, camera frame interval, detections, clock state, and the run's power numbers
  block_table.csv   one row per block: idle / idle-with-stressor / end-idle power and coverage
  frames.csv.gz     one row per processed measured frame: tag, seq, e2e_ms, inf_ms (for pooled percentiles / ECDF)
Nothing is excluded here; the exclusion rules are applied in the next step and documented there.
Percentiles: nearest rank, s[int(f*n)] (same as analyze_run.py).
"""
import argparse, csv, glob, gzip, json, os, re, statistics as st

DEADLINE_MS = 1000 / 15


def rows(p):
    try:
        with open(p) as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return None


def q(v, f):
    if not v:
        return ""
    s = sorted(v)
    return round(s[min(len(s) - 1, int(f * len(s)))], 4)


def med(v):
    return round(st.median(v), 4) if v else ""


def parse_tag(tag):
    """<round>_<OP>_<state...>_s<0|1>_<model>[-<cadence>]_<res>_r<rep>  or  ..._s0_dds_<size>_r<rep>"""
    m = re.match(r"^(?P<round>[^_]+)_(?P<op>OP[1-4])_(?P<state>.+?)_s(?P<stress>[01])_(?P<model>[^_]+)_(?P<res>[^_]+)_r(?P<rep>\d+)$", tag)
    if not m:
        return None
    d = m.groupdict()
    d["block"] = f"{d['round']}_{d['op']}_{d['state']}_s{d['stress']}"
    d["cadence"] = ""
    if "-" in d["model"]:
        d["model"], d["cadence"] = d["model"].split("-", 1)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--power-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip", type=int, default=None, help="override warm-up frames (default: from meta, else 50)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    # power: run rows and block rows from every *_power.csv (later files win for the same tag)
    prun, pblock = {}, {}
    for pf in sorted(glob.glob(os.path.join(os.path.expanduser(a.power_dir), "*_power.csv")), key=os.path.getmtime):
        for r in rows(pf) or []:
            if r.get("kind") == "run":
                prun[r["tag"]] = dict(r, power_file=os.path.basename(pf))
            elif r.get("kind") in ("idle", "idle_stress", "end_idle"):
                b = pblock.setdefault(r["block"], {"block": r["block"], "power_file": os.path.basename(pf)})
                b[r["kind"] + "_W"] = r.get("mean_W", ""); b[r["kind"] + "_cover"] = r.get("cover", "")
    with open(os.path.join(a.out, "block_table.csv"), "w", newline="") as f:
        keys = ["block", "idle_W", "idle_cover", "idle_stress_W", "idle_stress_cover", "end_idle_W", "end_idle_cover", "power_file"]
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore"); w.writeheader()
        for b in sorted(pblock):
            w.writerow(pblock[b])

    out, nframes, seen = [], 0, set()
    fz = gzip.open(os.path.join(a.out, "frames.csv.gz"), "wt", newline="")
    fw = csv.writer(fz); fw.writerow(["tag", "seq", "e2e_ms", "inf_ms"])
    for d in a.runs:
        d = os.path.expanduser(d)
        for mp in sorted(glob.glob(os.path.join(d, "*_meta.json"))):
            if mp.endswith("_camera_meta.json"):
                continue
            tag = os.path.basename(mp)[:-len("_meta.json")]
            if tag in seen:
                continue
            info = parse_tag(tag)
            if not info:
                continue
            seen.add(tag)
            base = os.path.join(d, tag)
            try:
                meta = json.load(open(mp))
            except Exception:
                meta = {}
            skip = a.skip if a.skip is not None else int(meta.get("warmup_frames", 50))
            cam, per, dec, ctl = (rows(f"{base}_{n}.csv") for n in ("camera", "perception", "decision", "control"))
            if cam is None or ctl is None:
                continue
            cam = {int(r["seq"]): r for r in cam}; ctl = {int(r["seq"]): r for r in ctl}
            per = {int(r["seq"]): r for r in per} if per else {}
            dec = {int(r["seq"]): r for r in dec} if dec else {}
            offered = [s for s in cam if s >= skip]
            proc = [s for s in sorted(ctl) if s >= skip and s in cam]
            e2e = [float(ctl[s]["e2e_ms"]) for s in proc]
            mode = "dds" if info["model"] == "dds" else ("bench" if info["cadence"] else
                    ("live" if os.path.exists(f"{base}_camera_meta.json") and (json.load(open(f"{base}_camera_meta.json")).get("mode") == "live") else "pipe"))
            h = {k: [] for k in ("cam_publish", "cam_to_perc", "pre", "inf", "post", "perc_to_dec", "dec", "dec_to_ctrl", "ctrl", "non_inf")}
            ndet3, ndet_n = 0, 0
            for s in proc:
                c, t = cam[s], ctl[s]
                if "t_pub_end_ns" in c and c.get("t_pub_end_ns"):
                    h["cam_publish"].append((int(c["t_pub_end_ns"]) - int(c["t_pub_start_ns"])) / 1e6)
                if s in per:
                    pr = per[s]
                    h["cam_to_perc"].append((int(pr["t_recv_ns"]) - int(c["t_sensor_ns"])) / 1e6)
                    for k in ("pre", "inf", "post"):
                        if pr.get(f"{k}_ms", "") != "":
                            h[k].append(float(pr[f"{k}_ms"]))
                    if pr.get("inf_ms", "") != "":
                        h["non_inf"].append(float(t["e2e_ms"]) - float(pr["inf_ms"]))
                    if pr.get("n_det", "") != "":
                        ndet_n += 1; ndet3 += int(pr["n_det"]) == 3
                    if s in dec:
                        dd = dec[s]
                        h["perc_to_dec"].append((int(dd["t_recv_ns"]) - int(pr["t_pub_ns"])) / 1e6)
                        h["dec"].append((int(dd["t_pub_ns"]) - int(dd["t_recv_ns"])) / 1e6)
                        h["dec_to_ctrl"].append((int(t["t_recv_ns"]) - int(dd["t_pub_ns"])) / 1e6)
                        h["ctrl"].append((int(t["t_cmd_pre_ns"]) - int(t["t_recv_ns"])) / 1e6)
                fw.writerow([tag, s, t["e2e_ms"], per[s]["inf_ms"] if s in per and per[s].get("inf_ms", "") != "" else ""])
                nframes += 1
            # camera frame interval (spacing of t_sensor of offered frames)
            ts = sorted(int(cam[s]["t_sensor_ns"]) for s in offered if cam[s].get("t_sensor_ns"))
            iv = [(b - x) / 1e6 for x, b in zip(ts, ts[1:])]
            # clock state in the measured window
            fr = rows(f"{base}_freq.csv") or []
            gpu = cpu = tmax = ""
            if proc and fr:
                t0, t1 = int(cam[proc[0]]["t_sensor_ns"]), int(ctl[proc[-1]].get("t_cmd_pre_ns") or ctl[proc[-1]].get("t_cmd_post_ns"))
                sel = [r for r in fr if t0 <= int(r["t_mono_ns"]) <= t1]
                if sel:
                    if sel[0].get("gpu_mhz", "") != "":
                        gpu = round(st.fmean(float(r["gpu_mhz"]) for r in sel if r["gpu_mhz"] != ""), 1)
                    cc = [float(r[f"cpu{i}_mhz"]) for r in sel for i in (1, 2, 3) if r.get(f"cpu{i}_mhz", "") != ""]
                    cpu = round(st.fmean(cc), 1) if cc else ""
                    tc = [c for c in sel[0] if c.startswith("temp_")]
                    tv = [float(r[c]) for r in sel for c in tc if r[c] != ""]
                    tmax = max(tv) if tv else ""
            pw = prun.get(tag, {})
            row = dict(tag=tag, round=info["round"], block=info["block"], op=info["op"], state=info["state"],
                       stress=info["stress"], model=info["model"], cadence=info["cadence"], res=info["res"], rep=info["rep"],
                       mode=mode, warmup=skip, frames_offered=len(offered), frames_processed=len(proc),
                       drop_rate=round(1 - len(proc) / len(offered), 4) if offered else "",
                       e2e_mean=round(st.fmean(e2e), 4) if e2e else "", e2e_p50=q(e2e, .5), e2e_p95=q(e2e, .95),
                       e2e_p99=q(e2e, .99), e2e_max=round(max(e2e), 4) if e2e else "",
                       jitter_p99_p50=round(q(e2e, .99) - q(e2e, .5), 4) if e2e else "",
                       miss_late=sum(x > DEADLINE_MS for x in e2e),
                       miss_rate_incl_drops=round((len(offered) - len(proc) + sum(x > DEADLINE_MS for x in e2e)) / len(offered), 4) if offered else "",
                       **{f"{k}_p50": med(v) for k, v in h.items()},
                       cam_interval_p50=q(iv, .5), cam_interval_p99=q(iv, .99),
                       ndet3_share=round(ndet3 / ndet_n, 4) if ndet_n else "",
                       gpu_mhz_mean=gpu, cpu123_mhz_mean=cpu, tmax_c=tmax,
                       P_W=pw.get("mean_W", ""), dP_W=pw.get("dP_W", ""), E_frame_J=pw.get("E_frame_J", ""),
                       dE_frame_J=pw.get("dE_frame_J", ""), power_cover=pw.get("cover", ""), window_s=pw.get("dur_s", ""),
                       power_file=pw.get("power_file", ""), source_dir=os.path.basename(d.rstrip("/")))
            out.append(row)
    fz.close()
    keys = list(out[0]) if out else []
    with open(os.path.join(a.out, "run_table.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(out)
    rounds = sorted({r["round"] for r in out})
    print(f"{len(out)} runs, {nframes} frames, {len(pblock)} blocks with power, power rows matched: "
          f"{sum(1 for r in out if r['P_W'] != '')}")
    print("rounds:", " ".join(f"{x}({sum(r['round'] == x for r in out)})" for x in rounds))
    print("power rows without a run:", len(set(prun) - seen))
    print(f"wrote {a.out}/run_table.csv, block_table.csv, frames.csv.gz")


if __name__ == "__main__":
    main()
