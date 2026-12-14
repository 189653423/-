#!/usr/bin/env python3
"""Normal offline touchscreen journeys, based on previously observed native screens.
No account data, no protected URL, no additional privileges.
A changed screen is evidence of navigation, not proof of the identity of the next page.
"""
import hashlib
import json
import select
import socket
import struct
import sys
import time
from pathlib import Path
from panel_capture import record, png
from panel_ui import atomic, home_scores, matches_home, SIZE, OFFSETS, TOUCH

# Exact RGB samples from artifact 16718131248, full-size after-last.png.
SETTINGS_PATCHES = (
    (.167,.245,"ffffffffffffffffffffffffffffffffffffffffffffffffffffff0088ffffffffffffffffffff0088ff0088ff0088ffffffffffffffffffff0088ff0088ff0088ff0088ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    (.44,.213,"ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff000000ffffffffffff000000ffffffffffff000000000000000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    (.123,.382,"ffffffffffffffffffffffffffffffffffff9634ff9634ff9634ff9634ff9634ff9634ff9230f8f7f7f78b2ef9efe8ff9230ff9230fd8e2cef882cf8f6f4f88a2bfd8e2cfd8e2cf98a28f98a28f98a28f98a28f98a28f98a28ffffffffffffffffffffffffffffffffffff"),
    (.123,.443,"ffffffffffffffffffffffffffffffffffff008fff008fff008fff008fff008fff008fff008cfdf8f8f80086f10085f1f8f8f8008cfd0088fb0088fb0088f90088f90088fb0088fb0086f90086f90086f90086f90086f90086f9ffffffffffffffffffffffffffffffffffff"),
)
TARGETS = {"account": (.619,.695), "store": (.619,.579)}

def settings_scores(w,h,rgba):
    if (w,h)!=SIZE or len(rgba)!=w*h*4:
        return None
    scores=[]
    for x,y,hexdata in SETTINGS_PATCHES:
        expected=bytes.fromhex(hexdata)
        assert len(expected)==108
        sample=bytearray()
        for dy in OFFSETS:
            for dx in OFFSETS:
                i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                sample.extend(rgba[i:i+3])
        scores.append(sum(abs(a-b) for a,b in zip(sample,expected))/108)
    return scores

def matches_settings(scores):
    return scores is not None and len(scores)==4 and max(scores)<=12

def touch_packet(x,y,phase):
    assert 0<x<1 and 0<y<1 and phase in (0,2)
    return struct.pack("<IIIff",TOUCH,0,phase,x,y)

def save_json(path, obj):
    atomic(path,json.dumps(obj,sort_keys=True).encode())

def tap(sock, directory, name, frame, xy, scores):
    w,h,seq,pixels,digest=frame
    atomic(directory/(name+"-before.png"),png(w,h,pixels))
    sock.sendall(touch_packet(*xy,0))
    time.sleep(.10)
    sock.sendall(touch_packet(*xy,2))
    save_json(directory/(name+".json"),{"x":xy[0],"y":xy[1],"sequence":seq,
               "frame_sha256":digest,"scores":scores,"width":w,"height":h})
    print(name,"sent",flush=True)

def capture(directory,ready,target,seconds=500):
    if target not in TARGETS:
        raise ValueError("unknown target")
    directory.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+seconds
    stage=0
    frames=0
    hashes=set()
    last_saved=-1e9
    last_digest=None
    tap_time=None
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(("127.0.0.1",27042),timeout=1) as sock:
                sock.settimeout(30)
                current=None
                stable=None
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
                    settings=settings_scores(w,h,pixels) if stage else None
                    if digest!=last_digest and now-last_saved>=2:
                        atomic(directory/"latest.png",png(w,h,pixels))
                        save_json(directory/"latest.json",{"frames":frames,"distinct_frames":len(hashes),
                            "stage":stage,"sequence":seq,"frame_sha256":digest,
                            "home_scores":home,"settings_scores":settings})
                        last_digest=digest
                        last_saved=now
                    if stage==0:
                        eligible=ready.is_file() and matches_home(home)
                        scores=home
                    elif stage==1 and target=="account":
                        # Only after the host observed the original process survive
                        # the initial scene watchdog, and the real account row matches.
                        eligible=(directory/"settings-stable.json").is_file() and matches_settings(settings)
                        scores=settings
                    else:
                        eligible=False
                        if tap_time is not None and now-tap_time>=2:
                            terminal="account" if target=="account" else "app"
                            marker=directory/(terminal+".json")
                            if marker.is_file():
                                before=json.loads(marker.read_text())
                                changed=digest!=before["frame_sha256"]
                                if changed and not matches_home(home) and not matches_settings(settings):
                                    image=png(w,h,pixels)
                                    if not (directory/"destination-first.png").exists():
                                        atomic(directory/"destination-first.png",image)
                                    if digest!=getattr(capture,"last_destination",None):
                                        atomic(directory/"destination-last.png",image)
                                        save_json(directory/"destination.json",{"frame_sha256":digest,
                                            "sequence":seq,"frames":frames,"distinct_frames":len(hashes),
                                            "home_scores":home,"settings_scores":settings,
                                            "changed_after":terminal,"target":target})
                                        capture.last_destination=digest
                                else:
                                    # Never retain a success marker if the most recent screen
                                    # is known to have reverted to home or Settings root.
                                    (directory/"destination.json").unlink(missing_ok=True)
                                    capture.last_destination=None
                    if not eligible:
                        stable=None
                        continue
                    if stable is None:
                        stable=now
                        continue
                    if now-stable<2:
                        continue
                    if stage==0:
                        stage=1 if target=="account" else 2
                        tap_time=time.monotonic()
                        tap(sock,directory,"app",current,TARGETS[target],scores)
                    elif stage==1:
                        stage=2
                        tap_time=time.monotonic()
                        tap(sock,directory,"account",current,(.50,.245),scores)
                    stable=None
        except (OSError,EOFError) as e:
            print("panel-connection",type(e).__name__,flush=True)
            time.sleep(1)
    return 0

if __name__=="__main__":
    sys.exit(capture(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]))
