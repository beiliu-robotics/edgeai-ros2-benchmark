"""Runs inside edge-bench:jp6. Exports <model>.pt to a FP16 TensorRT engine with Ultralytics and writes
engine_build_<model>_fp16.json next to it (everything chapter 5 needs about how the engine was made)."""
import hashlib, json, os, sys, time, datetime

model = sys.argv[1]
d = f"/work/build_fp16/{model}"
pt = f"{d}/{model}.pt"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def header_args(path):
    with open(path, "rb") as f:
        n = int.from_bytes(f.read(4), "little", signed=True)
        return json.loads(f.read(n).decode())


import tensorrt, torch, ultralytics, onnx
from ultralytics import YOLO

try:
    import onnxslim
    slim = onnxslim.__version__
except Exception:
    slim = None

export_args = dict(format="engine", quantize=16, batch=1, imgsz=640, dynamic=False, simplify=True, device=0)
print("export args:", export_args, flush=True)
t0 = time.time()
out = str(YOLO(pt).export(**export_args))
secs = round(time.time() - t0, 1)
print("export returned:", out, "in", secs, "s", flush=True)

hdr = header_args(out)
quant = hdr.get("args", {}).get("quantize")
print("engine header args:", hdr.get("args"), flush=True)
if quant != 16:
    print("WARNING: engine header says quantize =", quant, "(expected 16)", flush=True)

maps = sorted(set(l.split()[-1] for l in open("/proc/self/maps") if "nvinfer" in l))
onnx_path = f"{d}/{model}.onnx"
meta = {
    "model": model,
    "precision": "FP16 (quantize=16)",
    "built_utc": datetime.datetime.utcnow().isoformat() + "Z",
    "build_seconds_including_onnx_export": secs,
    "weights_pt": {"file": f"{model}.pt", "sha256": sha(pt)},
    "onnx": {"file": f"{model}.onnx", "sha256": sha(onnx_path) if os.path.exists(onnx_path) else None},
    "engine": {"file": os.path.basename(out), "sha256": sha(out), "bytes": os.path.getsize(out)},
    "export_args_passed": export_args,
    "engine_header_args": hdr.get("args"),
    "engine_header_version": hdr.get("version"),
    "versions": {
        "ultralytics": ultralytics.__version__, "tensorrt_python": tensorrt.__version__,
        "libnvinfer_loaded": maps, "torch": torch.__version__, "onnx": onnx.__version__, "onnxslim": slim,
    },
    "host_state_at_build": {
        "L4T": os.environ.get("L4T"), "nvpmodel": os.environ.get("NVP"), "jetson_clocks_show": os.environ.get("CLK"),
    },
    "notes": "workspace None = TensorRT auto-allocation; no DLA; no calibration (FP16); batch 1, static 640x640.",
}
jpath = f"{d}/engine_build_{model}_fp16.json"
json.dump(meta, open(jpath, "w"), indent=2)
print("wrote", jpath, flush=True)
