#!/usr/bin/env python3
"""Bounded SHA-256 integrity check for thin arm64 Mach-O test binaries.

This checks bytes against the embedded CodeDirectory, NOT CMS, provisioning,
Apple trust, entitlements authorization, app bundle resources, or DRM. A person
can re-sign a modified ad-hoc binary; matching hashes never establish identity.
"""
import argparse
import hashlib
import hmac
import json
import mmap
import struct
from pathlib import Path

MAX_FILE = 256 * 1024 * 1024
MAX_SIGNATURE = 16 * 1024 * 1024


class InvalidSignature(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidSignature(message)


def u32(data, offset):
    require(0 <= offset <= len(data) - 4, "truncated uint32")
    return struct.unpack_from(">I", data, offset)[0]


def signature_range(data):
    require(32 <= len(data) <= MAX_FILE, "unsupported file size")
    magic, cpu = struct.unpack_from("<II", data)
    require(magic == 0xFEEDFACF and cpu == 0x0100000C, "only thin arm64 Mach-O supported")
    ncmds, size = struct.unpack_from("<II", data, 16)
    require(0 < ncmds <= 4096 and 8*ncmds <= size <= len(data)-32, "invalid command table")
    pos, end = 32, 32+size
    signature = None
    for _ in range(ncmds):
        require(pos + 8 <= end, "truncated load command")
        cmd, length = struct.unpack_from("<II", data, pos)
        require(8 <= length <= end-pos and length % 8 == 0, "invalid load command length")
        if cmd == 0x1D:
            require(signature is None and length == 16, "invalid or duplicate LC_CODE_SIGNATURE")
            off, length_sig = struct.unpack_from("<II", data, pos+8)
            require(end <= off and 12 <= length_sig <= MAX_SIGNATURE and off+length_sig <= len(data), "signature out of file")
            signature = (off, length_sig)
        elif cmd in (0x21, 0x2C):
            require(length >= 20 and struct.unpack_from("<I", data, pos+16)[0] == 0, "encrypted image unsupported")
        pos += length
    require(pos == end and signature is not None, "missing signature or invalid command table")
    return signature


def superblob(data):
    require(len(data) >= 12 and u32(data, 0) == 0xFADE0CC0, "not an embedded signature")
    size, count = u32(data, 4), u32(data, 8)
    require(1 <= count <= 256 and 12+8*count <= size <= len(data), "invalid signature index")
    entries, ranges = {}, []
    for i in range(count):
        slot, offset = u32(data, 12+8*i), u32(data, 16+8*i)
        require(slot not in entries and 12+8*count <= offset <= size-8, "duplicate slot or invalid blob offset")
        length = u32(data, offset+4)
        require(8 <= length <= size-offset, "invalid embedded blob length")
        ranges.append((offset, offset+length))
        entries[slot] = data[offset:offset+length]
    ranges.sort()
    require(all(a[1] <= b[0] for a, b in zip(ranges, ranges[1:])), "overlapping signature blobs")
    require(0 in entries and u32(entries[0], 0) == 0xFADE0C02, "missing primary CodeDirectory")
    return entries


def cd_header_size(version):
    sizes = {0x20001: 44, 0x20100: 48, 0x20200: 52, 0x20300: 64,
             0x20400: 88, 0x20500: 96, 0x20600: 108}
    require(version in sizes, "unsupported CodeDirectory version")
    return sizes[version]


def check_directory(image, limit, cd, entries):
    require(len(cd) >= 44 and u32(cd, 0) == 0xFADE0C02 and u32(cd, 4) == len(cd), "invalid CodeDirectory")
    version, flags, hash_offset, ident, special, pages, code_limit = struct.unpack_from(">7I", cd, 8)
    header = cd_header_size(version)
    require(len(cd) >= header, "truncated CodeDirectory header")
    hash_size, hash_type, _, page_exp = struct.unpack_from("4B", cd, 36)
    require((hash_type, hash_size) in ((2, 32), (3, 20)), "only SHA-256 CodeDirectory supported")
    require(version < 0x20100 or u32(cd, 44) == 0, "scatter CodeDirectory unsupported")
    require(version < 0x20500 or u32(cd, 92) == 0, "pre-encrypted hashes unsupported")
    require(version < 0x20300 or struct.unpack_from(">Q", cd, 56)[0] in (0, code_limit), "64-bit code limit unsupported")
    require(code_limit == limit and limit > 0, "code limit does not cover all pre-signature bytes")
    require(page_exp == 0 or 12 <= page_exp <= 16, "unsupported code page size")
    page_size = code_limit if page_exp == 0 else 1 << page_exp
    require(pages == (code_limit+page_size-1)//page_size, "incorrect code slot count")
    require(special <= 64 and header <= hash_offset-special*hash_size and hash_offset+pages*hash_size <= len(cd), "hash slots out of bounds")
    strings_end = hash_offset-special*hash_size
    require(header <= ident < strings_end and cd.find(b"\0", ident, strings_end) > ident, "invalid identifier")
    if version >= 0x20200 and u32(cd, 48):
        team = u32(cd, 48)
        require(header <= team < strings_end and cd.find(b"\0", team, strings_end) > team, "invalid team identifier")
    def digest(blob):
        return hashlib.sha256(blob).digest()[:hash_size]
    for i in range(pages):
        expected = cd[hash_offset+i*hash_size:hash_offset+(i+1)*hash_size]
        require(hmac.compare_digest(digest(image[i*page_size:min((i+1)*page_size, code_limit)]), expected), f"code page {i} hash mismatch")
    checked = []
    for slot, magic in ((2, 0xFADE0C01), (5, 0xFADE7171), (7, 0xFADE7172)):
        blob = entries.get(slot)
        if slot > special:
            require(blob is None, f"unbound special slot {slot}")
            continue
        expected = cd[hash_offset-slot*hash_size:hash_offset-(slot-1)*hash_size]
        if blob is None:
            require(not any(expected), f"missing embedded slot {slot}")
        else:
            require(u32(blob, 0) == magic and hmac.compare_digest(digest(blob), expected), f"special slot {slot} hash mismatch")
            checked.append(slot)
    return {"code_pages": pages, "checked_embedded_slots": checked, "hash_type": hash_type, "ad_hoc_flag": bool(flags & 2)}


def verify(data):
    offset, size = signature_range(data)
    entries = superblob(data[offset:offset+size])
    checks = {}
    for slot, cd in entries.items():
        if slot == 0 or 0x1000 <= slot < 0x1005:
            require(len(cd) >= 44 and u32(cd, 0) == 0xFADE0C02, "invalid CodeDirectory slot")
            if cd[37] in (2, 3):
                checks[str(slot)] = check_directory(data, offset, cd, entries)
    require(bool(checks), "no supported SHA-256 CodeDirectory")
    return {"integrity": "matched", "authorization": "not-established", "cms_verified": False,
            "scope": "code pages and embedded requirements/entitlement slots only", "directories": checks}


def verify_file(path):
    with Path(path).open("rb") as f:
        f.seek(0, 2)
        require(32 <= f.tell() <= MAX_FILE, "unsupported file size")
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return verify(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify_file(args.file), indent=2))
    except (InvalidSignature, OSError) as exc:
        parser.exit(1, f"integrity not established: {exc}\n")
