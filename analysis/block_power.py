#!/usr/bin/env python3
"""Cut the INA219 power trace into the block segments and run windows written by runner_*.sh (run-level energy, plan §11).

  python3 block_power.py --ina tr1.csv --channel jetson --blocks blocks/ --runs runs/ \
      --offsets clock_offsets.csv --host user@jetson.local --out tr1_power.csv

Time bases:
  ESP32 t_us --(lower envelope of host_time - t_us, linear fit = ESP crystal drift + USB latency floor)--> Mac time
  Mac time --(+ offset board - Mac, interpolated between the clock_offset.py samples)--> board wall clock
  board CLOCK_MONOTONIC (pipeline CSVs) --(wall - mono from the block's events.csv)--> board wall clock
Run window = publish start of the first measured frame (seq >= warmup) .. cmd_vel of the last measured frame.
Pure Python (no numpy), for the logger Mac.
"""
import argparse, array, bisect, csv, glob, json, os, statistics as st


def load_ina(path, ch):
    t, h, p = array.array("d"), array.array("d"), array.array("d")
    with open(path) as f:
        r = csv.reader(f); head = next(r)
        it, ih, ip, ie = head.index("t_us"), head.index("host_time"), head.index(f"{ch}_mW"), head.index("err")
        bit = {"rpi5": 1, "jetson": 2, "camera": 4}[ch]
        for row in r:
            if int(row[ie]) & bit:
                continue
            t.append(int(row[it]) / 1e6); h.append(float(row[ih])); p.append(float(row[ip]))
    return t, h, p


def esp_to_mac(t, h, win=30.0):
    """lower envelope of host - t per window; returns (xs, ys) knots after outlier removal (piecewise-linear map)"""
    xs, ys, i, n = [], [], 0, len(t)
    while i < n:
        j = bisect.bisect_left(t, t[i] + win, i)
        k = min(range(i, j), key=lambda q: h[q] - t[q])
        xs.append(t[k]); ys.append(h[k] - t[k]); i = j
    keep = []
    for q in range(len(xs)):
        nb = ys[max(0, q - 3):q + 4]
        if abs(ys[q] - st.median(nb)) < 0.005:
            keep.append(q)
    return [xs[q] for q in keep], [ys[q] for q in keep]


def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    k = bisect.bisect_right(xs, x)
    x0, x1, y0, y1 = xs[k - 1], xs[k], ys[k - 1], ys[k]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def load_offsets(path, host):
    rows = [r for r in csv.DictReader(open(path)) if r["host"] == host]
    return sorted((float(r["mac_time"]), float(r["offset_ms"]) / 1e3) for r in rows)


def offset_at(offs, mac_t):
    if len(offs) == 1 or mac_t <= offs[0][0]:
        return offs[0][1]
    if mac_t >= offs[-1][0]:
        return offs[-1][1]
    for (t0, o0), (t1, o1) in zip(offs, offs[1:]):
        if t0 <= mac_t <= t1:
            return o0 + (o1 - o0) * (mac_t - t0) / (t1 - t0)


def stats(wall, p, a, b):
    i, j = bisect.bisect_left(wall, a), bisect.bisect_right(wall, b)
    seg = p[i:j]
    if len(seg) < 10:
        return None
    return {"n": len(seg), "mean_W": st.fmean(seg) / 1e3, "sd_W": st.pstdev(seg) / 1e3, "dur_s": b - a,
            "cover": len(seg) / ((b - a) * 500)}


def read_rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ina", required=True); ap.add_argument("--channel", default="jetson")
    ap.add_argument("--blocks", required=True); ap.add_argument("--runs", required=True)
    ap.add_argument("--offsets", required=True); ap.add_argument("--host", required=True)
    ap.add_argument("--prefix", default="", help="only blocks whose name starts with this")
    ap.add_argument("--out", default="block_power.csv")
    ap.add_argument("--ref", choices=["auto", "idle", "end_idle"], default="auto",
            help="no-stress reference: auto = start idle, but the lower of start/end idle if they differ by > 2 %%")
    a = ap.parse_args()
    t, h, p = load_ina(a.ina, a.channel)
    kx, ky = esp_to_mac(t, h)
    offs = load_offsets(a.offsets, a.host)
    wall = array.array("d")
    for x in t:
        m = x + interp(kx, ky, x)
        wall.append(m + offset_at(offs, m))
    span = t[-1] - t[0]
    drift = (ky[-1] - ky[0]) / (kx[-1] - kx[0]) * 1e6 if len(kx) > 1 else 0.0
    gaps = sum(1 for q in range(1, len(t)) if t[q] - t[q - 1] > 0.004)
    print(f"INA {a.channel}: {len(t)} samples over {span:.0f} s (expected {span*500:.0f}), {gaps} gaps > 4 ms, "
          f"ESP->Mac mean drift {drift:+.1f} ppm, envelope knots {len(kx)}; offsets: "
          + ", ".join(f"{o*1e3:+.1f} ms" for _, o in offs))
    out = []
    for evf in sorted(glob.glob(os.path.join(a.blocks, f"{a.prefix}*_events.csv"))):
        block = os.path.basename(evf)[:-len("_events.csv")]
        ev = read_rows(evf)
        wm = st.median(float(e["wall_s"]) - int(e["mono_ns"]) / 1e9 for e in ev)
        first = {}
        for e in ev:
            first.setdefault((e["event"], e["tag"].split(" ")[0]), float(e["wall_s"]))
        def seg(s, e_):
            return first.get((s, "")), first.get((e_, ""))
        res = {}
        for name, (s, e_) in {"idle": ("idle_start", "idle_end"), "idle_stress": ("idle_stress_start", "idle_stress_end"),
                              "end_idle": ("end_idle_start", "end_idle_end")}.items():
            x0, x1 = seg(s, e_)
            if x0 and x1:
                r = stats(wall, p, x0 + 2, x1 - 2)   # 2 s margins
                if r:
                    res[name] = r
                    out.append({"block": block, "kind": name, **{k: round(v, 4) for k, v in r.items()}})
        ref = res.get("idle_stress")
        if not ref:
            i0, i1 = res.get("idle"), res.get("end_idle")
            if a.ref == "end_idle" and i1:
                ref = i1
            elif a.ref == "auto" and i0 and i1 and abs(i1["mean_W"] / i0["mean_W"] - 1) > 0.02:
                ref = min(i0, i1, key=lambda r: r["mean_W"])
            else:
                ref = i0 or i1
        line = f"\n{block}: " + "  ".join(f"{k} {v['mean_W']:.3f} W ({100*v['cover']:.0f} %)" for k, v in res.items())
        if not ref:
            line += "  [no idle reference: dP not computed]"
        if "idle" in res and "end_idle" in res:
            line += f"  (end/start idle {100*(res['end_idle']['mean_W']/res['idle']['mean_W']-1):+.1f} %)"
        if ref:
            line += f"  [ref {ref['mean_W']:.3f} W]"
        print(line)
        tags = [e["tag"].split(" ")[0] for e in ev if e["event"] == "run_start"]
        for tag in tags:
            try:
                meta = json.load(open(os.path.join(a.runs, f"{tag}_meta.json")))
                cam = read_rows(os.path.join(a.runs, f"{tag}_camera.csv"))
                ctl = read_rows(os.path.join(a.runs, f"{tag}_control.csv"))
            except FileNotFoundError as ex:
                print(f"  {tag}: missing {ex.filename}"); continue
            wu = int(meta.get("warmup_frames", 50))
            cam_m = [r for r in cam if int(r["seq"]) >= wu]; ctl_m = [r for r in ctl if int(r["seq"]) >= wu]
            if not cam_m or not ctl_m:
                print(f"  {tag}: no measured frames"); continue
            x0 = int(cam_m[0]["t_pub_start_ns"]) / 1e9 + wm; x1 = int(ctl_m[-1]["t_cmd_post_ns"]) / 1e9 + wm
            r = stats(wall, p, x0, x1)
            if not r:
                print(f"  {tag}: no power samples in window"); continue
            e2e = sorted(float(q["e2e_ms"]) for q in ctl_m)
            nproc = len(ctl_m)
            row = {"block": block, "kind": "run", "tag": tag, **{k: round(v, 4) for k, v in r.items()},
                   "frames_proc": nproc, "frames_pub": len(cam_m),
                   "E_frame_J": round(r["mean_W"] * r["dur_s"] / nproc, 5),
                   "dP_W": round(r["mean_W"] - ref["mean_W"], 4) if ref else "",
                   "dE_frame_J": round((r["mean_W"] - ref["mean_W"]) * r["dur_s"] / nproc, 5) if ref else "",
                   "e2e_p50_ms": round(e2e[len(e2e) // 2], 2)}
            out.append(row)
            dp = f"{row['dP_W']:+.3f}" if ref else "  n/a"
            de = f"{row['dE_frame_J']*1e3:.1f}" if ref else "n/a"
            flag = "" if r["cover"] > 0.95 else f"  !! coverage {100*r['cover']:.0f} %"
            print(f"  {tag:40s} P {r['mean_W']:.3f} W  dP {dp} W  E/frame {row['E_frame_J']*1e3:.1f} mJ"
                  f"  dE/frame {de} mJ  e2e p50 {row['e2e_p50_ms']} ms  ({nproc} frames, {r['dur_s']:.1f} s){flag}")
    keys = []
    for o in out:
        keys += [k for k in o if k not in keys]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(out)
    print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
