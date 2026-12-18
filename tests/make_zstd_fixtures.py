#!/usr/bin/env python3
"""Writes the Zstandard fixtures that tests/test_zstd.fls reads.

    python3 -I tests/make_zstd_fixtures.py [path/to/zstd]       (default /opt/homebrew/bin/zstd)

Inputs are built from seeded generators (nothing is transcribed) and compressed with the zstd CLI. Only the
frames are stored, as tests/zstd/<case>.zst; tests/zstd/cases.json records, per case, the length and SHA-256 of
what the frame must decode to, or "fail" for a frame that must fail. The originals are not stored, so the
fixtures stay small. The zstd repository's golden-decompression(-errors) files are fetched with curl into
tests/zstd/golden/ when reachable; the expected output of each is what the zstd CLI decodes it to.
A rerun with the same CLI writes the same files.
"""
import hashlib
import json
import os
import random
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "zstd")
GOLDEN = os.path.join(OUT, "golden")
ZSTD = sys.argv[1] if len(sys.argv) > 1 else "/opt/homebrew/bin/zstd"
RAW = "https://raw.githubusercontent.com/facebook/zstd/dev/tests/"
# The golden files that reach a path nothing else here does: an RLE first block, Number_of_Sequences 0 in its
# 2-byte form, a repeat offset that resolves to 0, a Huffman-weight stream too short for its two states.
GOLDEN_OK = ["rle-first-block.zst", "zeroSeq_2B.zst"]
GOLDEN_ERR = ["off0.bin.zst", "truncated_huff_state.zst"]


def inputs():
    rng = random.Random(8878)
    letters = "etaoinshrdlucmfwypvbgkjqxz"
    words = ["".join(rng.choice(letters[:rng.randint(8, 26)]) for _ in range(rng.randint(1, 9)))
             for _ in range(600)]

    def text(n):
        out, line = [], 0
        while sum(map(len, out)) < n:
            w = rng.choice(words) if rng.random() < 0.8 else rng.choice(words[:40])
            line += len(w) + 1
            out.append(w + ("\n" if line > 70 else rng.choice(" " * 12 + ", ")))
            if line > 70:
                line = 0
        return "".join(out).encode()[:n]

    def records(n):
        out = bytearray()
        i = 0
        while len(out) < n:
            out += struct.pack("<IHHdB7s", 1000 + i, i % 17, 0xBEEF, i * 0.25, i % 3, b"sensor\x00")
            i += 1
        return bytes(out[:n])

    # low16: literals of 16 small values, so the Huffman weights are stored directly (4 bits each).
    # mutff: pieces of a base, each followed by 0xFF: blocks whose literals are all 0xFF (RLE literals).
    r2 = random.Random(3)
    base = r2.randbytes(3000)
    mutff = bytearray(base)
    while len(mutff) < 150000:
        a, n = r2.randrange(0, 2500), r2.randrange(100, 500)
        mutff += base[a:a + n] + b"\xff"

    zeros = b"\x00" * 150000 + b"\x01" + b"\x00" * 70000 + b"tail"
    mix = text(20000) + records(10000) + b"\x00" * 10000 + rng.randbytes(5000) + text(7000)
    return {
        "empty": b"",
        "one": b"A",
        "text": text(20000),
        "random": rng.randbytes(4000),
        "zeros": zeros,
        "records": records(16000),
        "mix": mix,
        "small": text(6000),
        "low16": bytes(r2.randrange(16) for _ in range(4000)),
        "mutff": bytes(mutff),
    }


def crafted():
    """A frame no CLI setting writes, built here and checked against the CLI: a raw block "ABCDEFGH"; a compressed
    block of RLE literals with the 1-byte header ("q" x 6) and no sequences; and a compressed block of 32768
    sequences, so Number_of_Sequences takes its 3-byte form, with all three codes in RLE_Mode (literal length 0,
    Offset_Value 1, match length 3): with no literals, Offset_Value 1 means Repeated_Offset2, so the offsets
    alternate 4, 1, 4, ..."""
    def block(last, btype, size, body):
        return struct.pack("<I", last | (btype << 1) | (size << 3))[:3] + body
    raw = b"ABCDEFGH"
    rle = bytes([1 | (6 << 3), ord("q"), 0])                  # RLE literals, Regenerated_Size 6; 0 sequences
    n = 32768
    seq = bytes([0, 0xFF]) + struct.pack("<H", n - 0x7F00) + bytes([0x54, 0, 0, 0, 0x01])
    size = len(raw) + 6 + 3 * n
    header = struct.pack("<IBI", 0xFD2FB528, 0xA0, size)      # single segment, 4-byte Frame_Content_Size
    return header + block(0, 0, len(raw), raw) + block(0, 2, len(rle), rle) + block(1, 2, len(seq), seq)


def zstd(args, data, stdin_stream=False):
    if stdin_stream:   # piped: the CLI cannot know the size, so the frame has no Frame_Content_Size
        return subprocess.run([ZSTD, "-q", "-c"] + args, input=data, capture_output=True, check=True).stdout
    path = os.path.join(OUT, "_in.bin")
    with open(path, "wb") as f:
        f.write(data)
    try:
        return subprocess.run([ZSTD, "-q", "-c", "-f"] + args + [path], capture_output=True, check=True).stdout
    finally:
        os.remove(path)


def with_dict_id(frame, did):
    """The frame with a 1-byte Dictionary_ID field added to its header (Dictionary_ID_Flag = 1)."""
    fhd = frame[4]
    assert fhd & 3 == 0
    at = 5 if fhd & 0x20 else 6           # just past the Window_Descriptor, if any
    return frame[:4] + bytes([fhd | 1]) + frame[5:at] + bytes([did]) + frame[at:]


def main():
    os.makedirs(GOLDEN, exist_ok=True)
    for d in (OUT, GOLDEN):                           # this script owns the .zst files here
        for n in os.listdir(d):
            if n.endswith(".zst"):
                os.remove(os.path.join(d, n))
    data = inputs()
    cases = []

    def add(name, frame, expect):
        with open(os.path.join(OUT, name + ".zst"), "wb") as f:
            f.write(frame)
        row = {"name": name, "file": name + ".zst"}
        if expect is None:
            row["fail"] = True
        else:
            row["len"] = len(expect)
            row["sha256"] = hashlib.sha256(expect).hexdigest()
        cases.append(row)
        return frame

    # Each case reaches a decode path or frame layout the others do not (checked with an instrumented decoder).
    one = add("one_l3", zstd(["-3"], data["one"]), data["one"])
    empty = add("empty_l3", zstd(["-3"], data["empty"]), data["empty"])
    zeros = add("zeros_l19", zstd(["-19"], data["zeros"]), data["zeros"])
    add("text_l3", zstd(["-3"], data["text"]), data["text"])
    add("records_l19", zstd(["-19"], data["records"]), data["records"])
    add("records_nocheck", zstd(["-3", "--no-check"], data["records"]), data["records"])
    add("random_l3", zstd(["-3"], data["random"]), data["random"])       # incompressible: raw blocks
    # Piped, so without Frame_Content_Size; the CLI then keeps its full block size, which these paths need:
    # Huffman literals over 16 KiB (-1), raw literals over 4 KiB and treeless single-stream literals (-19).
    add("mix_l1", zstd(["-1"], data["mix"], stdin_stream=True), data["mix"])
    add("mix_l19", zstd(["-19"], data["mix"], stdin_stream=True), data["mix"])
    add("low16_l19", zstd(["-19"], data["low16"]), data["low16"])
    add("mutff_l22", zstd(["--ultra", "-22"], data["mutff"]), data["mutff"])
    add("small_wlog10", zstd(["-3", "--zstd=wlog=10"], data["small"]), data["small"])   # many blocks
    add("small_blocks1k", zstd(["-19", "--target-compressed-block-size=1024"], data["small"]), data["small"])
    ok = subprocess.run([ZSTD, "-q", "-d", "-c"], input=crafted(), capture_output=True, check=True).stdout
    add("crafted", crafted(), ok)

    add("two_frames", one + zeros, data["one"] + data["zeros"])
    skip = struct.pack("<II", 0x184D2A53, 10) + bytes(range(10))
    add("skippable_between", one + skip + empty + one, b"AA")
    add("skippable_only", skip, None)                 # no Zstandard frame at all
    add("trailing_garbage", one + b"\x01\x02\x03", None)
    add("dict_id_0", with_dict_id(one, 0), data["one"])
    add("dict_id_7", with_dict_id(one, 7), None)

    golden = []
    for name, ok in [(n, True) for n in GOLDEN_OK] + [(n, False) for n in GOLDEN_ERR]:
        sub = "golden-decompression/" if ok else "golden-decompression-errors/"
        path = os.path.join(GOLDEN, name)
        r = subprocess.run(["curl", "-s", "-f", "-L", "-o", path, RAW + sub + name])
        if r.returncode != 0:
            print("could not fetch " + sub + name + "; skipped", file=sys.stderr)
            continue
        row = {"file": "golden/" + name}
        d = subprocess.run([ZSTD, "-q", "-d", "-c", path], capture_output=True)
        if ok:
            assert d.returncode == 0, name
            row["len"] = len(d.stdout)
            row["sha256"] = hashlib.sha256(d.stdout).hexdigest()
        else:
            assert d.returncode != 0, name
            row["fail"] = True
        golden.append(row)

    version = subprocess.run([ZSTD, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    with open(os.path.join(OUT, "cases.json"), "w") as f:
        json.dump({"zstd": version, "cases": cases, "golden": golden}, f, indent=1)
        f.write("\n")
    total = sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(OUT) for n in ns)
    print(f"{len(cases)} cases, {len(golden)} golden files, {total} bytes in tests/zstd")


if __name__ == "__main__":
    main()
