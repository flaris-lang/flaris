#!/usr/bin/env python3
"""Writes tests/framing/cases.json, the oracle tests/test_framing.fls reads, with the Python 3 standard library only.

    curl -s https://en.wikipedia.org/wiki/Consistent_Overhead_Byte_Stuffing -o /tmp/cobs.html
    python3 -I tests/make_framing_fixtures.py /tmp/cobs.html

COBS here follows the C encoder and decoder on the Wikipedia page (the byte-at-a-time state machines, not the
segment walk libs/Framing.fls uses); a run of 254 non-zero bytes at the very end gets no trailing 0x01 code.
SLIP follows send_packet/recv_packet of RFC 1055 (END at both ends). The example table of the Wikipedia page
is parsed from the page (its "..." rows expanded as the counting runs they stand for), and the encoder must
reproduce every row before anything is written. The decoders implement the contract of libs/Framing.fls:

  COBS: one optional trailing 0x00 is dropped; then an empty frame, any other 0x00, or a code byte pointing
        past the end -> null.
  SLIP: one optional leading and one optional trailing END are dropped; then an END inside, an ESC followed
        by anything but ESC_END/ESC_ESC, or an ESC at the end -> null.

cases.json holds (all bytes as lowercase hex):
  cases        { name, data, cobs, slip }: wire encodings (delimiters included) of empty input, zero runs,
               253..510-byte inputs with and without zeros around the 254-byte block boundaries, all 256 byte
               values, the Wikipedia examples, seeded random inputs, and inputs full of 0xC0/0xDB
  cobs_decode  { frame, data }: hand-built malformed frames and seeded random mutations of good frames, with
               the decoder's verdict (data null = malformed)
  slip_decode  the same for SLIP
A rerun writes the same file.
"""
import html
import json
import os
import random
import re
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "framing", "cases.json")
END, ESC, ESC_END, ESC_ESC = 0xC0, 0xDB, 0xDC, 0xDD


# ---- COBS (Wikipedia's C code, transliterated) -------------------------------------------------------------

def cobs_encode(data):
    out = bytearray([0])            # out[codep] is the pending code byte
    codep, code = 0, 1
    for i, byte in enumerate(data):
        if byte:
            out.append(byte)
            code += 1
        if not byte or code == 0xFF:
            out[codep] = code
            code, codep = 1, len(out)
            if not byte or i < len(data) - 1:
                out.append(0)
    if codep < len(out):            # the C code writes the last code past its returned length here
        out[codep] = code
    return bytes(out) + b"\x00"


def cobs_decode(frame):
    if frame[-1:] == b"\x00":
        frame = frame[:-1]
    if not frame or 0 in frame:
        return None
    out, code, block = bytearray(), 0xFF, 0
    for byte in frame:
        if block:
            out.append(byte)
        else:
            block = byte
            if code != 0xFF:
                out.append(0)
            code = block
        block -= 1
    return None if block > 0 else bytes(out)   # block > 0: the last code promised more bytes


# ---- SLIP (RFC 1055) ---------------------------------------------------------------------------------------

def slip_encode(data):
    out = bytearray([END])
    for c in data:
        if c == END:
            out += bytes([ESC, ESC_END])
        elif c == ESC:
            out += bytes([ESC, ESC_ESC])
        else:
            out.append(c)
    out.append(END)
    return bytes(out)


def slip_decode(frame):
    if frame[:1] == bytes([END]):
        frame = frame[1:]
    if frame[-1:] == bytes([END]):
        frame = frame[:-1]
    out, it = bytearray(), iter(frame)
    for c in it:
        if c == END:
            return None
        if c == ESC:
            c = next(it, None)
            if c == ESC_END:
                c = END
            elif c == ESC_ESC:
                c = ESC
            else:
                return None
        out.append(c)
    return bytes(out)


# ---- The Wikipedia example table ---------------------------------------------------------------------------

def hexbytes(cell):
    """A table cell such as "FF 01 02 ... FD FE 00" as bytes; "..." is the counting run between its neighbours."""
    toks = cell.split()
    out = []
    for k, t in enumerate(toks):
        if t in ("...", "…"):
            out.extend(range(out[-1] + 1, int(toks[k + 1], 16)))
        else:
            out.append(int(t, 16))
    return bytes(out)


def wikipedia(page):
    page = re.sub(r"<style.*?</style>", "", page, flags=re.S)
    m = re.search(r"<table.*?</table>", page, re.S)
    assert m, "no table on the page"
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S)[1:]:
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
        data, enc = hexbytes(cells[1]), hexbytes(cells[3])
        assert len(data) == int(cells[2]), "row %s: %d data bytes, the table says %s" % (cells[0], len(data), cells[2])
        rows.append(("wikipedia example " + cells[0], data, enc))
    return rows


# ---- Cases -------------------------------------------------------------------------------------------------

def nonzero(n, start=0):
    return bytes(1 + (start + i) % 255 for i in range(n))


def with_zero_at(b, *at):
    b = bytearray(b)
    for k in at:
        if 0 <= k < len(b):
            b[k] = 0
    return bytes(b)


def inputs(rng, wiki):
    cases = [("empty", b""), ("one zero", b"\x00")]
    cases += [("%d zeros" % n, bytes(n)) for n in (2, 3, 10, 253, 254, 255, 256, 508, 509)]
    for n in (1, 2, 253, 254, 255, 256, 508, 509):
        base = nonzero(n, n)
        cases += [
            ("%d non-zero" % n, base),
            ("%d, zero last" % n, with_zero_at(base, n - 1)),
            ("%d, zero at 254" % n, with_zero_at(base, 254)),
            ("%d, zeros at 254 and 509" % n, with_zero_at(base, 254, 509)),
        ]
        if n <= 256:   # at the 2-block sizes these would repeat the 1-block paths at twice the bytes
            cases += [("%d, zero first" % n, with_zero_at(base, 0)),
                      ("%d, zero at 253" % n, with_zero_at(base, 253)),
                      ("%d counting (zero every 256)" % n, bytes(i % 256 for i in range(n))),
                      ("%d random" % n, bytes(rng.randrange(256) for _ in range(n)))]
    every = bytes(range(256))
    cases += [("all 256 values", every), ("all 256 values, reversed", every[::-1]), ("all 256 values twice", every * 2)]
    cases += [(name, data) for name, data, _ in wiki]
    for k in range(15):
        n = rng.choice([1, 2, 3, 5, 16, 100, 253, 254, 255, 300]) if k < 9 else rng.randrange(300)
        kind = k % 3
        if kind == 0:
            b = bytes(rng.randrange(256) for _ in range(n))
        elif kind == 1:
            b = bytes(rng.choice((0, rng.randrange(256))) for _ in range(n))   # about half zeros
        else:
            b = bytes(rng.randrange(1, 256) if rng.random() > 0.002 else 0 for _ in range(n))   # long runs
        cases.append(("random #%d (%d bytes)" % (k, n), b))
    special = (END, ESC, ESC_END, ESC_ESC, 0, 1)
    cases += [("all END", bytes([END]) * 10), ("all ESC", bytes([ESC]) * 10),
              ("END ESC alternating", bytes([END, ESC]) * 20), ("literal ESC ESC_END", bytes([ESC, ESC_END]) * 5),
              ("literal ESC ESC_ESC", bytes([ESC, ESC_ESC]) * 5), ("ESC_END ESC_ESC alone", bytes([ESC_END, ESC_ESC]))]
    for k in range(12):
        n = rng.randrange(1, 300)
        cases.append(("SLIP specials #%d (%d bytes)" % (k, n), bytes(rng.choice(special) for _ in range(n))))
    return cases


def mutate(rng, b):
    b = bytearray(b)
    op = rng.randrange(4)
    if op == 0 and b:
        b[rng.randrange(len(b))] = rng.randrange(256)
    elif op == 1 and b:
        del b[rng.randrange(len(b)):]
    elif op == 2:
        b.insert(rng.randrange(len(b) + 1), rng.randrange(256))
    elif b:
        b[rng.randrange(len(b))] = rng.choice((0, 1, 2, 0xFE, 0xFF, END, ESC, ESC_END, ESC_ESC))
    return bytes(b)


def decode_cases(rng, good, decode, hand):
    out = [(f, decode(f)) for f in hand]
    for _ in range(100):
        f = rng.choice(good)
        for _ in range(rng.randrange(1, 3)):
            f = mutate(rng, f)
        out.append((f, decode(f)))
    for _ in range(40):   # short random byte strings: some decode, most do not
        f = bytes(rng.randrange(256) if rng.random() < 0.5 else rng.randrange(1, 6) for _ in range(rng.randrange(1, 12)))
        out.append((f, decode(f)))
    return [{"frame": f.hex(), "data": None if d is None else d.hex()} for f, d in out]


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: make_framing_fixtures.py <saved Wikipedia COBS page>")
    with open(sys.argv[1], encoding="utf-8") as f:
        wiki = wikipedia(f.read())
    assert len(wiki) >= 10, "parsed only %d example rows - has the page layout changed?" % len(wiki)
    for name, data, enc in wiki:
        assert cobs_encode(data) == enc, name + ": encoder disagrees with the page"
        assert cobs_decode(enc) == data, name + ": decoder disagrees with the page"

    rng = random.Random(20261211)
    cases = inputs(rng, wiki)
    rows = []
    for name, data in cases:
        c, s = cobs_encode(data), slip_encode(data)
        assert cobs_decode(c) == data and cobs_decode(c[:-1]) == data, name
        assert 0 not in c[:-1] and len(c) - 1 - len(data) <= max(1, -(-len(data) // 254)), name
        assert slip_decode(s) == data and slip_decode(s[1:-1]) == data and END not in s[1:-1], name
        rows.append({"name": name, "data": data.hex(), "cobs": c.hex(), "slip": s.hex()})

    good = [cobs_encode(d) for _, d in cases if len(d) < 130] + [cobs_encode(nonzero(254)), cobs_encode(with_zero_at(nonzero(255), 254))]
    paper = bytes([0xFF]) + nonzero(254) + b"\x01"   # the paper's encoder ends a full final block with 0x01
    hand_cobs = [b"", b"\x00", b"\x00\x00", b"\x02", b"\x03\x11", b"\x01\x00\x01", b"\x02\x11\x00\x00",
                 bytes([0xFF]) + nonzero(253), bytes([0xFF]) + nonzero(254), paper, paper + b"\x00",
                 b"\x05\x11\x00\x33\x44", b"\x01\x01\x00", b"\x01", b"\x01\x01", b"\x00\x01"]
    assert cobs_decode(paper) == nonzero(254)
    good_slip = [slip_encode(d) for _, d in cases if len(d) < 130]
    E, X = bytes([END]), bytes([ESC])
    hand_slip = [b"", E, E + E, X, X + bytes([ESC_END]), X + bytes([ESC_ESC]), X + b"\x00", X + E, E + X,
                 b"\x41" + E + b"\x42", E + E + b"\x41" + E, E + b"\x41" + E + E, X + X, b"\x41" + X + E]

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({"source": "tests/make_framing_fixtures.py (COBS: Wikipedia C code and example table; SLIP: RFC 1055)",
                   "cases": rows,
                   "cobs_decode": decode_cases(rng, good, cobs_decode, hand_cobs),
                   "slip_decode": decode_cases(rng, good_slip, slip_decode, hand_slip)}, f, indent=0)
        f.write("\n")
    print("%d cases (%d Wikipedia examples verified), %s" % (len(rows), len(wiki), OUT))


main()
