#!/usr/bin/env python3
"""Writes the JPEG fixtures that tests/test_jpeg.fls reads: each image as a .jpg
from libjpeg-turbo's encoder (through Pillow), and next to it a .png of
libjpeg-turbo's own decode of that .jpg - the pixels Jpeg.fls must reproduce.

    pip install Pillow
    python3 tests/make_jpeg_fixtures.py        # rewrites tests/jpeg

The images are synthetic and seeded, so a rerun writes the same files: colour
gradients, a hard-edged disc (ringing and chroma edges) and noise (many
nonzero coefficients). Their sizes are odd and not multiples of 8 or 16, so
partial blocks and partial MCUs are always present.

tests/jpeg/expected.txt holds one line per image:
    name|width|height|components|progressive|orientation
"""
import io
import os

from PIL import Image, features

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "jpeg")


def rng(seed):
    x = seed & 0xFFFFFFFF or 1
    while True:
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        yield x


def picture(w, h, seed=7):
    r = rng(seed)
    img = Image.new("RGB", (w, h))
    px = img.load()
    cx, cy, rad = w * 0.6, h * 0.45, min(w, h) * 0.3
    for y in range(h):
        for x in range(w):
            noise = next(r) % 48
            red = (x * 255 // max(1, w - 1) + noise) % 256
            green = (y * 255 // max(1, h - 1) + noise // 2) % 256
            blue = (255 - (x + y) * 255 // max(1, w + h - 2) + noise // 3) % 256
            if (x - cx) ** 2 + (y - cy) ** 2 < rad * rad:
                red, green, blue = 250, 40, 30
            px[x, y] = (red, green, blue)
    return img


def exif_orientation(value):
    ex = Image.Exif()
    ex[0x0112] = value
    return ex.tobytes()


def main():
    os.makedirs(HERE, exist_ok=True)
    big = [255] * 64
    big[0] = 2000                      # a DC step over 255 forces a 16-bit DQT
    cases = [
        # name, mode, size, save options
        ("q90_444", "RGB", (45, 31), dict(quality=90, subsampling=0)),
        ("q75_422", "RGB", (45, 31), dict(quality=75, subsampling=1)),
        ("q75_420", "RGB", (45, 31), dict(quality=75, subsampling=2)),
        ("q100_444", "RGB", (37, 23), dict(quality=100, subsampling=0)),
        ("q5_420", "RGB", (45, 31), dict(quality=5, subsampling=2)),
        ("gray", "L", (45, 31), dict(quality=85)),
        ("progressive_420", "RGB", (45, 31), dict(quality=80, subsampling=2, progressive=True)),
        ("progressive_444_opt", "RGB", (37, 23), dict(quality=92, subsampling=0, progressive=True, optimize=True)),
        ("progressive_gray", "L", (33, 17), dict(quality=70, progressive=True)),
        ("restart_420", "RGB", (45, 31), dict(quality=80, subsampling=2, restart_marker_blocks=3)),
        ("restart_progressive", "RGB", (45, 31), dict(quality=80, subsampling=2, progressive=True, restart_marker_rows=1)),
        ("optimized_422", "RGB", (45, 31), dict(quality=60, subsampling=1, optimize=True)),
        ("cmyk", "CMYK", (29, 19), dict(quality=90)),
        ("qtable16", "RGB", (24, 16), dict(qtables=[big, big], subsampling=0)),
        ("tiny_420", "RGB", (3, 3), dict(quality=90, subsampling=2)),
        ("one_pixel", "RGB", (1, 1), dict(quality=90, subsampling=2)),
        ("wide_420", "RGB", (130, 9), dict(quality=85, subsampling=2)),
        ("exif_rotated", "RGB", (21, 13), dict(quality=85, exif=exif_orientation(6))),
    ]
    lines = []
    for name, mode, size, opts in cases:
        src = picture(*size)
        if mode == "L":
            src = src.convert("L")
        elif mode == "CMYK":
            src = src.convert("CMYK")
        buf = io.BytesIO()
        src.save(buf, "JPEG", **opts)
        data = buf.getvalue()
        with open(os.path.join(HERE, name + ".jpg"), "wb") as f:
            f.write(data)
        dec = Image.open(io.BytesIO(data))
        dec.load()
        comps = len(dec.getbands())
        ref = dec if dec.mode in ("RGB", "L") else dec.convert("RGB")
        ref.save(os.path.join(HERE, name + ".png"))
        orient = dec.getexif().get(0x0112, 1)
        lines.append("%s|%d|%d|%d|%d|%d" % (name, size[0], size[1], comps,
                                           1 if dec.info.get("progressive") else 0, orient))
    with open(os.path.join(HERE, "expected.txt"), "w") as f:
        f.write("# written by make_jpeg_fixtures.py with libjpeg-turbo %s\n" % features.version("libjpeg_turbo"))
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
