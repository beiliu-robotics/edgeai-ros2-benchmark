import tensorrt as t
b = t.Builder(t.Logger(t.Logger.ERROR))
print("python tensorrt", t.__version__)
print(sorted(set(l.split()[-1] for l in open("/proc/self/maps") if "nvinfer" in l)))
