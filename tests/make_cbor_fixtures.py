#!/usr/bin/env python3
"""Writes the fixtures tests/test_cbor.fls reads, with the Python 3 standard library only:

  tests/cbor/appendix_a.json  every (diagnostic, hex) row of RFC 8949 Appendix A (Table 6), extracted from the
                              RFC text - nothing typed by hand
  tests/cbor/floats.json      edge-case floats (as their IEEE 754 double bits) with the preferred serialization
                              RFC 8949 section 4.2.2 asks for - the shortest of half/single/double that
                              round-trips exactly - computed with struct

    python3 tests/make_cbor_fixtures.py               # downloads RFC 8949 from rfc-editor.org
    python3 tests/make_cbor_fixtures.py rfc8949.txt   # or reads a local copy
"""
import json
import math
import os
import struct
import sys
import urllib.request

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cbor")
URL = "https://www.rfc-editor.org/rfc/rfc8949.txt"


def appendix_a(text):
    """The rows of Table 6: cells continue over several lines until the next +---+ separator."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Appendix A."))
    end = next(i for i in range(start, len(lines)) if "Table 6:" in lines[i])
    rows, diag, enc = [], [], []
    for line in lines[start:end]:
        s = line.strip()
        if s.startswith("+"):
            if diag and diag[0] != "Diagnostic":
                rows.append({"diag": " ".join(d for d in diag if d), "hex": "".join(enc)[2:]})
            diag, enc = [], []
        elif s.startswith("|"):
            _, d, e, _ = s.split("|")
            diag.append(d.strip())
            enc.append(e.strip())
    for r in rows:
        bytes.fromhex(r["hex"])  # every encoded cell is whole hex
    return rows


def preferred(x):
    """Shortest exact encoding: half (0xf9), single (0xfa), else double (0xfb); every NaN as f97e00."""
    if math.isnan(x):
        return "f97e00"
    exact = struct.pack(">d", x)
    for fmt, ib in ((">e", "f9"), (">f", "fa")):
        try:
            p = struct.pack(fmt, x)
        except OverflowError:
            continue
        if struct.pack(">d", struct.unpack(fmt, p)[0]) == exact:
            return ib + p.hex()
    return "fb" + exact.hex()


FLOATS = [
    0.0, -0.0, 1.0, -1.0, 1.5, 1.1, -4.1, 23.5, 0.1, 1.0 / 3.0,
    65504.0, 65505.0, 32768.0, 65536.0, 100000.0, 1.7e9, 1363896240.5,
    1e-7, 5.960464477539063e-8, -5.960464477539063e-8, 3 * 2.0 ** -24,
    2.0 ** -14, 2.0 ** -14 - 2.0 ** -24, 2.0 ** -25, 2.0 ** -149, 2.0 ** -126, 1e-40,
    3.4028234663852886e38, 3.4028235677973366e38, 1e300, 5e-324, 2.2250738585072014e-308,
    1.7976931348623157e308, math.inf, -math.inf, math.nan,
]


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            text = f.read()
    else:
        with urllib.request.urlopen(URL) as r:
            text = r.read().decode("utf-8")
    os.makedirs(HERE, exist_ok=True)
    rows = appendix_a(text)
    with open(os.path.join(HERE, "appendix_a.json"), "w") as f:
        json.dump(rows, f, indent=1)
    floats = [{"bits": struct.pack(">d", x).hex(), "hex": preferred(x), "note": repr(x)} for x in FLOATS]
    with open(os.path.join(HERE, "floats.json"), "w") as f:
        json.dump(floats, f, indent=1)
    print(f"appendix_a.json: {len(rows)} rows, floats.json: {len(floats)} values")


if __name__ == "__main__":
    main()
