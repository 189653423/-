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


# v3 uses the v2 clock handshake plus a one-byte receipt after the guest
# reads an entire preview. One preview may be waiting in transport while
# the consumer converts the previous one; never queue additional previews.
# Still capture bypasses the preview window. v1/v2 remain wire compatible.
edit("kernel/bsd.cpp",[
    ("if (stream == 9 || stream == 11) {", "if (stream == 9 || stream == 11 || stream == 13 || stream == 15) {"),
    ('  if (!strcmp(host_path, "/dev/idroid-camera-front-stream-v2")) return open_camera(lflags, 11);',
     '''  if (!strcmp(host_path, "/dev/idroid-camera-front-stream-v2")) return open_camera(lflags, 11);
  if (!strcmp(host_path, "/dev/idroid-camera-stream-v3")) return open_camera(lflags, 13);
  if (!strcmp(host_path, "/dev/idroid-camera-front-stream-v3")) return open_camera(lflags, 15);'''),
])
edit("app/src/dev/idroid/panel/CameraLink.java",[
    ('''        final CameraClock clock;
        Client(LocalSocket socket, boolean front, CameraClock clock) {''',
     '''        final CameraClock clock;
        final CameraPreviewCredit credit;
        Client(LocalSocket socket, boolean front, CameraClock clock, boolean receipt) {'''),
    ("            this.clock = clock;", "            this.clock = clock;\n            this.credit = new CameraPreviewCredit(receipt);"),
    ("if (mode != 5 && mode != 7 && mode != 9 && mode != 11) return;",
     "if (mode != 5 && mode != 7 && mode != 9 && mode != 11 && mode != 13 && mode != 15) return;"),
    ("if (mode == 9 || mode == 11) {", "if (mode == 9 || mode == 11 || mode == 13 || mode == 15) {"),
    ("client = new Client(socket, mode == 7 || mode == 11, clock);",
     "client = new Client(socket, mode == 7 || mode == 11 || mode == 15, clock, mode == 13 || mode == 15);"),
    ('''            while (socket.getInputStream().read() == 1)
                handler.post(() -> captureStill(active));''',
     '''            int command;
            while ((command = input.read()) >= 0) {
                if (command == 1) handler.post(() -> captureStill(active));
                else if (command == 2 && active.credit.enabled()) {
                    handler.post(() -> {
                        if (current == active) active.credit.received();
                    });
                } else break;
            }'''),
    ("                    if (image == null || sending) return;",
     """                    if (image == null || sending ||
                        (tag == 0 && !previewShot && !client.credit.ready())) return;"""),
    ("                sending = true;\n                sender.post(() -> {",
     """                if (frame[0] == 0) client.credit.sent();
                sending = true;
                sender.post(() -> {"""),
])
edit("guest/camera/provider.m",[
    ("static void pump(CFTypeRef stream, int fd, uint64_t session, NSArray *outputs, bool front) {",
     "static void pump(CFTypeRef stream, int fd, uint64_t session, NSArray *outputs, bool front, bool receipt) {"),
    ('''      if (!active) break;
      @autoreleasepool {''',
     '''      if (!active) break;
      // The complete preview is in our own buffer. Give Android credit for
      // exactly one more, so conversion and transport can still overlap.
      if (receipt && tag == 0) {
        const uint8_t ack = 2;
        ssize_t n;
        do { n = send(fd, &ack, 1, MSG_DONTWAIT); } while (n < 0 && errno == EINTR);
        if (n != 1) break;
      }
      @autoreleasepool {'''),
    ('''  int fd = open(front ? "/dev/idroid-camera-front-stream-v2" : "/dev/idroid-camera-stream-v2",
                O_RDWR | O_CLOEXEC);''',
     '''  bool receipt = true;
  int fd = open(front ? "/dev/idroid-camera-front-stream-v3" : "/dev/idroid-camera-stream-v3",
                O_RDWR | O_CLOEXEC);
  if (fd < 0 && (errno == ENOENT || errno == ENXIO || errno == ENODEV)) {
    receipt = false;
    fd = open(front ? "/dev/idroid-camera-front-stream-v2" : "/dev/idroid-camera-stream-v2",
              O_RDWR | O_CLOEXEC);
  }'''),
    ("pump(stream, fd, session, outputs, front);",
     "pump(stream, fd, session, outputs, front, receipt);"),
])
for name,dest in [("CameraPreviewCredit.java","app/src/dev/idroid/panel"),("CameraPreviewCreditTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
