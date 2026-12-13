#!/usr/bin/env python3
"""Read only pinned cache mappings around observed native fault PCs."""
import sys,struct,subprocess,tempfile
from pathlib import Path
def maps(cache):
    for p in sorted(cache.parent.glob(cache.name+'*')):
        if not p.is_file():continue
        with p.open('rb') as f:
            h=f.read(32)
            if len(h)<24 or not h.startswith(b'dyld_v1'):continue
            off,n=struct.unpack_from('<II',h,16)
            if off<24 or n>4096 or off+n*32>p.stat().st_size:continue
            f.seek(off)
            for a,size,pos,maxprot,initprot in struct.iter_unpack('<QQQII',f.read(n*32)):
                if size and pos+size<=p.stat().st_size:yield a,a+size,pos,p
def read(regions,address,size):
    for lo,hi,pos,p in regions:
        if lo<=address and address+size<=hi:
            with p.open('rb') as f:
                f.seek(pos+address-lo);return f.read(size)
    return b''
def main():
    regions=list(maps(Path(sys.argv[1])))
    if not regions:raise SystemExit('No validated cache mappings')
    print('mapped regions',len(regions))
    for arg in sys.argv[2:]:
        a=int(arg,0);base=(a&~3)-64
        b=read(regions,base,128)
        print(f'PC {a:#x}',flush=True)
        if not b:print('outside cache mappings');continue
        print('bytes',b.hex(),flush=True)
        with tempfile.NamedTemporaryFile() as f:
            f.write(b);f.flush()
            try:subprocess.run(['objdump','-D','-b','binary','-m','aarch64',f'--adjust-vma={base:#x}',f.name],check=False,timeout=10)
            except (OSError,subprocess.TimeoutExpired):pass
    for a in [0x1eddcb928,0x1eddcff08,0x1eb1e97e0]:
        b=read(regions,a,256)
        print(f'observed register pointer {a:#x}',repr(b),flush=True)
if __name__=='__main__':main()
