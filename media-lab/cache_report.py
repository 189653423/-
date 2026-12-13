#!/usr/bin/env python3
"""Resolve fault/stack PCs to the pinned dyld cache's actual image ranges.
Uses Apple's public dyld_cache_image_text_info format, not a guessed symbol.
"""
import bisect
import os
import re
import struct
import sys
from pathlib import Path

def read_images(path):
    with open(path,"rb") as f:
        header=f.read(152)
        if len(header)!=152 or not header.startswith(b"dyld_v1"):
            raise ValueError("unexpected dyld cache header")
        mapping_offset=struct.unpack_from("<I",header,16)[0]
        if mapping_offset<152:
            raise ValueError("cache header has no image text table")
        offset,count=struct.unpack_from("<QQ",header,136)
        size=os.fstat(f.fileno()).st_size
        if not count or count>100000 or offset>size or count*32>size-offset:
            raise ValueError("invalid image text table")
        f.seek(offset)
        table=f.read(count*32)
        result=[]
        for _,address,length,name_offset in struct.iter_unpack("<16sQII",table):
            if not length or name_offset>=size:
                continue
            f.seek(name_offset)
            name=f.read(min(4096,size-name_offset)).split(b"\0",1)[0].decode("utf-8","replace")
            result.append((address,address+length,name))
        return sorted(result)

def image_for(images,starts,pc):
    index=bisect.bisect_right(starts,pc)-1
    if index>=0 and images[index][0]<=pc<images[index][1]:
        a,_,name=images[index]
        return f"{name} + 0x{pc-a:x}"
    return "outside image text table"

def main():
    images=read_images(sys.argv[1])
    starts=[i[0] for i in images]
    print(f"cache images={len(images)}")
    seen=set()
    pattern=re.compile(r"\b(?:pc|lr|frame\s+\d+)\s+(0x[0-9a-fA-F]+)")
    for file in sys.argv[2:]:
        p=Path(file)
        if not p.exists():continue
        print(p.name)
        with p.open(errors="replace") as f:
            for line in f:
                if not ("guest fault" in line or "frame " in line or " pc " in line):continue
                for m in pattern.finditer(line):
                    pc=int(m.group(1),16)
                    if pc not in seen:
                        seen.add(pc)
                        print(f"{pc:#x} {image_for(images,starts,pc)}")
if __name__=="__main__":
    main()
