#!/usr/bin/env python3
"""Writes the LZ4 fixtures that tests/test_lz4.fls reads, with the reference `lz4` CLI as the encoder.

    python3 -I tests/make_lz4_fixtures.py                        # fixtures only
    python3 -I tests/make_lz4_fixtures.py --oracle path/to/flarisvm  # and check libs/Lz4.fls's encoder

Small seeded inputs (empty, 1 byte, 4 KB of word-list text, 1 KB of random bytes, CSV records, 150 KB of a
repeated period that spans three 64 KB blocks) are compressed by the CLI, one case per feature (levels 1 and 9,
--content-size, --no-frame-crc, linked blocks, block sizes 64 KB..4 MB, block checksums, a raw block, the legacy
format), plus multi-frame streams (two frames, a skippable frame between frames, legacy followed by a frame, the
kernel's zero end marker). Every case is decoded back by `lz4 -d` before it is written. Writes:
  tests/lz4/<case>.lz4   the compressed stream
  tests/lz4/cases.json   per case: file, the original's length and SHA-256 (the originals are not stored)
  tests/lz4/xxh32.json   seeded byte strings and their xxHash32 (seed 0) by the stdlib-only xxh32 below, which
                         must first reproduce every content checksum and header checksum the CLI wrote
--oracle runs the given VM on a generated Flaris program that compresses every input (plus one over 4 MiB) with
Lz4.Compress and Lz4.CompressBlock; the frames must decode with `lz4 -d`, the raw blocks with the block decoder
below. Run it from anywhere; a rerun writes the same files.
"""
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "lz4")
LZ4 = "/opt/homebrew/bin/lz4"
M32 = 0xFFFFFFFF
P1, P2, P3, P4, P5 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D, 0x27D4EB2F, 0x165667B1


def rotl(x, r):
    return ((x << r) | (x >> (32 - r))) & M32


def xxh32(data, seed=0):
    n, i = len(data), 0
    u32 = lambda k: int.from_bytes(data[k:k + 4], "little")
    if n >= 16:
        v = [(seed + P1 + P2) & M32, (seed + P2) & M32, seed, (seed - P1) & M32]
        while i + 16 <= n:
            for k in range(4):
                v[k] = (rotl((v[k] + u32(i) * P2) & M32, 13) * P1) & M32
                i += 4
        acc = (rotl(v[0], 1) + rotl(v[1], 7) + rotl(v[2], 12) + rotl(v[3], 18)) & M32
    else:
        acc = (seed + P5) & M32
    acc = (acc + n) & M32
    while i + 4 <= n:
        acc = (rotl((acc + u32(i) * P3) & M32, 17) * P4) & M32
        i += 4
    while i < n:
        acc = (rotl((acc + data[i] * P5) & M32, 11) * P1) & M32
        i += 1
    acc ^= acc >> 15
    acc = (acc * P2) & M32
    acc ^= acc >> 13
    acc = (acc * P3) & M32
    return acc ^ (acc >> 16)


def block_decode(src, size):
    """The raw LZ4 block format, strictly: None unless src decodes to exactly `size` bytes and keeps the end
    rules (the last match starts at least 12 bytes before the end and ends at least 5 bytes before it)."""
    out, p, last = bytearray(), 0, (0, 0)
    while True:
        if p >= len(src):
            return None
        tok = src[p]; p += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                if p >= len(src):
                    return None
                b = src[p]; p += 1; lit += b
                if b != 255:
                    break
        if p + lit > len(src):
            return None
        out += src[p:p + lit]; p += lit
        if p == len(src):
            ok = len(out) == size and (last == (0, 0) or (last[0] <= size - 12 and last[1] <= size - 5))
            return bytes(out) if ok else None
        if p + 2 > len(src):
            return None
        off = src[p] | (src[p + 1] << 8); p += 2
        if off == 0 or off > len(out):
            return None
        ml = (tok & 15) + 4
        if tok & 15 == 15:
            while True:
                if p >= len(src):
                    return None
                b = src[p]; p += 1; ml += b
                if b != 255:
                    break
        last = (len(out), len(out) + ml)
        for _ in range(ml):
            out.append(out[-off])


WORDS = ("the of and to in is that for it as was with be by on not he this are or his from at which but have an "
         "they you were her she there been one all we their has would when if so no will more can out up into do "
         "time only could new about some them other than then its may two first any these like over such our "
         "sensor packet value error retry frame block window offset length stream device kernel broker record").split()


def inputs():
    r = random.Random(4242)
    text = []
    while sum(len(w) for w in text) < 4000:
        text.append(r.choice(WORDS) + ("\n" if r.random() < 0.08 else " "))
    text = "".join(text).encode()
    rand = bytes(r.getrandbits(8) for _ in range(1024))
    rec = "".join("%06d,device-%03d,%s,%d.%02d\n" % (i, i % 37, ("OK", "WARN", "FAIL")[i % 3 if i % 11 else 2],
                                                     20 + i % 9, i * 7 % 100) for i in range(300)).encode()
    # 150 KB: a 397-byte random period, every 8th copy with one byte changed. Three 64 KB blocks under -B4
    # that each start with a long literal run (independent) or a match into the previous block (linked).
    period, per = bytes(r.getrandbits(8) for _ in range(397)), bytearray()
    for k in range(380):
        chunk = bytearray(period)
        if k % 8 == 0:
            chunk[k * 37 % 397] ^= (k & 255) | 1
        per += chunk
    mix = bytearray()                                    # for --oracle only: never stored
    while len(mix) < 300000:
        k = r.randrange(4)
        if k == 0:
            mix += text[r.randrange(len(text) // 2):][:r.randrange(500, 8000)]
        elif k == 1:
            mix += bytes(r.getrandbits(8) for _ in range(r.randrange(50, 600)))
        elif k == 2:
            mix += bytes([r.randrange(256)]) * r.randrange(10, 3000)
        else:
            mix += rec[r.randrange(len(rec) // 2):][:r.randrange(500, 9000)]
    return {"empty": b"", "one": b"Z", "text": text, "random": rand, "records": rec,
            "periodic": bytes(per[:150000]), "mix": bytes(mix[:300000])}


# One CLI case per feature; the round trips over many sizes and contents live in tests/test_lz4.fls.
CASES = [("empty_l1", "empty", []), ("empty_legacy", "empty", ["-l"]),
         ("one_l1", "one", []), ("one_bx", "one", ["-BX"]),
         ("text_b7", "text", ["-B7"]),                   # the default block size, content checksum
         ("text_l9", "text", ["-9"]),                    # HC: other match choices than level 1
         ("text_nocrc", "text", ["--no-frame-crc"]),
         ("text_bx", "text", ["-BX"]),                   # block and content checksums
         ("text_legacy", "text", ["-l"]),
         ("records_cs", "records", ["--content-size"]),
         ("records_b5", "records", ["-B5"]),
         ("random_b6", "random", ["-B6"]),               # incompressible: stored as a raw block
         ("periodic_b4", "periodic", ["-B4"]),           # three independent 64 KB blocks
         ("periodic_bd", "periodic", ["-B4", "-BD"]),    # linked blocks
         ("periodic_all", "periodic", ["-B4", "-BD", "-BX", "--content-size"])]


def nblocks(frame):
    """Data blocks in an LZ4 frame without content size or block checksums."""
    p, n = 7, 0
    while int.from_bytes(frame[p:p + 4], "little"):
        p += 4 + (int.from_bytes(frame[p:p + 4], "little") & 0x7FFFFFFF)
        n += 1
    return n


def lz4(args, data, tmp):
    path = os.path.join(tmp, "in.bin")
    with open(path, "wb") as f:
        f.write(data)
    return subprocess.run([LZ4, "-q", "-c", "--single-thread"] + args + [path], check=True,
                          capture_output=True).stdout


def unlz4(stream):
    return subprocess.run([LZ4, "-q", "-d", "-c"], input=stream, check=True, capture_output=True).stdout


def check_xxh32(stream, orig):
    """Every LZ4 frame the CLI wrote must carry header and content checksums our xxh32 reproduces."""
    if int.from_bytes(stream[:4], "little") != 0x184D2204:
        return 0
    flg = stream[4]
    dlen = 2 + (8 if flg & 8 else 0) + (4 if flg & 1 else 0)
    assert stream[4 + dlen] == (xxh32(stream[4:4 + dlen]) >> 8) & 0xFF, "header checksum"
    if flg & 4:
        assert int.from_bytes(stream[-4:], "little") == xxh32(orig), "content checksum"
        return 2
    return 1


def main():
    oracle = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] == "--oracle" else None
    os.makedirs(OUT, exist_ok=True)
    ins = inputs()
    cases, checked = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        def add(name, stream, orig):
            nonlocal checked
            assert unlz4(stream) == orig, name
            with open(os.path.join(OUT, name + ".lz4"), "wb") as f:
                f.write(stream)
            cases.append({"file": name + ".lz4", "len": len(orig), "sha256": hashlib.sha256(orig).hexdigest()})

        for name, iname, args in CASES:
            s = lz4(args, ins[iname], tmp)
            checked += check_xxh32(s, ins[iname])
            add(name, s, ins[iname])
        b4, bd = (open(os.path.join(OUT, "periodic_%s.lz4" % v), "rb").read() for v in ("b4", "bd"))
        assert nblocks(b4) == 3 and nblocks(bd) == 3 and len(bd) < len(b4), "periodic: 3 blocks, linked ones smaller"

        t, rec, one = ins["text"], ins["records"], ins["one"]
        add("multi_two_frames", lz4([], t, tmp) + lz4(["-BX", "--content-size"], rec, tmp), t + rec)
        skip = (0x184D2A53).to_bytes(4, "little") + (7).to_bytes(4, "little") + b"userdat"
        add("multi_skippable", lz4([], one, tmp) + skip + lz4(["-BD"], t, tmp), one + t)
        add("multi_legacy_then_frame", lz4(["-l"], t, tmp) + lz4([], rec, tmp), t + rec)
        add("multi_legacy_zero_end", lz4(["-l"], rec, tmp) + bytes(4), rec)

        r = random.Random(7)
        vec = []
        for n in (0, 1, 3, 4, 5, 15, 16, 17, 31, 32, 33, 63, 64, 100, 1000):
            b = bytes(r.getrandbits(8) for _ in range(n))
            vec.append({"bytes": list(b), "xxh32": xxh32(b)})
        with open(os.path.join(OUT, "xxh32.json"), "w") as f:
            json.dump({"vectors": vec}, f, indent=0)
            f.write("\n")
        with open(os.path.join(OUT, "cases.json"), "w") as f:
            json.dump({"cases": cases}, f, indent=1)
            f.write("\n")
        total = sum(os.path.getsize(os.path.join(OUT, x)) for x in os.listdir(OUT))
        print("%d cases, %d frames' checksums matched xxh32, tests/lz4 is %d bytes" % (len(cases), checked, total))
        assert total < 150000, "tests/lz4 over 150 KB"
        if oracle:
            run_oracle(oracle, ins, tmp)


def run_oracle(vm, ins, tmp):
    """Lz4.Compress output must decode with the CLI, Lz4.CompressBlock output with block_decode."""
    r = random.Random(99)
    big = bytes(r.getrandbits(8) for _ in range(300000)) + ins["mix"] * 14 + ins["text"][:1]   # > 4 MiB
    allin = dict(ins, big=big, **{"short%d" % n: ins["text"][:n] for n in (2, 5, 11, 12, 13, 14, 20)})
    names = sorted(allin)
    for name in names:
        with open(os.path.join(tmp, name + ".in"), "wb") as f:
            f.write(allin[name])
    prog = os.path.join(tmp, "oracle.fls")
    with open(prog, "w") as f:
        f.write('import { Lz4 } from library("Lz4", "1.0");\n'
                'fn Main(): int {\n'
                '    let dir = "%s/";\n'
                '    foreach (n in %s) {\n'
                '        let src = File.ReadAllBytes(dir + n + ".in");\n'
                '        File.WriteAllBytes(dir + n + ".frame", Lz4.Compress(src));\n'
                '        File.WriteAllBytes(dir + n + ".block", Lz4.CompressBlock(src));\n'
                '    }\n'
                '    return 0;\n'
                '}\n' % (tmp, json.dumps(names)))
    subprocess.run([vm, "--libs=" + os.path.join(ROOT, "libs"), prog], check=True)
    for name in names:
        orig = allin[name]
        with open(os.path.join(tmp, name + ".frame"), "rb") as f:
            frame = f.read()
        with open(os.path.join(tmp, name + ".block"), "rb") as f:
            block = f.read()
        assert unlz4(frame) == orig, name + ": lz4 -d disagrees with Lz4.Compress"
        assert check_xxh32(frame, orig) == 2, name
        assert block_decode(block, len(orig)) == orig, name + ": Lz4.CompressBlock does not decode"
        ref = len(lz4([], orig, tmp))
        print("oracle %-8s %8d B -> frame %8d B (lz4 -1: %8d B, %+.1f%%), block %8d B" %
              (name, len(orig), len(frame), ref, 100.0 * (len(frame) - ref) / max(ref, 1), len(block)))
    print("oracle: %d inputs, every frame decoded by lz4 -d and every raw block by the block decoder, end rules kept" % len(names))


if __name__ == "__main__":
    main()
