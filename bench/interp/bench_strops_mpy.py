# bench_strops_mpy.py - MicroPython port of bench_strops.py: time.ticks_ms/ticks_diff for the clock (MicroPython has no time.perf_counter).
import time
line = "alpha,beta,gamma,delta,epsilon,zeta,eta,theta"
n = 120000
t0 = time.ticks_ms()
total = 0
for _ in range(n):
    parts = line.split(",")
    total += len(parts)
    if line.find("delta") >= 0: total += 1
    joined = "|".join(parts)
    total += len(joined)
print("result: %d" % total)
print("elapsed: %d ms" % time.ticks_diff(time.ticks_ms(), t0))
