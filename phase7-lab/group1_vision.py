#!/usr/bin/env python3
"""Read only selected labels from actual disposable English-language UI frames.

Existing exact screenshot patches are preferred for known layouts. For previously
unseen keyboard and Files layouts there is no accessible cross-app text API in
the unprivileged panel, so use a bounded, local OCR fallback. No personal data.
"""
import csv
import io
import re
import subprocess
from dataclasses import dataclass
from PIL import Image,ImageOps

@dataclass(frozen=True)
class Hit:
    text:str
    x:float
    y:float
    bounds:tuple
    confidence:float

def norm(s):
    return " ".join(s.casefold().split())

def hits(tsv,width,height,region):
    groups={}
    x0,y0,x1,y1=region
    for row in csv.DictReader(io.StringIO(tsv),delimiter="\t"):
        try:
            if row["level"]!="5" or not row["text"].strip():continue
            conf=float(row["conf"])
            if conf<0:continue
            key=tuple(row[k] for k in ("page_num","block_num","par_num","line_num"))
            groups.setdefault(key,[]).append((row["text"],int(row["left"]),int(row["top"]),
                int(row["width"]),int(row["height"]),conf))
        except (ValueError,KeyError,TypeError):
            continue
    output=[]
    for words in groups.values():
        # Include whole contiguous phrases as well as a one-word button;
        # avoid a partial match to a larger label in the caller's exact matcher.
        for start in range(len(words)):
            for end in range(start+1,min(len(words),start+6)+1):
                seq=words[start:end]
                lx=min(t[1] for t in seq); ly=min(t[2] for t in seq)
                rx=max(t[1]+t[3] for t in seq); ry=max(t[2]+t[4] for t in seq)
                box=(x0+lx/width*(x1-x0),y0+ly/height*(y1-y0),
                     x0+rx/width*(x1-x0),y0+ry/height*(y1-y0))
                output.append(Hit(" ".join(t[0] for t in seq),(box[0]+box[2])/2,
                                  (box[1]+box[3])/2,box,min(t[5] for t in seq)))
    return output

def find(items,label,region=(0,0,1,1),confidence=70):
    x0,y0,x1,y1=region
    matches=[h for h in items if norm(h.text)==norm(label) and h.confidence>=confidence
             and x0<=h.x<=x1 and y0<=h.y<=y1]
    return matches[0] if len(matches)==1 else None

def recognize(frame,region=(0,0,1,1),psm=11):
    w,h,_,pixels,_=frame
    x0,y0,x1,y1=region
    if not (0<=x0<x1<=1 and 0<=y0<y1<=1):raise ValueError("invalid recognition crop")
    im=Image.frombytes("RGBA",(w,h),pixels).convert("RGB")
    im=im.crop((round(x0*w),round(y0*h),round(x1*w),round(y1*h)))
    im=ImageOps.autocontrast(im.convert("L"))
    data=io.BytesIO();im.save(data,format="PNG")
    out=subprocess.run(["tesseract","stdin","stdout","-l","eng","--psm",str(psm),"tsv"],
        input=data.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12,check=True)
    return hits(out.stdout.decode("utf-8",errors="replace"),im.width,im.height,region)
