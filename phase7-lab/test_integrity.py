#!/usr/bin/env python3
"""Test real previously built Mach-O fixtures, with no account secrets."""
import random
import struct
import sys
from pathlib import Path
from verify_integrity import InvalidSignature, signature_range, verify, verify_file


def reject(data):
    try:
        verify(data)
    except InvalidSignature:
        return
    raise AssertionError("modified fixture accepted")


def test_file(path):
    original = path.read_bytes()
    result = verify_file(path)
    assert result["integrity"] == "matched" and result["authorization"] == "not-established"
    assert result["cms_verified"] is False
    assert any({5, 7}.issubset(x["checked_embedded_slots"]) for x in result["directories"].values())
    offset, _ = signature_range(original)
    count = struct.unpack_from(">I", original, offset+8)[0]
    blobs = {}
    for i in range(count):
        slot, off = struct.unpack_from(">II", original, offset+12+i*8)
        blobs[slot] = offset+off
    rng = random.Random(37)
    # Corrupt actual code bytes, not unused signature padding.
    for pos in rng.sample(range(32, offset), 256):
        copy = bytearray(original)
        copy[pos] ^= 0x80
        reject(copy)
    for slot in (5, 7):
        off = blobs[slot]
        length = struct.unpack_from(">I", original, off+4)[0]
        for pos in rng.sample(range(off+8, off+length), 64):
            copy = bytearray(original)
            copy[pos] ^= 1
            reject(copy)
    # Malformed indices and lengths must never read out of bounds.
    for off in (offset+4, offset+8, offset+16, blobs[0]+4, blobs[0]+16, blobs[0]+20, blobs[0]+24, blobs[0]+28):
        for val in (0xFFFFFFFF, 0x80000000):
            copy = bytearray(original)
            struct.pack_into(">I", copy, off, val)
            reject(copy)
    for end in (0, 4, 31, 32, offset, offset+10, len(original)-1):
        reject(original[:end])
    print(f"PASS {path.name}: actual code/entitlement integrity; 407 rejected mutations/truncations; trust not established")


if __name__ == "__main__":
    assert len(sys.argv) > 1, "supply real signed Mach-O fixtures"
    for name in sys.argv[1:]:
        test_file(Path(name))
