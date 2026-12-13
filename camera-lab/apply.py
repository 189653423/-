#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 5: exact camera plane conversion, timestamped sensor/input transport."""
from pathlib import Path
import sys
import shutil
src=Path(sys.argv[1])
here=Path(__file__).resolve().parent

def edit(path, pairs):
    p=src/path
    s=p.read_text()
    for before, after in pairs:
        if s.count(before)!=1: raise RuntimeError(f"{path}: missing/ambiguous {before[:120]}")
        s=s.replace(before,after)
    p.write_text(s)

p=src/"app/src/dev/idroid/panel/CameraLink.java"
s=p.read_text()
start=s.index("    private static void copyPlane(Image.Plane plane,")
end=s.index("    private void releaseCameraIf(",start)
s=s[:start]+s[end:]
old="        byte[] row = new byte[width];"
if s.count(old)!=1: raise RuntimeError("camera reader scratch anchor")
s=s.replace(old,"        CameraPlaneCopy planeCopy = new CameraPlaneCopy();")
for old,new in [
    ("copyPlane(planes[0], frame, payload, width, height, 1, row, rotation);",
     "copyPlane(planeCopy, planes[0], frame, payload, width, height, 1, rotation);"),
    ("copyPlane(planes[1], frame, payload + width * height, width / 2, height / 2, 2, row, rotation);",
     "copyPlane(planeCopy, planes[1], frame, payload + width * height, width / 2, height / 2, 2, rotation);"),
    ("copyPlane(planes[2], frame, payload + width * height + 1, width / 2, height / 2, 2, row, rotation);",
     "copyPlane(planeCopy, planes[2], frame, payload + width * height + 1, width / 2, height / 2, 2, rotation);")]:
    if s.count(old)!=1: raise RuntimeError(old)
    s=s.replace(old,new)
anchor="    private void releaseCameraIf(Client owner) {"
s=s.replace(anchor,'''    private static void copyPlane(CameraPlaneCopy copy, Image.Plane plane, byte[] frame,
                                  int offset, int width, int height, int step, int rotation) {
        copy.copy(plane.getBuffer(), plane.getRowStride(), plane.getPixelStride(),
                  frame, offset, width, height, step, rotation);
    }

'''+anchor)
p.write_text(s)
for name, dest in [("CameraPlaneCopy.java","app/src/dev/idroid/panel"),("CameraPlaneCopyTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
