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
from panel_ui import atomic, home_scores, matches_home
from panel_services import settings_scores, matches_settings, save_json, tap

TARGETS=("account-touch","account-bundle","files","photos","contacts")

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

def capture(directory,ready,target,seconds=560):
    if target not in TARGETS:
        raise ValueError("unknown target")
    directory.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+seconds
    touch=target=="account-touch"
    account=target.startswith("account-")
    phase=0 if touch else 1
    attempts=0
    sent_at=0
    observed_process=False
    home_digest=None
    before_digest=None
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
                    live=fresh_live(directory)
                    if live and live["pid"]:
                        observed_process=True
                    if digest!=latest_digest and now-last_saved>=2:
                        atomic(directory/"latest.png",png(w,h,pixels))
                        save_json(directory/"latest.json",{"phase":phase,"frames":frames,
                            "sequence":seq,"frame_sha256":digest,"home_scores":home,
                            "settings_scores":root})
                        last_saved=now
                        latest_digest=digest
                    if home_digest is None and ready.is_file() and on_home:
                        home_digest=digest
                        atomic(directory/"home-reference.png",png(w,h,pixels))
                        save_json(directory/"home-reference.json",{"frame_sha256":digest,"scores":home})
                    if touch and phase==1 and attempts==1 and not observed_process and now-sent_at>=30 and on_home and live is not None and not live["pid"]:
                        # Get a new connection's actual scanout, not a stale cached frame,
                        # before one bounded second attempt on the known home layout.
                        phase=0
                        print("first tap not observed; reacquire fresh home",flush=True)
                        break
                    pid=stable_pid(directory)
                    if phase==0:
                        eligible=ready.is_file() and on_home and live is not None and not live["pid"]
                        delay=8
                    elif phase==1 and account:
                        eligible=bool(pid) and on_root
                        delay=2
                    else:
                        eligible=False
                        if account:
                            valid=phase==2 and pid==account_pid and before_digest is not None and now-sent_at>=2 and not on_home and not on_root and digest!=before_digest
                        else:
                            valid=bool(pid) and home_digest is not None and not on_home and digest!=home_digest
                        if valid:
                            if digest!=destination_digest:
                                atomic(directory/"destination-last.png",png(w,h,pixels))
                                save_json(directory/"destination.json",{"target":target,
                                    "pid":pid,"frame_sha256":digest,"sequence":seq,"frames":frames,
                                    "distinct_frames":len(hashes),"home_scores":home,"settings_scores":root})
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
                    since=None
        except (OSError,EOFError) as e:
            print("panel-connection",type(e).__name__,flush=True)
            time.sleep(1)
    return 0

if __name__=="__main__":
    sys.exit(capture(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]))
