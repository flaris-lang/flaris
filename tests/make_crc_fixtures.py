#!/usr/bin/env python3
"""Writes the CRC fixtures that tests/test_crc.fls reads, and the built-in catalogue of libs/Crc.fls, from the reveng
CRC catalogue (Greg Cook, https://reveng.sourceforge.io/crc-catalogue/all.htm).

    curl -s https://reveng.sourceforge.io/crc-catalogue/all.htm -o /tmp/all.htm
    python3 -I tests/make_crc_fixtures.py /tmp/all.htm

The catalogue page is parsed, never transcribed. A plain bit-by-bit Rocksoft-model CRC (no table) must reproduce
every row's `check` (the CRC of ASCII "123456789") and, where refin == refout, its `residue` - that validates the
parse. It writes:
  tests/crc/catalogue.json  every row: name, aliases, width, poly, init, refin, refout, xorout, check, residue
                            (values as lowercase hex strings, zero-padded to ceil(width/4) digits)
  tests/crc/random.json     seeded random inputs (byte arrays, lengths 0, 1, 7, 64, 1000) and, per algorithm,
                            their CRCs by the bit-by-bit model (hex strings as above); plus "custom": random
                            parameter sets (every width 1..64, refin/refout in all four combinations; values as
                            signed 64-bit ints, as Flaris holds them) with their CRCs of the same inputs
and rewrites the lines between the GENERATED CATALOGUE markers in libs/Crc.fls (rows of width <= 64).
A rerun on the same page writes the same files.
"""
import html
import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "crc")
LIB = os.path.join(ROOT, "libs", "Crc.fls")
FIELDS = ("width", "poly", "init", "refin", "refout", "xorout", "check", "residue")
BEGIN = "    // BEGIN GENERATED CATALOGUE"
END = "    // END GENERATED CATALOGUE"


def parse(page):
    rows = []
    # each entry: <H3>..</H3> <P><CODE>width=.. name="..."</CODE></P> <UL>.. <LI>Alias: <STRONG>..</STRONG>, ..</LI>
    # (the first entry of each width also carries a <A NAME="crc.cat-bits.N"></A> anchor)
    head = r'<H3>(?:<A NAME="crc\.cat-bits\.[^"]*"></A>)?<A NAME="crc\.cat\.[^"]*">(.*?)</A></H3>'
    for m in re.finditer(head + r'(.*?)(?=<H3>|<H2>|\Z)', page, re.S):
        code = re.search(r"<CODE>(width=.*?)</CODE>", m.group(2), re.S)
        assert code, m.group(1)
        kv = dict(re.findall(r'(\w+)=("[^"]*"|\S+)', html.unescape(code.group(1))))
        row = {"name": kv["name"].strip('"')}
        assert row["name"] == html.unescape(m.group(1)), (row["name"], m.group(1))
        for f in FIELDS:
            v = kv[f]
            row[f] = (v == "true") if f in ("refin", "refout") else int(v, 0)
        alias = re.search(r"<LI>Alias:(.*?)</LI>", m.group(2), re.S)
        row["aliases"] = [html.unescape(a) for a in re.findall(r"<STRONG>(.*?)</STRONG>", alias.group(1))] if alias else []
        rows.append(row)
    assert len(rows) == len(re.findall(r'name="[^"]*"</CODE>', page)), "an entry's heading did not parse"
    return rows


def reflect(v, w):
    return int(format(v, "0%db" % w)[::-1], 2)


def feed(p, reg, bits):
    """The Rocksoft register after shifting in `bits` (0/1, in transmission order), MSB-first register."""
    w = p["width"]
    for bit in bits:
        fb = ((reg >> (w - 1)) & 1) ^ bit
        reg = (reg << 1) & ((1 << w) - 1)
        if fb:
            reg ^= p["poly"]
    return reg


def data_bits(p, data):
    order = range(8) if p["refin"] else range(7, -1, -1)   # refin: each byte LSB first
    return [(b >> k) & 1 for b in data for k in order]


def crc(p, data):
    reg = feed(p, p["init"], data_bits(p, data))
    return (reflect(reg, p["width"]) if p["refout"] else reg) ^ p["xorout"]


def residue(p, data):
    """Register (refout-reflected, no xorout) after a message plus its own CRC; only defined here for refin == refout."""
    w, c = p["width"], crc(p, data)
    order = range(w) if p["refin"] else range(w - 1, -1, -1)   # reflected CRCs go out LSB first
    reg = feed(p, feed(p, p["init"], data_bits(p, data)), [(c >> k) & 1 for k in order])
    return reflect(reg, w) if p["refout"] else reg


def hexw(v, w):
    return format(v, "0%dx" % ((w + 3) // 4))


def flaris_int(v):
    """A Flaris literal: hex, or signed decimal when bit 63 is set (the compiler rejects such hex literals)."""
    return str(v - (1 << 64)) if v >= 1 << 63 else "0x" + format(v, "x")


def flaris_rows(rows):
    out = []
    for r in rows:
        if r["width"] > 64:
            continue
        aliases = ", ".join('"%s"' % a for a in r["aliases"])
        vals = ", ".join("%s: %s" % (f, str(r[f]).lower() if f in ("refin", "refout") else
                                     (str(r[f]) if f == "width" else flaris_int(r[f]))) for f in FIELDS)
        out.append('    { name: "%s", aliases: [%s], %s },' % (r["name"], aliases, vals))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: make_crc_fixtures.py <reveng all.htm>")
    with open(sys.argv[1], encoding="utf-8") as f:
        rows = parse(f.read())
    assert len(rows) >= 100, "parsed only %d rows - has the page layout changed?" % len(rows)

    seen = set()
    for r in rows:
        for n in [r["name"]] + r["aliases"]:
            assert n.upper() not in seen, "duplicate name/alias " + n
            seen.add(n.upper())
        assert crc(r, b"123456789") == r["check"], "check mismatch " + r["name"]
        if r["refin"] == r["refout"]:
            assert residue(r, b"123456789") == r["residue"], "residue mismatch " + r["name"]

    os.makedirs(OUT, exist_ok=True)
    cat = [dict(name=r["name"], aliases=r["aliases"], width=r["width"],
                **{f: (r[f] if f in ("refin", "refout") else hexw(r[f], r["width"])) for f in FIELDS[1:]})
           for r in rows]
    with open(os.path.join(OUT, "catalogue.json"), "w") as f:
        json.dump({"source": "https://reveng.sourceforge.io/crc-catalogue/all.htm", "algorithms": cat}, f, indent=1)
        f.write("\n")

    rng = random.Random(20261211)
    inputs = [bytes(rng.randrange(256) for _ in range(n)) for n in (0, 1, 7, 64, 1000)]
    results = {r["name"]: [hexw(crc(r, d), r["width"]) for d in inputs] for r in rows}
    custom = []
    for w in range(1, 65):
        p = {"width": w, "poly": rng.getrandbits(w), "init": rng.getrandbits(w), "refin": w % 2 == 1,
             "refout": w % 4 in (1, 2), "xorout": rng.getrandbits(w)}
        crcs = [hexw(crc(p, d), w) for d in inputs]
        custom.append(dict({k: (v - (1 << 64) if type(v) is int and v >= 1 << 63 else v) for k, v in p.items()},
                           crcs=crcs))
    with open(os.path.join(OUT, "random.json"), "w") as f:
        json.dump({"inputs": [list(d) for d in inputs], "results": results, "custom": custom}, f)
        f.write("\n")

    with open(LIB, encoding="utf-8") as f:
        lib = f.read().split("\n")
    a, b = lib.index(BEGIN), lib.index(END)
    lib[a + 1:b] = flaris_rows(rows)
    with open(LIB, "w", encoding="utf-8") as f:
        f.write("\n".join(lib))
    print("%d algorithms (%d in libs/Crc.fls), checks and residues verified" %
          (len(rows), sum(r["width"] <= 64 for r in rows)))


main()
