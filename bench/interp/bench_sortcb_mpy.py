# bench_sortcb_mpy.py - MicroPython port of bench_sortcb.py: time.ticks_ms/ticks_diff for the clock (MicroPython has no time.perf_counter); cmp_to_key written out, as MicroPython has no functools.
import time

def cmp_to_key(cmp):
    class K:
        def __init__(self, v): self.v = v
        def __lt__(self, o): return cmp(self.v, o.v) < 0
    return K

n = 120000
base = [0]*n
seed = 12345
for i in range(n):
    seed = (seed * 48271) % 2147483647
    base[i] = seed % 1000000
t0 = time.ticks_ms()
total = 0
for _ in range(6):
    arr = list(base)
    arr.sort(key=cmp_to_key(lambda a, b: -1 if a < b else (1 if a > b else 0)))
    total += arr[0] + arr[n-1]
print("result: %d" % total)
print("elapsed: %d ms" % time.ticks_diff(time.ticks_ms(), t0))
