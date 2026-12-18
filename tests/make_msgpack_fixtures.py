#!/usr/bin/env python3
"""Writes the fixtures tests/test_msgpack.fls reads, with the Python 3 standard library only:

  tests/msgpack/msgpack-test-suite.json  msgpack-test-suite by Yusuke Kawasaki (MIT), downloaded as is: 85
                                         values, each with every accepted encoding (the first is the shortest)
  tests/msgpack/NOTICE.txt               its source and licence
  tests/msgpack/roundtrip.json           seeded random values with width boundaries, each with the shortest
                                         encoding and one random wider (still valid) encoding, from the small
                                         encoder below, written from the spec
                                         (https://github.com/msgpack/msgpack/blob/master/spec.md)

    python3 tests/make_msgpack_fixtures.py                    # downloads the suite and its licence
    python3 tests/make_msgpack_fixtures.py suite.json LICENSE # or reads local copies

Values in roundtrip.json are typed, since JSON has no bytes, int64 or float bits:
  null / true / false, {"i": "<decimal>"}, {"f": "<16 hex: double bits>"}, {"s": "<hex: str bytes>"},
  {"b": "<hex: bin>"}, [ ... ] (array), {"m": [["<hex key>", value], ...]} (map, in order),
  {"e": <type>, "d": "<hex>"} (ext).
"""
import json
import math
import os
import random
import struct
import sys
import urllib.request

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "msgpack")
BASE = "https://raw.githubusercontent.com/kawanet/msgpack-test-suite/master/"
SUITE_URL = BASE + "dist/msgpack-test-suite.json"
LICENSE_URL = BASE + "LICENSE"


class Str(bytes):
    """A MessagePack str (raw bytes); plain bytes are bin."""


class Ext:
    def __init__(self, t, data):
        self.t, self.data = t, bytes(data)

    def __eq__(self, o):
        return isinstance(o, Ext) and (self.t, self.data) == (o.t, o.data)


class Map(list):
    """A map as its (key, value) pairs in order; keys are Str."""


def f32_exact(x):
    if math.isnan(x):
        return True
    try:
        return struct.unpack(">f", struct.pack(">f", x))[0] == x or math.isinf(x)
    except OverflowError:
        return False


def enc(v, rnd=None):
    """Shortest encoding; with rnd, a random one of the valid wider forms at every choice."""
    pick = (lambda forms: rnd.choice(forms)) if rnd else (lambda forms: forms[0])

    def head(n, fix, fixlim, ops):
        # ops: (byte, struct fmt, max) for the 8/16/32-bit length forms that exist
        forms = ([bytes([fix | n])] if n < fixlim else []) + \
                [bytes([op]) + struct.pack(fmt, n) for op, fmt, mx in ops if n <= mx]
        return pick(forms)

    if v is None:
        return b"\xc0"
    if v is True or v is False:
        return b"\xc3" if v else b"\xc2"
    if isinstance(v, int):
        forms = []
        if 0 <= v < 128 or -32 <= v < 0:
            forms.append(struct.pack(">b", v) if v < 0 else bytes([v]))
        if v >= 0:
            for op, fmt, mx in ((0xcc, ">B", 0xff), (0xcd, ">H", 0xffff), (0xce, ">I", 0xffffffff),
                                (0xcf, ">Q", 2 ** 64 - 1)):
                if v <= mx:
                    forms.append(bytes([op]) + struct.pack(fmt, v))
        for op, fmt, lo in ((0xd0, ">b", -128), (0xd1, ">h", -32768), (0xd2, ">i", -2 ** 31),
                            (0xd3, ">q", -2 ** 63)):
            if lo <= v < -lo and (v < 0 or rnd):
                forms.append(bytes([op]) + struct.pack(fmt, v))
        return pick(forms)
    if isinstance(v, float):
        if math.isnan(v):
            return b"\xca\x7f\xc0\x00\x00"
        forms = ([b"\xca" + struct.pack(">f", v)] if f32_exact(v) else []) + [b"\xcb" + struct.pack(">d", v)]
        return pick(forms)
    if isinstance(v, Str):
        return head(len(v), 0xa0, 32, ((0xd9, ">B", 0xff), (0xda, ">H", 0xffff), (0xdb, ">I", 2 ** 32 - 1))) + v
    if isinstance(v, bytes):
        return head(len(v), 0, 0, ((0xc4, ">B", 0xff), (0xc5, ">H", 0xffff), (0xc6, ">I", 2 ** 32 - 1))) + v
    if isinstance(v, Ext):
        n = len(v.data)
        fixed = {1: 0xd4, 2: 0xd5, 4: 0xd6, 8: 0xd7, 16: 0xd8}
        forms = ([bytes([fixed[n]])] if n in fixed else []) + \
                [bytes([op]) + struct.pack(fmt, n) for op, fmt, mx in
                 ((0xc7, ">B", 0xff), (0xc8, ">H", 0xffff), (0xc9, ">I", 2 ** 32 - 1)) if n <= mx]
        return pick(forms) + struct.pack(">b", v.t) + v.data
    if isinstance(v, Map):
        out = head(len(v), 0x80, 16, ((0xde, ">H", 0xffff), (0xdf, ">I", 2 ** 32 - 1)))
        return out + b"".join(enc(k, rnd) + enc(x, rnd) for k, x in v)
    if isinstance(v, list):
        out = head(len(v), 0x90, 16, ((0xdc, ">H", 0xffff), (0xdd, ">I", 2 ** 32 - 1)))
        return out + b"".join(enc(x, rnd) for x in v)
    raise TypeError(v)


def dec(b):
    """Decode exactly one value; raises on anything malformed or left over."""
    v, p = _dec(b, 0)
    if p != len(b):
        raise ValueError("trailing bytes")
    return v


def _take(b, p, n):
    if p + n > len(b):
        raise ValueError("truncated")
    return b[p:p + n], p + n


def _dec(b, p):
    ib, p = b[p], p + 1
    if ib < 0x80:
        return ib, p
    if ib >= 0xe0:
        return ib - 256, p
    if ib < 0x90:
        return _list(b, p, ib & 15, True)
    if ib < 0xa0:
        return _list(b, p, ib & 15, False)
    if ib < 0xc0:
        s, p = _take(b, p, ib & 31)
        return Str(s), p
    if ib == 0xc0:
        return None, p
    if ib in (0xc2, 0xc3):
        return ib == 0xc3, p
    nums = {0xca: ">f", 0xcb: ">d", 0xcc: ">B", 0xcd: ">H", 0xce: ">I", 0xcf: ">Q",
            0xd0: ">b", 0xd1: ">h", 0xd2: ">i", 0xd3: ">q"}
    if ib in nums:
        raw, p = _take(b, p, struct.calcsize(nums[ib]))
        return struct.unpack(nums[ib], raw)[0], p
    lens = {0xc4: 1, 0xc5: 2, 0xc6: 4, 0xc7: 1, 0xc8: 2, 0xc9: 4, 0xd9: 1, 0xda: 2, 0xdb: 4,
            0xdc: 2, 0xdd: 4, 0xde: 2, 0xdf: 4}
    if 0xd4 <= ib <= 0xd8:
        n = 1 << (ib - 0xd4)
    elif ib in lens:
        raw, p = _take(b, p, lens[ib])
        n = int.from_bytes(raw, "big")
    else:
        raise ValueError("0xc1")
    if ib in (0xdc, 0xdd, 0xde, 0xdf):
        return _list(b, p, n, ib >= 0xde)
    if ib in (0xc4, 0xc5, 0xc6):
        return _take(b, p, n)
    if ib in (0xd9, 0xda, 0xdb):
        s, p = _take(b, p, n)
        return Str(s), p
    t, p = _take(b, p, 1)
    data, p = _take(b, p, n)
    return Ext(struct.unpack(">b", t)[0], data), p


def _list(b, p, n, is_map):
    out = Map() if is_map else []
    for _ in range(n):
        k, p = _dec(b, p)
        if is_map:
            x, p = _dec(b, p)
            out.append((k, x))
        else:
            out.append(k)
    return out, p


def same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return struct.pack(">d", a) == struct.pack(">d", b) or (math.isnan(a) and math.isnan(b))
    if type(a) != type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def typed(v):
    if v is None or v is True or v is False:
        return v
    if isinstance(v, int):
        return {"i": str(v)}
    if isinstance(v, float):
        return {"f": struct.pack(">d", v).hex()}
    if isinstance(v, Str):
        return {"s": v.hex()}
    if isinstance(v, bytes):
        return {"b": v.hex()}
    if isinstance(v, Ext):
        return {"e": v.t, "d": v.data.hex()}
    if isinstance(v, Map):
        return {"m": [[k.hex(), typed(x)] for k, x in v]}
    return [typed(x) for x in v]


INTS = [0, 1, 0x7f, 0x80, 0xff, 0x100, 0xffff, 0x10000, 2 ** 31 - 1, 2 ** 31, 2 ** 32 - 1, 2 ** 32,
        2 ** 53 + 1, 2 ** 60, 2 ** 63 - 1, -1, -32, -33, -128, -129, -32768, -32769, -2 ** 31, -2 ** 31 - 1,
        -2 ** 32, -2 ** 60, -2 ** 63 + 1, -2 ** 63]
FLOATS = [0.0, -0.0, 1.0, -1.0, 0.5, 1.5, 1.1, 0.1, 1.0 / 3.0, 3.4028234663852886e38, 3.4028235677973366e38,
          2.0 ** -126, 2.0 ** -149, 2.0 ** -150, 1e-40, 1e300, 5e-324, 2.2250738585072014e-308,
          1.7976931348623157e308, 16777216.0, 16777217.0, math.inf, -math.inf, math.nan]
LENGTHS = [0, 1, 15, 16, 31, 32, 255, 256]


def gen(r, depth):
    k = r.randrange(12 if depth < 3 else 9)
    if k == 0:
        return r.choice([None, True, False])
    if k == 1:
        return r.choice(INTS)
    if k == 2:
        bits = r.randrange(1, 64)
        return r.randrange(-2 ** bits, 2 ** bits) if bits < 63 else r.randrange(-2 ** 63, 2 ** 63)
    if k == 3:
        return r.choice(FLOATS)
    if k == 4:
        if r.randrange(2):
            return struct.unpack(">f", struct.pack(">I", r.getrandbits(32) & 0x7f7fffff | r.getrandbits(1) << 31))[0]
        x = struct.unpack(">d", struct.pack(">Q", r.getrandbits(64)))[0]
        return 0.25 if math.isnan(x) else x
    if k in (5, 6):
        n = r.choice(LENGTHS) if depth == 0 and r.randrange(3) == 0 else r.randrange(12)
        raw = bytes(r.randrange(256) for _ in range(n))
        return Str(raw) if k == 5 else raw
    if k == 7:
        n = r.choice([0, 1, 2, 3, 4, 8, 16, 17, 255, 256] if depth == 0 else [0, 1, 2, 3, 4, 8, 16, 17])
        return Ext(r.randrange(-128, 128), bytes(r.randrange(256) for _ in range(n)))
    if k == 8:
        return Str(r.choice([b"", b"a", b"ext", b"data", "åäö".encode()]))
    n = r.choice([0, 1, 15, 16, 17]) if r.randrange(4) == 0 else r.randrange(5)
    if depth >= 1:
        n = min(n, 4)
    if k in (9, 10):
        return [gen(r, depth + 1) for _ in range(n)]
    m, seen = Map(), set()
    while len(m) < n:
        key = Str(bytes(r.randrange(256) for _ in range(r.randrange(5))))
        if key not in seen:
            seen.add(key)
            m.append((key, gen(r, depth + 1)))
    if {bytes(k) for k, _ in m} == {b"ext", b"data"}:   # would encode as an ext
        m.pop()
    return m


def check_suite(suite):
    """Our encoder against the suite's first (shortest) form; prints where the suite prefers another one."""
    for group, cases in suite.items():
        for c in cases:
            forms = [bytes.fromhex(h.replace("-", "")) for h in c["msgpack"]]
            if "timestamp" in c or "ext" in c:
                continue
            for f in forms:
                dec(f)
            if "bignum" in c:
                v = int(c["bignum"])
            elif "number" in c:
                v = c["number"]
            elif "string" in c:
                v = Str(c["string"].encode())
            elif "binary" in c:
                v = bytes.fromhex(c["binary"].replace("-", ""))
            else:
                continue
            if isinstance(v, int) and v >= 2 ** 63:     # past int64: Decode refuses it
                continue
            if enc(v) != forms[0]:
                print(f"  {group}: {v!r}: suite's first form {forms[0].hex()}, the shortest-form rule writes "
                      f"{enc(v).hex()}")


def main():
    if len(sys.argv) > 2:
        with open(sys.argv[1], "rb") as f:
            raw = f.read()
        with open(sys.argv[2], encoding="utf-8") as f:
            licence = f.read()
    else:
        with urllib.request.urlopen(SUITE_URL) as r:
            raw = r.read()
        with urllib.request.urlopen(LICENSE_URL) as r:
            licence = r.read().decode("utf-8")
    suite = json.loads(raw)
    os.makedirs(HERE, exist_ok=True)
    with open(os.path.join(HERE, "msgpack-test-suite.json"), "wb") as f:
        f.write(raw)
    with open(os.path.join(HERE, "NOTICE.txt"), "w") as f:
        f.write("msgpack-test-suite.json is msgpack-test-suite by Yusuke Kawasaki, unchanged, from\n"
                + SUITE_URL + "\n(https://github.com/kawanet/msgpack-test-suite). Its licence:\n\n" + licence)
    check_suite(suite)

    r = random.Random(20261211)
    rows = []
    for _ in range(240):
        v = gen(r, 0)
        short, wide = enc(v), enc(v, r)
        assert same(dec(short), v) and same(dec(wide), v), v
        rows.append({"v": typed(v), "hex": short.hex(), "wide": wide.hex()})
    with open(os.path.join(HERE, "roundtrip.json"), "w") as f:
        json.dump(rows, f, separators=(",", ":"))
        f.write("\n")
    sizes = {n: os.path.getsize(os.path.join(HERE, n)) for n in sorted(os.listdir(HERE))}
    print(f"roundtrip.json: {len(rows)} values; sizes {sizes}, total {sum(sizes.values())} bytes")


if __name__ == "__main__":
    main()
