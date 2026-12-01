import os, ultralytics, ultralytics.cfg as c
print("ultralytics", ultralytics.__version__)
try:
    import tensorrt; print("tensorrt", tensorrt.__version__)
except Exception as e:
    print("tensorrt import failed:", e)
p = os.path.join(os.path.dirname(c.__file__), "default.yaml")
print(p)
for i, l in enumerate(open(p), 1):
    if any(k in l for k in ("half", "int8", "quantize", "workspace", "simplify", "fraction", "nms:", "dynamic")):
        print(i, l.rstrip())
