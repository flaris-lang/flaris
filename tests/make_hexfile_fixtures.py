#!/usr/bin/env python3
"""make_hexfile_fixtures.py - writes tests/hexfile/ for tests/test_hexfile.fls.

Seeded images are placed and encoded by llvm-objcopy: one-segment images with
`-I binary --change-section-address .data=<addr>`, multi-segment ones from a plain
Intel HEX this script writes (one record per chunk), read with `-I ihex`; each is
written by objcopy as Intel HEX (.hex) and S-record (.srec). cases.json holds every
fixture's expected segments as [address, length, SHA-256 of the bytes], its start
and its S0 header (hex). Edge files (02/03 records, a 02 record that wraps, lower
case, LF and blank lines, records in reverse order, S0/S5/S6, S2/S8, S3/S7) and one
corrupt file per nil rule are built here from the record grammar.

Encoder oracle (reported, not needed by the Flaris test): flarisvm parses every
objcopy file and writes it back with HexFile.ToIntelHex / ToSrec, and the output is
compared with objcopy's own byte for byte (after objcopy's CRLF -> LF; minus our S5
count record; the documented 02-vs-04 difference reported); objcopy then reads
every ToIntelHex output back (-O srec must equal its own .srec, -O binary must
equal the seeded bytes).

Run from the repo root: python3 tests/make_hexfile_fixtures.py
Env: LLVM_OBJCOPY (default /opt/homebrew/opt/llvm/bin/llvm-objcopy),
     FLARISVM (default ../flaris-lang/flarisvm when present, else flarisvm).
"""
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "hexfile")
OC = os.environ.get("LLVM_OBJCOPY", "/opt/homebrew/opt/llvm/bin/llvm-objcopy")
_sib = os.path.join(os.path.dirname(ROOT), "flaris-lang", "flarisvm")
VM = os.environ.get("FLARISVM") or (_sib if os.path.exists(_sib) else "flarisvm")

rng = random.Random(20261211)


def ihex_rec(t, a, data):
    b = bytes([len(data), (a >> 8) & 255, a & 255, t]) + bytes(data)
    return ":" + (b + bytes([(-sum(b)) & 255])).hex().upper() + "\n"


def srec_rec(t, aw, a, data):
    b = bytes([aw + len(data) + 1]) + a.to_bytes(aw, "big") + bytes(data)
    return "S%d" % t + (b + bytes([(sum(b) & 255) ^ 255])).hex().upper() + "\n"


def plain_ihex(segs, entry):
    """A naive Intel HEX for objcopy to read: 04 before every record, <= 32 bytes, no 64K crossing."""
    s = ""
    for a, d in segs:
        off = 0
        while off < len(d):
            addr = a + off
            k = min(32, len(d) - off, 0x10000 - (addr & 0xFFFF))
            s += ihex_rec(4, 0, [addr >> 24, (addr >> 16) & 255])
            s += ihex_rec(0, addr & 0xFFFF, d[off:off + k])
            off += k
    if entry:
        s += ihex_rec(5, 0, entry.to_bytes(4, "big"))
    return s + ihex_rec(1, 0, [])


def segs_json(segs):
    return [[a, len(d), hashlib.sha256(bytes(d)).hexdigest()] for a, d in segs]


def run(args, **kw):
    return subprocess.run(args, check=True, capture_output=True, **kw)


def path(name):
    return os.path.join(OUT, name)


def write(name, text):
    with open(path(name), "w", newline="") as f:
        f.write(text)


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith((".hex", ".srec", ".json")):
            os.remove(path(f))

    def data(n):
        return rng.randbytes(n)

    # (name, segments, entry); one segment -> objcopy -I binary, more -> -I ihex
    seeded = [
        ("empty", [], None),
        ("one", [(0, data(1))], None),
        ("b15", [(0, data(15))], None),
        ("b16", [(0, data(16))], None),
        ("b17", [(0x40, data(17))], None),
        ("x10000", [(0xFFD0, data(100))], None),
        ("x1000000", [(0xFFFFD0, data(100))], None),
        ("stm32", [(0x08000000, data(2000))], 0x08000135),
        ("entry03", [(0x100, data(50))], 0x1234),
        ("below1m", [(0xFFF80, data(300))], 0xFFFFF),
        ("top", [(0xFFFFFFFF - 39, data(40))], None),
        ("two", [(0x0, data(40)), (0x200, data(33))], None),
        ("three", [(0x08000000, data(70)), (0x0800FFF6, data(30)), (0x20000000, data(17))], 0x08000101),
    ]
    cases = []
    with tempfile.TemporaryDirectory(prefix="hexfile_") as tmp:
        build(seeded, cases, data, tmp)


def build(seeded, cases, data, tmp):
    for name, segs, entry in seeded:
        if len(segs) <= 1:
            src = os.path.join(tmp, name + ".bin")
            with open(src, "wb") as f:
                f.write(segs[0][1] if segs else b"")
            base = ["-I", "binary"]
            if segs:
                base += ["--change-section-address", ".data=0x%x" % segs[0][0]]
        else:
            src = os.path.join(tmp, name + ".in.hex")
            with open(src, "w") as f:
                f.write(plain_ihex(segs, entry))
            base = ["-I", "ihex"]
        if entry is not None:
            base += ["--set-start=0x%x" % entry]
        for ext, fmt in ((".hex", "ihex"), (".srec", "srec")):
            run([OC] + base + ["-O", fmt, src, name + ext], cwd=OUT)   # S0 holds this name
        cases.append({"file": name + ".hex", "segments": segs_json(segs), "start": entry or None, "header": None})
        cases.append({"file": name + ".srec", "segments": segs_json(segs), "start": entry or 0,
                      "header": (name + ".srec").encode().hex()})

    # ---- edge files ------------------------------------------------------
    def edge(name, text, segs, start=None, header=None):
        write(name, text)
        cases.append({"file": name, "segments": segs_json(segs), "start": start,
                      "header": header.hex() if header is not None else None})

    d1, d2 = data(20), data(5)
    edge("e_seg02.hex",
         ihex_rec(2, 0, [0x10, 0x00]) + ihex_rec(0, 0x0010, d1) + ihex_rec(2, 0, [0x20, 0x00]) +
         ihex_rec(0, 0, d2) + ihex_rec(3, 0, [0x12, 0x34, 0x00, 0x10]) + ihex_rec(1, 0, []),
         [(0x10010, d1), (0x20000, d2)], start=0x12340 + 0x10)
    w = data(16)   # under a 02 base the offset wraps inside the 64 KiB segment (spec rev A)
    edge("e_wrap02.hex", ihex_rec(2, 0, [0x10, 0x00]) + ihex_rec(0, 0xFFF8, w) + ihex_rec(1, 0, []),
         [(0x10000, w[8:]), (0x1FFF8, w[:8])])
    three = [s for n, s, e in seeded if n == "three"][0]
    with open(path("three.hex"), newline="") as f:
        three_hex = f.read()
    with open(path("three.srec"), newline="") as f:
        three_srec = f.read()
    edge("e_lower.hex", three_hex.lower(), three, start=0x08000101)
    lf = three_hex.replace("\r\n", "\n")
    edge("e_lf_blank.hex", "\n\r\n" + lf.replace("\n", "\n\n", 2).rstrip("\n"), three, start=0x08000101)
    edge("e_lower.srec", "\r\n".join("S" + ln[1:].lower() for ln in three_srec.split("\r\n") if ln) + "\r\n",
         three, start=0x08000101, header=b"three.srec")
    edge("e_lf_blank.srec", "\n" + three_srec.replace("\r\n", "\n").replace("\n", "\n\r\n", 3), three,
         start=0x08000101, header=b"three.srec")
    r = data(100)
    recs = [ihex_rec(0, 0x300 + o, r[o:o + 16]) for o in range(0, 100, 16)]
    edge("e_reverse.hex", "".join(reversed(recs)) + ihex_rec(1, 0, []), [(0x300, r)])
    srecs = [srec_rec(1, 2, 0x300 + o, r[o:o + 16]) for o in range(0, 100, 16)]
    edge("e_reverse.srec", "".join(reversed(srecs)) + srec_rec(9, 2, 0, []), [(0x300, r)], start=0)
    hdr = b"HDR\x00\x01v1.2"
    s1 = data(40)
    edge("e_s5.srec", srec_rec(0, 2, 0, hdr) + "".join(srec_rec(1, 2, 0x1000 + o, s1[o:o + 16]) for o in range(0, 40, 16)) +
         srec_rec(5, 2, 3, []) + srec_rec(9, 2, 0x1004, []), [(0x1000, s1)], start=0x1004, header=hdr)
    s2 = data(48)
    edge("e_s6_s8.srec", srec_rec(0, 2, 0, b"") + "".join(srec_rec(2, 3, 0xABCDE0 + o, s2[o:o + 16]) for o in range(0, 48, 16)) +
         srec_rec(6, 3, 3, []) + srec_rec(8, 3, 0xABCDEF, []), [(0xABCDE0, s2)], start=0xABCDEF, header=b"")
    s3 = data(20)
    edge("e_mixed.srec", srec_rec(1, 2, 0x10, s3[:10]) + srec_rec(3, 4, 0x1A, s3[10:]) + srec_rec(1, 2, 0x40, b"") +
         srec_rec(5, 2, 3, []) + srec_rec(7, 4, 0xDEADBEEF, []), [(0x10, s3)], start=0xDEADBEEF)

    # ---- corrupt files: each must parse to nil ---------------------------
    bad = []

    def corrupt(name, text):
        write(name, text)
        bad.append(name)

    eof = ihex_rec(1, 0, [])
    rec16 = ihex_rec(0, 0x100, data(16))
    good = ihex_rec(4, 0, [0, 0]) + rec16
    corrupt("bad_cksum.hex", good + rec16[:-3] + ("%02X" % ((int(rec16[-3:-1], 16) + 1) & 255)) + "\n" + eof)

    def relen(rec, ll):   # same bytes, another length field, checksum consistent with what is there
        b = bytes.fromhex(rec[1:-3])
        b = bytes([ll]) + b[1:]
        return ":" + (b + bytes([(-sum(b)) & 255])).hex().upper() + "\n"
    corrupt("bad_len_long.hex", ihex_rec(0, 0, data(4)) + relen(ihex_rec(0, 0x100, data(16)), 0x11) + eof)
    corrupt("bad_len_short.hex", relen(ihex_rec(0, 0x100, data(16)), 0x0F) + eof)
    corrupt("bad_char.hex", rec16[:12] + "G" + rec16[13:] + eof)
    corrupt("bad_space.hex", rec16[:-1] + " \n" + eof)
    corrupt("bad_lead_space.hex", " " + rec16 + eof)
    corrupt("bad_type06.hex", rec16 + ihex_rec(6, 0, [0, 0]) + eof)
    corrupt("bad_after_eof.hex", rec16 + eof + ihex_rec(0, 0x200, data(4)))
    corrupt("bad_two_eof.hex", rec16 + eof + eof)
    corrupt("bad_no_eof.hex", rec16)
    corrupt("bad_only_blank.hex", "\r\n\n")
    same = data(1)
    corrupt("bad_overlap_same.hex", ihex_rec(0, 0x10, same) + ihex_rec(0, 0x10, same) + eof)
    corrupt("bad_overlap.hex", ihex_rec(0, 0x10, data(16)) + ihex_rec(0, 0x08, data(16)) + eof)
    corrupt("bad_overlap_04.hex", ihex_rec(0, 0x10, data(4)) + ihex_rec(4, 0, [0, 0]) + ihex_rec(0, 0x12, data(4)) + eof)
    corrupt("bad_past_top.hex", ihex_rec(4, 0, [0xFF, 0xFF]) + ihex_rec(0, 0xFFF8, data(9)) + eof)
    corrupt("bad_eof_len.hex", rec16 + ihex_rec(1, 0, [0]))
    corrupt("bad_02_len.hex", ihex_rec(2, 0, [0x10, 0, 0]) + rec16 + eof)
    corrupt("bad_04_len.hex", ihex_rec(4, 0, [0x10]) + rec16 + eof)
    corrupt("bad_03_len.hex", rec16 + ihex_rec(3, 0, [0, 0, 1]) + eof)
    corrupt("bad_05_len.hex", rec16 + ihex_rec(5, 0, [0, 0, 1, 0, 0]) + eof)
    corrupt("bad_prefix.hex", "#" + rec16[1:] + eof)
    corrupt("bad_mixed.hex", rec16 + srec_rec(1, 2, 0x200, data(4)) + eof)
    corrupt("bad_short_line.hex", rec16 + ":000000\n" + eof)

    s9 = srec_rec(9, 2, 0, [])
    sr = srec_rec(1, 2, 0x100, data(16))
    corrupt("bad_cksum.srec", sr[:-3] + ("%02X" % ((int(sr[-3:-1], 16) + 1) & 255)) + "\n" + s9)

    def srelen(rec, ll):
        b = bytes.fromhex(rec[2:-3])
        b = bytes([ll]) + b[1:]
        return rec[:2] + (b + bytes([(sum(b) & 255) ^ 255])).hex().upper() + "\n"
    corrupt("bad_len_long.srec", srelen(srec_rec(1, 2, 0x100, data(16)), 0x14) + s9)
    corrupt("bad_len_short.srec", srelen(srec_rec(1, 2, 0x100, data(16)), 0x12) + s9)
    corrupt("bad_s1_no_addr.srec", "S1" + (bytes([2, 0]) + bytes([253])).hex().upper() + "\n" + s9)
    corrupt("bad_char.srec", sr[:10] + "x" + sr[11:] + s9)
    corrupt("bad_s4.srec", sr + srec_rec(4, 2, 0, data(2)) + s9)
    corrupt("bad_lower_s.srec", "s" + sr[1:] + s9)
    corrupt("bad_after_end.srec", sr + s9 + srec_rec(1, 2, 0x200, data(4)))
    corrupt("bad_no_end.srec", srec_rec(0, 2, 0, b"x") + sr + srec_rec(5, 2, 1, []))
    corrupt("bad_overlap_same.srec", srec_rec(1, 2, 0x10, same) + srec_rec(1, 2, 0x10, same) + s9)
    corrupt("bad_overlap.srec", srec_rec(3, 4, 0x1000, data(16)) + srec_rec(2, 3, 0x100F, data(2)) + s9)
    corrupt("bad_past_top.srec", srec_rec(3, 4, 0xFFFFFFF8, data(9)) + srec_rec(7, 4, 0, []))
    corrupt("bad_count.srec", sr + srec_rec(5, 2, 2, []) + s9)
    corrupt("bad_count6.srec", sr + srec_rec(6, 3, 0, []) + s9)
    corrupt("bad_s9_data.srec", sr + srec_rec(9, 2, 0, [1]))
    corrupt("bad_s5_data.srec", sr + srec_rec(5, 2, 1, [0]) + s9)

    with open(path("cases.json"), "w") as f:
        json.dump({"cases": cases, "bad": bad}, f, indent=0)
        f.write("\n")
    size = sum(os.path.getsize(path(f)) for f in os.listdir(OUT))
    print("wrote %d cases, %d corrupt files, %d bytes in tests/hexfile" % (len(cases), len(bad), size))

    oracle([n for n, s, e in seeded], {n: s for n, s, e in seeded}, tmp)


ORACLE_FLS = r'''
import { HexFile } from library("HexFile", "1.0");
fn Main(): int {
    let dir = "%s/";
    foreach (nm in String.Split(String.Trim(File.ReadText(dir + "names.txt")), "\n")) {
        let h = HexFile.Parse(File.ReadText("tests/hexfile/" + nm + ".hex"));
        let s = HexFile.Parse(File.ReadText("tests/hexfile/" + nm + ".srec"));
        var ho = "NIL";
        var so = "NIL";
        if (h != nil) { ho = HexFile.ToIntelHex(h); }
        if (s != nil) { so = HexFile.ToSrec(s); }
        File.WriteText(dir + nm + ".hex", ho);
        File.WriteText(dir + nm + ".srec.ours", so);
    }
    return 0;
}
'''


def oracle(names, segs_by_name, tmp):
    with open(os.path.join(tmp, "names.txt"), "w") as f:
        f.write("\n".join(names) + "\n")
    prog = os.path.join(tmp, "oracle.fls")
    with open(prog, "w") as f:
        f.write(ORACLE_FLS % tmp)
    try:
        run([VM, "--libs=./libs", prog], cwd=ROOT)
    except (OSError, subprocess.CalledProcessError) as e:
        print("oracle: could not run %s: %s" % (VM, e))
        return
    fails = 0
    for nm in names:
        ours_hex = open(os.path.join(tmp, nm + ".hex"), newline="").read()
        ours_srec = open(os.path.join(tmp, nm + ".srec.ours"), newline="").read()
        oc_hex = open(path(nm + ".hex"), newline="").read().replace("\r\n", "\n")
        oc_srec = open(path(nm + ".srec"), newline="").read().replace("\r\n", "\n")
        notes = []
        if ours_hex == oc_hex:
            notes.append("ihex identical")
        elif ":02000002" in oc_hex:
            notes.append("ihex differs (documented: objcopy 02 records below 1 MiB)")
        else:
            notes.append("IHEX DIFFERS")
            fails += 1
        srec_cmp = "".join(ln + "\n" for ln in ours_srec.split("\n") if ln and ln[:2] not in ("S5", "S6"))
        if srec_cmp == oc_srec:
            notes.append("srec identical but S5")
        else:
            notes.append("SREC DIFFERS")
            fails += 1
        # objcopy reads our Intel HEX back: same S-record as from its own file, same bytes
        # (it refuses an image with no data: "no sections")
        back = os.path.join(tmp, "rt")
        os.makedirs(back, exist_ok=True)
        segs = segs_by_name[nm]
        own = subprocess.run([OC, "-I", "ihex", "-O", "srec", path(nm + ".hex"), "own.srec"], cwd=back,
                             capture_output=True, text=True)
        if segs and own.returncode != 0:   # objcopy reads 03 as CS << 16 | IP and refuses it above 0xFFFFF
            notes.append("re-read skipped: objcopy refuses its own .hex (%s)" % own.stderr.strip().split(": ")[-1])
        elif segs:
            run([OC, "-I", "ihex", "-O", "srec", os.path.join(tmp, nm + ".hex"), nm + ".srec"], cwd=back)
            if open(os.path.join(back, nm + ".srec"), "rb").read() == open(path(nm + ".srec"), "rb").read():
                notes.append("objcopy re-read -> same srec")
            else:
                notes.append("OBJCOPY RE-READ DIFFERS")
                fails += 1
        if segs and own.returncode == 0 and segs[-1][0] + len(segs[-1][1]) - segs[0][0] <= 1 << 20:
            run([OC, "-I", "ihex", "-O", "binary", os.path.join(tmp, nm + ".hex"), os.path.join(back, nm + ".bin")])
            lo = segs[0][0]
            flat = bytearray(segs[-1][0] + len(segs[-1][1]) - lo)
            for a, d in segs:
                flat[a - lo:a - lo + len(d)] = d
            if open(os.path.join(back, nm + ".bin"), "rb").read() == bytes(flat):
                notes.append("-O binary bytes equal")
            else:
                notes.append("-O BINARY DIFFERS")
                fails += 1
        print("oracle %-9s %s" % (nm, "; ".join(notes)))
    print("oracle: %d mismatches" % fails)


if __name__ == "__main__":
    sys.exit(main())
