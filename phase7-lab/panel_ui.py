#!/usr/bin/env python3
"""Offline, disposable UI test using ordinary touchscreen input.

Home layout reference: actual run 49207260724, artifact 16716065822.
Three icon patches (Settings, App Store, Wallet), not a whole-screen hash:
the clock, widgets and wallpaper can change. If the known layout is absent,
do not send any touch. No Apple Account URL or privileges are requested.
"""
import hashlib
import json
import socket
import select
import struct
import sys
import time
from pathlib import Path
from panel_capture import record, png

TOUCH = 0x43544449
SIZE = (1170, 2532)
PATCHES = (
    (0.619, 0.695, "e8e8e8f8f8f9858588818186e7e7e887878a848488fafafab4b4b6b4b4b68f8f93838388afafb1c7c7c8f0eff18a8a8fb3b3b6848489b1b1b487878c7a7a7ee2e2e2e2e2e2fefefebbbbbedfdfe077777c86868bacacafb2b2b5f9f9fcd5d5d677777aa6a6a976767bdadadc"),
    (0.619, 0.579, "008af7d0ebfcddfdffcbecfc008af5008af70085f5007febf4fafd0065d70085f50085f5007ff3c6e9fcc3e7f9c0e4f9007ef2007ff3d2f4ffc3e6fa0076ee288de0b5e2fb0078f2edf9fdb4e0f9b2e0faaddef9e8f7fce7f7fc0764da076be8076be8076be80768e1a6dbfb"),
    (0.386, 0.695, "1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e009eec00a0ef00a0ef00a0ef00a0ef00a0efffc802ffc803ffc803ffc802ffc803ffc803e2cdc1ff4e31ff4e31ff4e31ff492be1cdc0ddc8bbddc8badec9bcdcc6b9dcc6b8dcc5b7d0ada0cfac9fceaa9dcda89ccca69acca397"),
)
OFFSETS = (-2.5, -1.5, -.5, .5, 1.5, 2.5)


def home_scores(w, h, rgba):
    if (w, h) != SIZE or len(rgba) != w*h*4:
        return None
    scores = []
    for x, y, expected in PATCHES:
        sample = bytearray()
        for dy in OFFSETS:
            for dx in OFFSETS:
                i = 4*(round((y+dy*.0075)*h)*w + round((x+dx*.012)*w))
                sample.extend(rgba[i:i+3])
        scores.append(sum(abs(a-b) for a,b in zip(sample,bytes.fromhex(expected)))/len(sample))
    return scores


def matches_home(scores):
    return scores is not None and len(scores)==3 and max(scores)<=12


def touch_packet(phase):
    return struct.pack("<IIIff", TOUCH, 0, phase, .619, .695)


def atomic(path, data):
    part = path.with_suffix(path.suffix+".part")
    part.write_bytes(data)
    part.replace(path)


def capture(directory, ready, seconds=420):
    directory.mkdir(parents=True,exist_ok=True)
    deadline=time.monotonic()+seconds
    tapped=False
    tap_time=None
    frames=0
    hashes=set()
    post_count=0
    saved_digest=None
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(("127.0.0.1",27042),timeout=1) as sock:
                # The server deliberately emits only changed pictures. Idle
                # is normal, not a broken connection. Keep its last frame.
                sock.settimeout(30)
                current=None
                first_match=None
                while time.monotonic()<deadline:
                    if select.select([sock],[],[],1)[0]:
                        item=record(sock)
                        if item is None:
                            continue
                        w,h,seq,pixels=item
                        digest=hashlib.sha256(pixels).hexdigest()
                        frames+=1
                        hashes.add(digest)
                        scores=home_scores(w,h,pixels)
                        home=matches_home(scores)
                        current=(w,h,seq,pixels,digest,scores,home)
                        if not home:
                            first_match=None
                        if frames==1:
                            atomic(directory/"first.png",png(w,h,pixels))
                        if digest!=saved_digest:
                            atomic(directory/"latest.png",png(w,h,pixels))
                            atomic(directory/"latest.json",json.dumps({
                                "frames":frames,"distinct_frames":len(hashes),
                                "sequence":seq,"home_scores":scores,
                                "home_ready":ready.is_file(),"frame_sha256":digest}).encode())
                            print("frame",seq,"home",scores,"ready",ready.is_file(),flush=True)
                            saved_digest=digest
                        if tapped:
                            post_count+=1
                            if time.monotonic()-tap_time>=2:
                                image=png(w,h,pixels)
                                if not (directory/"after-first.png").exists():
                                    atomic(directory/"after-first.png",image)
                                atomic(directory/"after-last.png",image)
                                atomic(directory/"ui-panel.json",json.dumps({
                                    "frames":frames,"distinct_frames":len(hashes),
                                    "post_frames":post_count,"last_frame_home":home,
                                    "last_frame_sha256":digest,"sequence":seq}).encode())
                    if current is None or tapped:
                        continue
                    w,h,seq,pixels,digest,scores,home=current
                    now=time.monotonic()
                    if not (ready.is_file() and home):
                        first_match=None
                        continue
                    if first_match is None:
                        first_match=now
                    elif now-first_match>=2:
                        atomic(directory/"home-before-tap.png",png(w,h,pixels))
                        tapped=True
                        tap_time=time.monotonic()
                        sock.sendall(touch_packet(0))
                        time.sleep(.10)
                        sock.sendall(touch_packet(2))
                        atomic(directory/"tap.json",json.dumps({
                            "home_scores":scores,"width":w,"height":h,
                            "x":.619,"y":.695,"frame_sha256":digest}).encode())
                        print("home-layout-confirmed; settings-icon-tapped",flush=True)
        except (OSError,EOFError) as e:
            print("panel-connection:",type(e).__name__,flush=True)
            time.sleep(1)
    return 0


if __name__=="__main__":
    sys.exit(capture(Path(sys.argv[1]),Path(sys.argv[2])))
