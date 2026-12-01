import sys
p = sys.argv[1]
s = open(p).read()
if "def _cpu()" in s:
    sys.exit("already patched")
func = '''def _cpu():
    """CPU core the calling thread last ran on (field 39 of /proc/thread-self/stat); -1 if unavailable."""
    try:
        return int(open("/proc/thread-self/stat").read().rsplit(")", 1)[1].split()[36])
    except Exception:
        return -1

'''
a = "def main():\n"
b = "        t1 = time.time()\n"
c = "            phase=phase, iteration=i, t_start="
for x in (a, b, c):
    assert s.count(x) == 1, f"pattern not found exactly once: {x!r}"
s = s.replace(a, func + a)
s = s.replace(b, b + "        cpu_id = _cpu()\n")
s = s.replace(c, "            phase=phase, iteration=i, cpu_id=cpu_id, t_start=")
open(p, "w").write(s)
print("patched", p)
