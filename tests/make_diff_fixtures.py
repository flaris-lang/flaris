#!/usr/bin/env python3
"""Writes tests/diff/cases.json for tests/test_diff.fls, with the Python 3 standard library only.

Per case: the two texts `a` and `b`, the minimal line edit cost (deletions + insertions) from an O(N*M) LCS
dynamic program - independent of Myers - and `diff`, the output of the system `diff -u --label a --label b`
("" when the texts are equal). The cases are seeded: hand-made edge cases (empty files, missing final
newline, CRLF, the hunk-merge boundary) and random line edits, moves and duplications over small
vocabularies, so lines repeat.

It then checks that the system patch(1) accepts what Diff.Unified writes: it runs $FLARISVM on a small
Flaris driver that writes Diff.Unified(a, b) for every case, applies each with `patch`, and fails loudly
unless every result is b byte for byte.

    FLARISVM=/path/to/flarisvm python3 tests/make_diff_fixtures.py
"""
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "diff", "cases.json")


def lines(text):
    """Lines with their terminator; an unterminated last line differs from the same line with "\\n"."""
    parts = text.split("\n")
    last = parts.pop()
    out = [p + "\n" for p in parts]
    if last:
        out.append(last)
    return out


def cost(a, b):
    x, y = lines(a), lines(b)
    prev = [0] * (len(y) + 1)
    for i in range(len(x)):
        cur = [0] * (len(y) + 1)
        for j in range(len(y)):
            cur[j + 1] = prev[j] + 1 if x[i] == y[j] else max(prev[j + 1], cur[j])
        prev = cur
    return len(x) + len(y) - 2 * prev[len(y)]


def system_diff(tmp, a, b):
    pa, pb = os.path.join(tmp, "a.txt"), os.path.join(tmp, "b.txt")
    with open(pa, "wb") as f:
        f.write(a.encode())
    with open(pb, "wb") as f:
        f.write(b.encode())
    r = subprocess.run(["diff", "-u", "--label", "a", "--label", "b", pa, pb], capture_output=True)
    if r.returncode not in (0, 1):
        sys.exit("diff failed: " + r.stderr.decode())
    return r.stdout.decode()


def text(ls, eol=True, crlf=False):
    nl = "\r\n" if crlf else "\n"
    s = nl.join(ls)
    return s + nl if ls and eol else s


def fixed():
    nums = [str(i) for i in range(1, 21)]
    gap6 = nums[:3] + ["x"] + nums[4:10] + ["y"] + nums[11:]
    gap7 = nums[:3] + ["x"] + nums[4:11] + ["y"] + nums[12:]
    return [
        ("", ""), ("", "a\n"), ("a\n", ""), ("a\n", "a\n"), ("a", "a"), ("a", "a\n"), ("a\n", "a"),
        ("a\nb", "a\nc"), ("a\nb", "a\nb\nc\n"), ("\n", ""), ("\n", "\n\n"), ("", "x"),
        ("a\nb\nc\n", "a\nB\nc\n"), ("a\nb\nc\n", "c\nb\na\n"),
        (text(nums), text(gap6)), (text(nums), text(gap7)),          # contexts touch / one line apart
        (text(nums), text(nums[1:])), (text(nums), text(nums[:-1])), (text(nums), text(nums, eol=False)),
        (text(nums), text(nums[:10] + nums[12:], eol=False)),
        (text(nums, crlf=True), text(nums[:5] + ["new"] + nums[5:], crlf=True)),
        (text(nums, crlf=True), text(nums)),
        (text(["x"] * 10), text(["x"] * 12)), (text(["x", "y"] * 6), text(["y", "x"] * 6)),
        (text(["", "", "a", "", ""]), text(["", "a", "", "", ""])),
        (text(["café", "über", "x"]), text(["cafe", "über", "y"])),
    ]


def edit(r, base, vocab):
    out = list(base)
    for _ in range(r.randint(0, 6)):
        k = r.randint(0, 5)
        p = r.randint(0, len(out))
        if k == 0:
            out[p:p] = [r.choice(vocab) for _ in range(r.randint(1, 3))]
        elif k == 1 and out:
            del out[p:p + r.randint(1, 3)]
        elif k == 2 and out:
            out[p:p + 1] = [r.choice(vocab)]
        elif k == 3 and len(out) > 4:                                  # move a block
            q = r.randint(0, len(out) - 3)
            block = out[q:q + r.randint(1, 3)]
            del out[q:q + len(block)]
            p = r.randint(0, len(out))
            out[p:p] = block
        elif k == 4 and out:                                           # duplicate a block
            q = r.randint(0, len(out) - 1)
            out[p:p] = out[q:q + r.randint(1, 3)]
    return out


def randomized(r, n):
    words = ["alpha", "beta", "gamma", "delta", "", "}", "{", "return x;", "  x = 1;", "end"]
    cases = []
    for _ in range(n):
        vocab = words[:r.randint(2, len(words))] if r.random() < 0.6 else ["l%d" % i for i in range(60)]
        base = [r.choice(vocab) for _ in range(r.randint(0, 30))]
        other = edit(r, base, vocab)
        crlf = r.random() < 0.1
        ea, eb = r.random() < 0.9, r.random() < 0.9
        a, b = text(base, ea, crlf), text(other, eb, crlf)
        if r.random() < 0.5:
            a, b = b, a
        cases.append((a, b))
    return cases


PATCH_DRIVER = """import { Diff } from library("Diff", "1.0");
fn Main(): int {
    let fx = Json.Parse(File.ReadText("%s"));
    iter (i from 0 to len(fx.cases)) {
        let c = fx.cases[i];
        let u = Diff.Unified(c.a, c.b);
        if (u == nil || !File.WriteText("%s/" + str(i) + ".diff", u)) { return 1; }
    }
    return 0;
}
"""


def check_patch(cases, tmp):
    vm = os.environ.get("FLARISVM")
    if not vm:
        print("FLARISVM not set: SKIPPED the patch(1) check of Diff.Unified")
        return
    driver = os.path.join(tmp, "driver.fls")
    with open(driver, "w") as f:
        f.write(PATCH_DRIVER % (OUT, tmp))
    r = subprocess.run([vm, "--libs=" + os.path.join(ROOT, "libs"), driver], capture_output=True)
    if r.returncode != 0:
        sys.exit("driver failed: " + (r.stdout + r.stderr).decode())
    applied = 0
    for i, c in enumerate(cases):
        with open(os.path.join(tmp, "%d.diff" % i), "rb") as f:
            u = f.read()
        if c["a"] == c["b"]:
            if u:
                sys.exit("case %d: equal texts but Diff.Unified is not empty" % i)
            continue
        orig, out = os.path.join(tmp, "orig.txt"), os.path.join(tmp, "out.txt")
        with open(orig, "wb") as f:
            f.write(c["a"].encode())
        if os.path.exists(out):
            os.remove(out)
        p = subprocess.run(["patch", "-s", "-f", "-u", "-o", out, orig, os.path.join(tmp, "%d.diff" % i)],
                           capture_output=True)
        got = open(out, "rb").read() if os.path.exists(out) else None
        if p.returncode != 0 or got != c["b"].encode():
            sys.exit("case %d: patch(1) does not reproduce b from Diff.Unified:\n%s\n%s"
                     % (i, u.decode(), (p.stdout + p.stderr).decode()))
        applied += 1
    print("patch(1) applied Diff.Unified for %d cases, every result == b" % applied)


def main():
    r = random.Random(20261211)
    pairs = fixed() + randomized(r, 260)
    with tempfile.TemporaryDirectory(prefix="diff_fixtures_") as tmp:
        cases = [{"a": a, "b": b, "cost": cost(a, b), "diff": system_diff(tmp, a, b)} for a, b in pairs]
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        version = subprocess.run(["diff", "--version"], capture_output=True).stdout.decode().splitlines()[0]
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump({"diff": version, "cases": cases}, f, ensure_ascii=False, indent=0)
            f.write("\n")
        print("wrote %s: %d cases, %d bytes (%s)" % (OUT, len(cases), os.path.getsize(OUT), version))
        check_patch(cases, tmp)


if __name__ == "__main__":
    main()
