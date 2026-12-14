#!/usr/bin/env python3
"""Receive native iDroid panel output in the guest's isolated network namespace.

Read only: no input packets, no credentials. The images are genuine scanout,
not evidence that any particular Settings screen is visible.
"""
import hashlib
import json
import socket
import struct
import sys
import time
import zlib
from pathlib import Path

FRAME = 0x42464449
POWER = 0x57504449
SENSOR = 0x52534449
MAX_SIDE = 4096


def read_exact(sock, count):
    data = bytearray()
    while len(data) < count:
        part = sock.recv(min(count - len(data), 1024 * 1024))
        if not part:
            raise EOFError("panel closed")
        data.extend(part)
    return data


def record(sock):
    magic, a, b, seq = struct.unpack("<4I", read_exact(sock, 16))
    if magic in (POWER, SENSOR):
        return None
    if magic != FRAME or not (1 <= a <= MAX_SIDE and 1 <= b <= MAX_SIDE):
        raise ValueError(f"invalid panel header {magic:#x} {a}x{b}")
    return a, b, seq, read_exact(sock, a*b*4)


def png(w, h, rgba):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))
    scanlines = b"".join(b"\0"+rgba[y*w*4:(y+1)*w*4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B",w,h,8,6,0,0,0))
            + chunk(b"IDAT", zlib.compress(scanlines, 1)) + chunk(b"IEND", b""))


def capture(directory, seconds=420):
    directory.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + seconds
    count, seen = 0, set()
    last_save = 0.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", 27042), timeout=1) as sock:
                print("panel-connected", flush=True)
                sock.settimeout(10)
                while time.monotonic() < deadline:
                    item = record(sock)
                    if item is None:
                        continue
                    w,h,seq,pixels = item
                    digest = hashlib.sha256(pixels).hexdigest()
                    count += 1
                    seen.add(digest)
                    now = time.monotonic()
                    if count == 1 or now - last_save >= 5:
                        image = png(w,h,pixels)
                        if count == 1:
                            (directory/"first.png").write_bytes(image)
                        part = directory/"last.part"
                        part.write_bytes(image)
                        part.replace(directory/"last.png")
                        report = {"frames": count, "distinct_frames": len(seen), "width":w,
                                  "height":h,"sequence":seq,"rgba_sha256":digest}
                        part = directory/"panel.part"
                        part.write_text(json.dumps(report))
                        part.replace(directory/"panel.json")
                        last_save = now
        except (OSError, EOFError) as exc:
            print("panel-connection:", type(exc).__name__, flush=True)
            time.sleep(1)
    return count


if __name__ == "__main__":
    capture(Path(sys.argv[1]))
