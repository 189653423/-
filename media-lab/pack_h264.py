#!/usr/bin/env python3
# Produce length-delimited access units from FFmpeg's packet boundaries,
# without introducing a second decoder. MP4 demux is tested separately.
import json,subprocess,sys,struct
from pathlib import Path
src,dst=sys.argv[1:]
def run(*a):return subprocess.check_output(a)
raw=run('ffmpeg','-hide_banner','-loglevel','error','-i',src,'-map','0:v:0','-c','copy','-bsf:v','h264_mp4toannexb','-f','h264','-')
import re
nalus=[n for n in re.split(b'\x00\x00(?:\x00)?\x01',raw) if n]
sps=next(n for n in nalus if n[0]&31==7);pps=next(n for n in nalus if n[0]&31==8)
units=[];current=[]
for n in nalus:
    typ=n[0]&31
    if typ==9:
        if current:units.append(current)
        current=[]
    elif typ not in (7,8):current.append(n)
if current:units.append(current)
units=[b''.join(struct.pack('!I',len(n))+n for n in u) for u in units if any(n[0]&31 in (1,5) for n in u)]
assert len(units)==144 and all(len(u)<1024*1024 for u in units),len(units)
Path(dst).write_bytes(b'IDH1'+struct.pack('!III',len(sps),len(pps),len(units))+sps+pps+b''.join(struct.pack('!I',len(u))+u for u in units))
print('prepared',len(units),'access units')
