#!/usr/bin/env python3
"""Generate deterministic PNG images for image_decode benchmark.

--size test  → 20 images, ~17MB  (CI)
--size ref   → 100 images at 1080p-4K, ~500MB  (production)
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

SEED = 42


def make_png(width, height, rng):
    """Create a valid PNG file with deterministic pixel data."""
    def chunk(chunk_type, data):
        c = chunk_type + data
        crc = zlib.crc32(c) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + c + struct.pack(">I", crc)

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend([rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)])

    compressed = zlib.compress(bytes(raw), 6)
    idat = chunk(b"IDAT", compressed)
    iend = chunk(b"IEND", b"")
    return sig + ihdr + idat + iend


TEST_SIZES = [
    (128, 128), (256, 256), (512, 128), (640, 480), (800, 600),
    (1024, 768), (512, 384), (800, 256), (256, 600), (1024, 128),
    (128, 480), (512, 600), (128, 600), (256, 256), (800, 384),
    (800, 600), (512, 768), (800, 128), (640, 128), (1024, 256),
]

REF_SIZES = [
    (1920, 1080), (2560, 1440), (3840, 2160), (1920, 1200), (2560, 1600),
    (1680, 1050), (1920, 1080), (2560, 1440), (3840, 2160), (1920, 1080),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "images"
    out_dir = base / args.size
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.size == "test":
        sizes = TEST_SIZES
    else:
        sizes = []
        for i in range(100):
            w, h = rng.choice(REF_SIZES)
            w += rng.randint(-100, 100)
            h += rng.randint(-100, 100)
            w = max(640, w)
            h = max(480, h)
            sizes.append((w, h))

    total_bytes = 0
    for i, (w, h) in enumerate(sizes):
        png_data = make_png(w, h, rng)
        out_path = out_dir / f"img_{i:03d}_{w}x{h}.png"
        out_path.write_bytes(png_data)
        total_bytes += len(png_data)
        if (i + 1) % 10 == 0 or i == len(sizes) - 1:
            print(f"  {i+1}/{len(sizes)} images ({total_bytes / (1024*1024):.1f} MB)", file=sys.stderr)

    print(f"Wrote {len(sizes)} images to {out_dir} ({total_bytes / (1024*1024):.1f} MB total)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
