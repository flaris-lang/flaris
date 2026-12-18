# bench_method_mpy.py - MicroPython port of bench_method.py: time.ticks_ms/ticks_diff for the clock (MicroPython has no time.perf_counter).
import time
class Vec:
    __slots__ = ('x', 'y')
    def __init__(self, x, y): self.x = x; self.y = y
    def AddX(self, d): self.x = self.x + d
    def Dot(self): return self.x * self.y
v = Vec(1, 3)
n = 6000000
t0 = time.ticks_ms()
total = 0
for _ in range(n):
    v.AddX(1)
    total += v.Dot()
print("result: %d" % total)
print("elapsed: %d ms" % time.ticks_diff(time.ticks_ms(), t0))
