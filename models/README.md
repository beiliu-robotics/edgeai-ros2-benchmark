# Models (not included)

| Model file | Source | sha256 (first … last) | Used by |
|---|---|---|---|
| `yolov8s.pt`, `yolov8n.pt` | Ultralytics COCO pre-trained weights | `1f47a78b…aa78a`, `f59b3d83…83b36` | export |
| `yolov8s.onnx`, `yolov8n.onnx` | Exported with Ultralytics 8.4.164 (`build_engine.py`) | `b9c1e512…ab26b3`, `0332f10d…58665e88` | OP1 (ONNX Runtime FP32), FP32 reference of the accuracy check, engine build |
| `yolov8s_fp16.engine`, `yolov8n_fp16.engine` | `build_engine.sh` (TensorRT 10.7.0, `quantize=16`, batch 1, 640×640, static), built at 25 W with locked clocks | `4953615e…cd1b8`, `6bd1edc4…aa6e9` | OP3, OP4 |
| `yolov8s.hef`, `yolov8n.hef` | Hailo Model Zoo v2.18.0, target hailo8 (precompiled) | `69540ff8…ec43b`, `eebaf6e4…751917` | OP2 |

Build records with full hashes and versions: `build_records/<model>/engine_build_<model>_fp16.json` and the build logs.
Whether the Hailo Model Zoo HEFs were compiled from the same Ultralytics COCO weights is not verified (thesis Ch. 5).
