"""Compare two folders of screenshots taken by tools/capture.py.

For each PNG present in both folders, reports the share of pixels that differ and the
bounding box of the differences, and writes a diff image (changed pixels in magenta
over a faded copy of the "after" image). Standard library only.

Usage:
    python -m tools.compare <before_dir> <after_dir> <diff_dir> [--threshold 24]

``--threshold`` is the largest per-channel difference still counted as the same
(anti-aliasing noise).
"""

import argparse
import os
import struct
import sys
import zlib


def read_png(path):
    """Decode an 8-bit RGB or RGBA, non-interlaced PNG into (width, height, rows of RGB tuples)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG")
    pos, idat, width = 8, b"", None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or colour not in (2, 6) or interlace:
                raise ValueError(f"{path}: unsupported PNG format")
            bpp = 3 if colour == 2 else 4
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(idat)
    stride = width * bpp
    rows, prev = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        ftype = raw[start]
        line = bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ftype == 1:
                line[i] = (line[i] + a) & 0xFF
            elif ftype == 2:
                line[i] = (line[i] + b) & 0xFF
            elif ftype == 3:
                line[i] = (line[i] + (a + b) // 2) & 0xFF
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        rows.append(bytes(line) if bpp == 3 else bytes(v for i, v in enumerate(line) if i % 4 != 3))
        prev = line
    return width, height, rows


def write_png(path, width, height, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 6)))
        f.write(chunk(b"IEND", b""))


def compare(before, after, diff_path, threshold):
    w1, h1, a = read_png(before)
    w2, h2, b = read_png(after)
    if (w1, h1) != (w2, h2):
        return None, f"size differs: {w1}x{h1} vs {w2}x{h2}"
    changed, box = 0, [w1, h1, -1, -1]
    out = []
    for y in range(h1):
        ra, rb = a[y], b[y]
        line = bytearray()
        for x in range(w1):
            i = x * 3
            same = all(abs(ra[i + k] - rb[i + k]) <= threshold for k in range(3))
            if same:
                line += bytes(200 + v // 5 for v in rb[i:i + 3])
            else:
                changed += 1
                line += b"\xff\x00\xff"
                box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
        out.append(bytes(line))
    write_png(diff_path, w1, h1, out)
    share = changed / (w1 * h1)
    where = "none" if changed == 0 else f"x {box[0]}-{box[2]}, y {box[1]}-{box[3]}"
    return share, where


def main():
    parser = argparse.ArgumentParser(description="Compare two folders of screenshots.")
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("diff_dir")
    parser.add_argument("--threshold", type=int, default=24)
    args = parser.parse_args()
    os.makedirs(args.diff_dir, exist_ok=True)
    names = sorted(set(os.listdir(args.before)) & set(os.listdir(args.after)))
    names = [n for n in names if n.endswith(".png")]
    if not names:
        sys.exit("no screenshots in common")
    for name in names:
        share, where = compare(os.path.join(args.before, name), os.path.join(args.after, name),
                               os.path.join(args.diff_dir, name), args.threshold)
        if share is None:
            print(f"{name}: {where}")
        else:
            print(f"{name}: {share * 100:6.3f}% changed; {where}")


if __name__ == "__main__":
    main()
