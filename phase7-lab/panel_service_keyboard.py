#!/usr/bin/env python3
"""Offline navigation and local UI observations; no credentials or private URL.
The actual destination still needs visual semantic review.
"""
import hashlib
import json
import select
import socket
import sys
import time
from pathlib import Path
from panel_capture import record, png
from panel_ui import atomic, home_scores, matches_home, SIZE, OFFSETS
from panel_services import settings_scores, matches_settings, save_json, tap

TARGETS=("account-keyboard","contacts")
# Exact samples from native Apple Account sheet in artifact 16719189271.
SHEET_PATCHES=(
    (0.5,0.205,"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff299bff299bff299bff87c7ffffffffffffff2398ff2398ff2398ff2398ffffffffffffffffffff1d96ff1d96fff8fcffffffffffffffffffffffffffffffffffffffffffff"),
    (0.25,0.32,"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff000000ffffffffffff000000ffffffffffffffffffffffff000000000000ffffff000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    (0.215,0.76,"f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7d6e5f8f2f2f782c1fbf2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7"),
    (0.475,0.754,"f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7000000f2f2f7000000f2f2f7f2f2f7f2f2f7000000000000f2f2f779797cf2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7"),
)

def sheet_scores(w,h,pixels):
    if (w,h)!=SIZE or len(pixels)!=w*h*4:
        return None
    out=[]
    for x,y,hexdata in SHEET_PATCHES:
        expected=bytes.fromhex(hexdata)
        assert len(expected)==108
        sample=bytearray()
        for dy in OFFSETS:
            for dx in OFFSETS:
                i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                sample.extend(pixels[i:i+3])
        out.append(sum(abs(a-b) for a,b in zip(sample,expected))/108)
    return out

def matches_sheet(scores):
    return scores is not None and len(scores)==4 and max(scores)<=8


# Real empty manual sign-in page from artifact 16721847967.
FORM_PATCHES=(
    (0.5,0.185,"ffffffffffffffffffffffffffffffffffffffffffffffffffffff2f92ffffffffffffffffffff2a8fff2a8fff2a8fff2a8fffffffff258dff258dff258dff258dff258dffffffffffffff208aff208aff208aff208affffffffffffffffffffffffffffffffffffffffffff"),
    (0.27,0.3,"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff000000ffffffffffffffffffdfdfdfffffffb1b1b1ffffff000000ffffff000000000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    (0.35,0.502,"f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7bcbcc1d0d0d5f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7d0d0d5bcbcc1f2f2f7bcbcc1f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7f2f2f7"),
)

def form_scores(w,h,pixels):
    if (w,h)!=SIZE or len(pixels)!=w*h*4:
        return None
    out=[]
    for x,y,hx in FORM_PATCHES:
        expected=bytes.fromhex(hx)
        sample=bytearray()
        for dy in OFFSETS:
            for dx in OFFSETS:
                i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                sample.extend(pixels[i:i+3])
        out.append(sum(abs(a-b) for a,b in zip(sample,expected))/108)
    return out

def matches_form(scores):
    return scores is not None and len(scores)==3 and max(scores)<=8

def bottom_digest(w,h,pixels):
    return hashlib.sha256(pixels[4*w*round(h*.65):]).hexdigest()

def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError,ValueError):
        return None

def fresh_live(directory):
    p=directory/"live.json"
    try:
        if not 0<=time.time()-p.stat().st_mtime<4:
            return None
    except OSError:
        return None
    value=read(p)
    return value if isinstance(value,dict) and "pid" in value else None

def stable_pid(directory):
    live=fresh_live(directory)
    stable=read(directory/"settings-stable.json")
    if live and stable and live["pid"] and live["pid"]==stable.get("pid") and stable.get("samples",0)>=35:
        return live["pid"]
    return None

def resume_phase(phase,attempts,live,on_root):
    # A previous tap may launch after the retry has been armed. Do not
    # abandon a verified Settings process just because phase returned to 0.
    if phase==0 and attempts>0 and live and live["pid"] and on_root:
        return 1
    return phase

def capture(directory,ready,target,seconds=700):
    if target not in TARGETS:
        raise ValueError("unknown target")
    directory.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+seconds
    touch=target=="account-keyboard"
    account=target.startswith("account-")
    phase=0 if touch else 1
    attempts=0
    sent_at=0
    observed_process=False
    home_digest=None
    before_digest=None
    before_bottom=None
    account_pid=None
    last_saved=-1e9
    latest_digest=None
    destination_digest=None
    frames=0
    hashes=set()
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(("127.0.0.1",27042),timeout=1) as sock:
                sock.settimeout(30)
                current=None
                since=None
                while time.monotonic()<deadline:
                    if select.select([sock],[],[],1)[0]:
                        item=record(sock)
                        if item is not None:
                            w,h,seq,pixels=item
                            digest=hashlib.sha256(pixels).hexdigest()
                            current=(w,h,seq,pixels,digest)
                            frames+=1
                            hashes.add(digest)
                            if frames==1:
                                atomic(directory/"first.png",png(w,h,pixels))
                    if current is None:
                        continue
                    w,h,seq,pixels,digest=current
                    now=time.monotonic()
                    home=home_scores(w,h,pixels)
                    root=settings_scores(w,h,pixels)
                    on_home=matches_home(home)
                    on_root=matches_settings(root)
                    sheet=sheet_scores(w,h,pixels) if account and phase>=2 else None
                    on_sheet=matches_sheet(sheet)
                    form=form_scores(w,h,pixels) if account and phase>=3 else None
                    on_form=matches_form(form)
                    live=fresh_live(directory)
                    if live and live["pid"]:
                        observed_process=True
                    if account:
                        resumed=resume_phase(phase,attempts,live,on_root)
                        if resumed!=phase:
                            phase=resumed
                            since=None
                            print("late Settings launch observed; resume root navigation",flush=True)
                    if digest!=latest_digest and now-last_saved>=2:
                        atomic(directory/"latest.png",png(w,h,pixels))
                        save_json(directory/"latest.json",{"phase":phase,"frames":frames,
                            "sequence":seq,"frame_sha256":digest,"home_scores":home,
                            "settings_scores":root})
                        last_saved=now
                        latest_digest=digest
                    if not account and home_digest is None and ready.is_file() and on_home and live is not None and not live["pid"]:
                        home_digest=digest
                        atomic(directory/"prelaunch.png",png(w,h,pixels))
                        save_json(directory/"prelaunch.json",{"frame_sha256":digest,"sequence":seq,"home_scores":home})
                        atomic(ready.parent/"phase7-test-panel-observed",b"observed\n")
                    if account and home_digest is None and ready.is_file() and on_home:
                        home_digest=digest
                        atomic(directory/"home-reference.png",png(w,h,pixels))
                        save_json(directory/"home-reference.json",{"frame_sha256":digest,"scores":home})
                    if touch and phase==1 and attempts==1 and not observed_process and now-sent_at>=60 and on_home and live is not None and not live["pid"]:
                        # Get a new connection's actual scanout, not a stale cached frame,
                        # before one bounded second attempt on the known home layout.
                        phase=0
                        print("first tap not observed; reacquire fresh home",flush=True)
                        break
                    pid=stable_pid(directory)
                    if phase==0:
                        eligible=ready.is_file() and on_home and live is not None and not live["pid"] and not observed_process
                        delay=8
                    elif phase==1 and account:
                        eligible=bool(pid) and on_root
                        delay=2
                    elif phase==2 and account:
                        eligible=bool(pid) and pid==account_pid and on_sheet
                        delay=3
                    elif phase==3 and account:
                        eligible=bool(pid) and pid==account_pid and on_form
                        delay=3
                    else:
                        eligible=False
                        if account:
                            valid=phase==4 and pid==account_pid and before_digest is not None and now-sent_at>=3 and not on_home and not on_root and not on_sheet and digest!=before_digest and bottom_digest(w,h,pixels)!=before_bottom
                        else:
                            valid=bool(pid) and home_digest is not None and not on_home and digest!=home_digest
                        if valid:
                            if digest!=destination_digest:
                                atomic(directory/"destination-last.png",png(w,h,pixels))
                                save_json(directory/"destination.json",{"target":target,
                                    "pid":pid,"frame_sha256":digest,"sequence":seq,"frames":frames,
                                    "distinct_frames":len(hashes),"home_scores":home,"settings_scores":root,"form_scores":form,"bottom_sha256":bottom_digest(w,h,pixels)})
                                destination_digest=digest
                        else:
                            (directory/"destination.json").unlink(missing_ok=True)
                            destination_digest=None
                    if not eligible:
                        since=None
                        continue
                    if since is None:
                        since=now
                        continue
                    if now-since<delay:
                        continue
                    if phase==0:
                        attempts+=1
                        if attempts>2:
                            return 1
                        phase=1
                        sent_at=now
                        name="app-attempt-"+str(attempts)
                        tap(sock,directory,name,current,(.619,.695),home)
                        save_json(directory/"app.json",read(directory/(name+".json")))
                    elif phase==1:
                        phase=2
                        sent_at=now
                        before_digest=digest
                        account_pid=pid
                        tap(sock,directory,"account",current,(.50,.245),root)
                        result=read(directory/"account.json")
                        result["pid"]=pid
                        save_json(directory/"account.json",result)
                    elif phase==2 and account:
                        phase=3
                        sent_at=now
                        before_digest=digest
                        tap(sock,directory,"manual",current,(.50,.79),sheet)
                        result=read(directory/"manual.json")
                        result["pid"]=pid
                        save_json(directory/"manual.json",result)
                    elif phase==3 and account:
                        phase=4
                        sent_at=now
                        before_digest=digest
                        before_bottom=bottom_digest(w,h,pixels)
                        # Focus only the empty field. Never enter or submit any data.
                        tap(sock,directory,"focus",current,(.50,.502),form)
                        result=read(directory/"focus.json")
                        result["pid"]=pid
                        result["bottom_sha256"]=before_bottom
                        save_json(directory/"focus.json",result)
                    since=None
        except (OSError,EOFError) as e:
            print("panel-connection",type(e).__name__,flush=True)
            time.sleep(1)
    return 0

if __name__=="__main__":
    sys.exit(capture(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]))
