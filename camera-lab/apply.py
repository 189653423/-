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


# Prevent sensor samples that are too old for the kernel's timestamp mapping
# from being re-labelled "now". Preserve orientation state and touch events.
edit("kernel/iokit.cpp",[
    ('#include "hostlink.h"', '#include "hostlink.h"\n#include "motion_timestamp.h"'),
    ('''  } else if (in.kind == hostlink::Input::kSensor) {
    for (const auto& m : kMotionSensors) {''',
     '''  } else if (in.kind == hostlink::Input::kSensor) {
    if (in.a != hostlink::kOrientation &&
        !motion_timestamp_current(in.time_ns, now_ns())) return;
    for (const auto& m : kMotionSensors) {'''),
    ('''  } else if (in.kind == hostlink::Input::kDeviceMotion) {
    static const int node''',
     '''  } else if (in.kind == hostlink::Input::kDeviceMotion) {
    if (!motion_timestamp_current(in.time_ns, now_ns())) return;
    static const int node'''),
])
# Camera open with permission already granted does not need the UI looper.
# Keep the permission prompt on that looper, recheck client ownership.
edit("app/src/dev/idroid/panel/CameraLink.java",[
    ('''            activity.runOnUiThread(() -> {
                if (closed || current != active) return;
                if (activity.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
                    handler.post(() -> open(active));
                else activity.requestPermissions(new String[]{Manifest.permission.CAMERA}, REQUEST);
            });''',
     '''            if (activity.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                handler.post(() -> open(active));
            } else activity.runOnUiThread(() -> {
                if (closed || current != active) return;
                if (activity.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
                    handler.post(() -> open(active));
                else activity.requestPermissions(new String[]{Manifest.permission.CAMERA}, REQUEST);
            });'''),
    # Do not let a queued frame from a released client consume the next one's writer.
    ('''                    try { out.write(frame); }
                    catch (IOException e) { disconnect(client.socket); }''',
     '''                    try {
                        if (!closed && current == client) out.write(frame);
                    } catch (IOException e) { disconnect(client.socket); }'''),
])
# Avoid stale auxiliary motion components on re-registration, but do not
# take MotionSensors' monitor while calling PanelLink (lock order).
edit("app/src/dev/idroid/panel/MotionSensors.java",[
    ('            if (us == 0) return;\n            int at = Math.max(us, FASTEST_US);',
     '''            handler.post(() -> { rateTime = 0; accelerationTime = 0; });
            if (us == 0) return;
            int at = Math.max(us, FASTEST_US);'''),
    ('if (Math.abs(e.timestamp - rateTime) < 100_000_000L)',
     'if (rateTime > 0 && Math.abs(e.timestamp - rateTime) < 100_000_000L)'),
    ('if (Math.abs(e.timestamp - accelerationTime) < 100_000_000L)',
     'if (accelerationTime > 0 && Math.abs(e.timestamp - accelerationTime) < 100_000_000L)'),
])
for name,dest in [("motion_timestamp.h","kernel"),("motion_timestamp_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
