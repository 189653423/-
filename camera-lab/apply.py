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


# Timestamp and associated touch/sensor bytes become visible to the socket
# writer in one monitor acquisition, not two. Preserve packet counts, order,
# sensor backpressure, wire format and every DOWN/MOVE/UP/CANCEL.
edit("app/src/dev/idroid/panel/PanelOutput.java",[
    ('''    synchronized void offer(T from, byte[] packet) {
        if (from == null || from != owner) return;
        queue.addLast(packet);
        notifyAll();
    }''',
     '''    synchronized void offer(T from, byte[] packet) {
        offerTimed(from, null, packet);
    }
    synchronized void offerTimed(T from, byte[] time, byte[] packet) {
        if (from == null || from != owner) return;
        if (time != null) queue.addLast(time);
        queue.addLast(packet);
        notifyAll();
    }'''),
])
edit("app/src/dev/idroid/panel/PanelLink.java",[
    ('''        if (nanos != touchTime) {
            touchTime = nanos;
            send(packet(TIME).putLong(nanos).putLong(0));
        }
        send(packet(TOUCH).putInt(finger).putInt(phase).putFloat(x).putFloat(y));''',
     '''        sendTimed(nanos, packet(TOUCH).putInt(finger).putInt(phase).putFloat(x).putFloat(y));'''),
    ('''        time(nanos);
        send(packet(SENSOR).putInt(sensor).putFloat(x).putFloat(y).putFloat(z));''',
     '''        sendTimed(nanos, packet(SENSOR).putInt(sensor).putFloat(x).putFloat(y).putFloat(z));'''),
    ("        time(nanos);\n        ByteBuffer b = ByteBuffer.allocate(48)", "        ByteBuffer b = ByteBuffer.allocate(48)"),
    ('''        send(b.putInt(0));
    }

    private void time(long nanos) {
        if (nanos != touchTime) {
            touchTime = nanos;
            send(packet(TIME).putLong(nanos).putLong(0));
        }
    }''',
     '''        sendTimed(nanos, b.putInt(0));
    }

    private void sendTimed(long nanos, ByteBuffer event) {
        byte[] time = null;
        if (nanos != touchTime) {
            touchTime = nanos;
            time = packet(TIME).putLong(nanos).putLong(0).array();
        }
        outgoing.offerTimed(socket, time, event.array());
    }'''),
])
# Record physical calibration for diagnostics, not ARKit's processed buffer
# matrix: cropping, distortion correction, lens switches, and rotation need
# actual capture metadata before computing a valid matrix.
edit("app/src/dev/idroid/panel/CameraLink.java",[
    ("import android.graphics.ImageFormat;", "import android.graphics.ImageFormat;\nimport android.graphics.Rect;"),
    ("import org.json.JSONObject;", "import org.json.JSONObject;\nimport org.json.JSONArray;"),
    ('            lenses.put(name, lens);',
     '''            lens.put("arCalibration", cameraCalibration(id, info));
            lenses.put(name, lens);'''),
    ('''    private static Integer scalerRotation(CameraCharacteristics info, int degrees) {''',
     '''    private static JSONObject cameraCalibration(String id, CameraCharacteristics info) throws JSONException {
        JSONObject c = new JSONObject();
        c.put("cameraId", id);
        c.put("timestampSource", info.get(CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE));
        c.put("sensorOrientation", info.get(CameraCharacteristics.SENSOR_ORIENTATION));
        Rect active = info.get(CameraCharacteristics.SENSOR_INFO_ACTIVE_ARRAY_SIZE);
        if (active != null) c.put("activeArray", new JSONArray().put(active.left).put(active.top).put(active.right).put(active.bottom));
        if (Build.VERSION.SDK_INT >= 23) {
            Rect pre = info.get(CameraCharacteristics.SENSOR_INFO_PRE_CORRECTION_ACTIVE_ARRAY_SIZE);
            if (pre != null) c.put("preCorrectionArray", new JSONArray().put(pre.left).put(pre.top).put(pre.right).put(pre.bottom));
            float[] k = info.get(CameraCharacteristics.LENS_INTRINSIC_CALIBRATION);
            if (ArCalibration.intrinsicsValid(k)) putFinite(c, "rawIntrinsics", k);
            float[] q = info.get(CameraCharacteristics.LENS_POSE_ROTATION);
            if (ArCalibration.rotationValid(q)) putFinite(c, "poseRotation", q);
            float[] t = info.get(CameraCharacteristics.LENS_POSE_TRANSLATION);
            if (ArCalibration.finite(t, 3)) putFinite(c, "poseTranslation", t);
        }
        if (Build.VERSION.SDK_INT >= 28) {
            c.put("poseReference", info.get(CameraCharacteristics.LENS_POSE_REFERENCE));
            float[] d = info.get(CameraCharacteristics.LENS_DISTORTION);
            if (ArCalibration.finite(d, 5)) putFinite(c, "distortion", d);
        }
        // Never advertise this static sensor-space inventory as calibrated output.
        c.put("processedFrameIntrinsicsVerified", false);
        return c;
    }

    private static void putFinite(JSONObject object, String key, float[] values) throws JSONException {
        JSONArray array = new JSONArray();
        for (float value : values) array.put((double)value);
        object.put(key, array);
    }

    private static Integer scalerRotation(CameraCharacteristics info, int degrees) {'''),
])
for name,dest in [("ArCalibration.java","app/src/dev/idroid/panel"),("ArCalibrationTest.java","tests/host"),("PanelTimedOutputTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
p=src/"guest/camera/arprobe.m"
if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
shutil.copyfile(here/p.name,p)


# Pair the actual preview image with its Camera2 capture result, never use
# a result from another frame or camera. Diagnostic sampling is throttled
# and never waits for a result before sending a frame.
edit("app/src/dev/idroid/panel/CameraLink.java",[
    ('        final CameraPreviewCredit credit;',
     '        final CameraPreviewCredit credit;\n        final CameraFrameDiagnostics diagnostics = new CameraFrameDiagnostics();'),
    ('                    configured.setRepeatingRequest(preview, null, handler);',
     '''                    configured.setRepeatingRequest(preview, new CameraCaptureSession.CaptureCallback() {
                        @Override public void onCaptureCompleted(CameraCaptureSession s, CaptureRequest r,
                                                                 TotalCaptureResult result) {
                            if (current == client && session == s && !closed)
                                client.diagnostics.result(result);
                        }
                    }, handler);'''),
    ('                    lastTimestamp = raw;\n                    header.putLong(1, pts);',
     '''                    lastTimestamp = raw;
                    if (tag == 0 && !previewShot)
                        client.diagnostics.frame(raw, width, height, rotation, realtime);
                    header.putLong(1, pts);'''),
])
for name,dest in [("CameraFramePair.java","app/src/dev/idroid/panel"),
                  ("CameraFrameDiagnostics.java","app/src/dev/idroid/panel"),
                  ("CameraFramePairTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Real Vivo diagnostics showed auxiliary gyro samples can arrive before an
# attitude callback despite having a later timestamp. Retain a small causal
# history so the fused packet never borrows a future rate or acceleration.
edit("app/src/dev/idroid/panel/MotionSensors.java",[
    ('handler.post(() -> { rateTime = 0; accelerationTime = 0; });',
     'handler.post(() -> { rateHistory.clear(); accelerationHistory.clear(); });'),
    ('''    private final float[] lastRate = new float[3], lastAcceleration = new float[3];
    private long rateTime, accelerationTime;''',
     '''    private final MotionAuxHistory rateHistory = new MotionAuxHistory();
    private final MotionAuxHistory accelerationHistory = new MotionAuxHistory();'''),
    ('''                System.arraycopy(e.values, 0, lastRate, 0, 3);
                rateTime = e.timestamp;''',
     '''                rateHistory.add(e.timestamp, e.values[0], e.values[1], e.values[2]);'''),
    ('''                for (int i = 0; i < 3; ++i) lastAcceleration[i] = -e.values[i] / G;
                accelerationTime = e.timestamp;''',
     '''                accelerationHistory.add(e.timestamp, -e.values[0] / G, -e.values[1] / G, -e.values[2] / G);'''),
    ('''            if (rateTime > 0 && Math.abs(e.timestamp - rateTime) < 100_000_000L) System.arraycopy(lastRate, 0, m, 4, 3);
            if (accelerationTime > 0 && Math.abs(e.timestamp - accelerationTime) < 100_000_000L) System.arraycopy(lastAcceleration, 0, m, 7, 3);''',
     '''            rateHistory.copyAt(e.timestamp, m, 4);
            accelerationHistory.copyAt(e.timestamp, m, 7);'''),
])
for name,dest in [("MotionAuxHistory.java","app/src/dev/idroid/panel"),("MotionAuxHistoryTest.java","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Keep vImage's workspace per stream and per plane, with a bounded size.
# Exact same scaler and flags; automatic allocation remains the fallback.
edit("guest/camera/provider.m",[
    ('#include <Accelerate/Accelerate.h>', '#include <Accelerate/Accelerate.h>\n#include "nv12_scale_workspace.h"'),
    ('''static bool fill_nv12(CVPixelBufferRef pixel, uint8_t *bytes, size_t width,
                      size_t height) {''',
     '''static bool fill_nv12(CVPixelBufferRef pixel, uint8_t *bytes, size_t width,
                      size_t height, struct NV12ScaleWorkspace workspace[2]) {'''),
    ('''      err = p ? vImageScale_CbCr8(&src, &dst, NULL, kvImageNoFlags)
              : vImageScale_Planar8(&src, &dst, NULL, kvImageNoFlags);''',
     '''      err = nv12_scale(&workspace[p], &src, &dst, p != 0);'''),
    ('  uint8_t *buf = NULL;\n  int count = 0;',
     '  uint8_t *buf = NULL;\n  struct NV12ScaleWorkspace workspace[2] = {0};\n  int count = 0;'),
    ('fill_nv12(pixel, buf + 8, frameWidth, frameHeight)', 'fill_nv12(pixel, buf + 8, frameWidth, frameHeight, workspace)'),
    ('  free(buf);\n  close(fd);', '  free(buf);\n  nv12_workspace_clear(&workspace[0]);\n  nv12_workspace_clear(&workspace[1]);\n  close(fd);'),
])
edit("app/src/dev/idroid/panel/CameraLink.java",[
    ('            OutputStream out = client.socket.getOutputStream();\n            Size still = stillSize(activity, info, sizes);',
     '            OutputStream out = client.socket.getOutputStream();\n            client.diagnostics.characteristics(info);\n            Size still = stillSize(activity, info, sizes);'),
])
for name,dest in [("nv12_scale_workspace.h","guest/camera"),("nv12_scale_workspace_test.c","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# Pass valid factory geometry through the existing device capability/profile
# path. Keep it explicitly nominal: a per-frame zero optical center and OIS
# are not enough to claim an actual ARKit calibration.
edit("tools/fwprep/camera.go",[
    ("HasAutoFocus                        *bool", "HasAutoFocus                        *bool\n\tARCalibration                       *cameraNominalCalibration"),
    ('''		device["iDroidLensProperties"] = props
		active = append(active, device)''',
     '''		device["iDroidLensProperties"] = props
		delete(device, "iDroidNominalCalibration")
		if nominal := nominalCameraProfile(name, lens.ARCalibration); nominal != nil {
			device["iDroidNominalCalibration"] = nominal
		}
		active = append(active, device)'''),
])
edit("guest/camera/provider.m",[
    ('#include <unistd.h>', '#include <unistd.h>\n#include "camera_geometry.h"'),
    ('  struct NV12ScaleWorkspace workspace[2] = {0};\n  int count = 0;',
     '  struct NV12ScaleWorkspace workspace[2] = {0};\n  NSDictionary *frameMetadata[2] = {nil, nil};\n  size_t metadataWidth[2] = {0}, metadataHeight[2] = {0};\n  int count = 0;'),
    ('  free(buf);\n  nv12_workspace_clear(&workspace[0]);',
     '  free(buf);\n  [frameMetadata[0] release];\n  [frameMetadata[1] release];\n  nv12_workspace_clear(&workspace[0]);'),
    ('''  bool front;
  int control;''',
     '''  bool front;
  struct CameraNominalGeometry nominal;
  int control;'''),
    ('''  size_t cropWidth = width, cropHeight = height;
  if (width * dstHeight > height * dstWidth)
    cropWidth = (height * dstWidth / dstHeight) & ~(size_t)1;
  else if (width * dstHeight < height * dstWidth)
    cropHeight = (width * dstHeight / dstWidth) & ~(size_t)1;
  // NV12 shares one CbCr pair among four luma samples. Use the same even origin for both planes.
  const size_t left = ((width - cropWidth) / 2) & ~(size_t)1;
  const size_t top = ((height - cropHeight) / 2) & ~(size_t)1;''',
     '''  struct CameraCrop crop;
  if (!camera_even_crop(width, height, dstWidth, dstHeight, &crop)) {
    CVPixelBufferUnlockBaseAddress(pixel, 0);
    return false;
  }
  const size_t cropWidth = crop.width, cropHeight = crop.height;
  const size_t left = crop.left, top = crop.top;'''),
    ('''          CVBufferSetAttachment(pixel, CFSTR("MetadataDictionary"),
                                (CFTypeRef) @{@"PortType" : front ? @"PortTypeFront" : @"PortTypeBack"},
                                kCVAttachmentMode_ShouldPropagate);''',
     '''          size_t outW = CVPixelBufferGetWidthOfPlane(pixel, 0);
          size_t outH = CVPixelBufferGetHeightOfPlane(pixel, 0);
          if (!frameMetadata[tag] || metadataWidth[tag] != outW || metadataHeight[tag] != outH) {
            NSMutableDictionary *metadata = [NSMutableDictionary dictionaryWithObject:
                (front ? @"PortTypeFront" : @"PortTypeBack") forKey:@"PortType"];
            double nominal[9];
            if (camera_nominal_matrix(&state->nominal, frameWidth, frameHeight, outW, outH, nominal)) {
              NSMutableArray *values = [NSMutableArray arrayWithCapacity:9];
              for (int i = 0; i < 9; ++i) [values addObject:@(nominal[i])];
              metadata[@"iDroidNominalCameraIntrinsicMatrixColumnMajor"] = values;
              metadata[@"iDroidNominalCalibrationOnly"] = @YES;
              metadata[@"iDroidNominalModelAssumesFullSensorCrop"] = @YES;
            }
            [frameMetadata[tag] release];
            frameMetadata[tag] = [metadata copy];
            metadataWidth[tag] = outW;
            metadataHeight[tag] = outH;
          }
          // Do NOT set kCVImageBufferCameraIntrinsicMatrixKey from a static
          // approximation. OIS, zoom, focus and vendor processing may move K.
          CVBufferSetAttachment(pixel, CFSTR("MetadataDictionary"),
                                (CFTypeRef)frameMetadata[tag], kCVAttachmentMode_ShouldPropagate);'''),
    ('''    state->front = front;
    state->properties = [device[@"iDroidLensProperties"] mutableCopy];''',
     '''    state->front = front;
    NSDictionary *nominal = device[@"iDroidNominalCalibration"];
    NSArray *k = [nominal isKindOfClass:[NSDictionary class]] ? nominal[@"intrinsics"] : nil;
    if (!front && [nominal isKindOfClass:[NSDictionary class]] &&
        [nominal[@"nominalOnly"] boolValue] && [k isKindOfClass:[NSArray class]] && k.count == 5) {
      state->nominal.sensorWidth = [nominal[@"sensorWidth"] unsignedIntValue];
      state->nominal.sensorHeight = [nominal[@"sensorHeight"] unsignedIntValue];
      for (int i = 0; i < 5; ++i) state->nominal.k[i] = [k[i] doubleValue];
    }
    state->properties = [device[@"iDroidLensProperties"] mutableCopy];'''),
])
for name,dest in [("camera_nominal.go","tools/fwprep"),("camera_nominal_test.go","tools/fwprep"),
                  ("camera_geometry.h","guest/camera"),("camera_geometry_test.c","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# The preceding graphics-stage alignment patch already fixes explicit
# tight-last-row strides and one-row buffers. Extend its fallback only for
# an omitted stride when neither ordinary alignment fits the known format.
edit("kernel/iosurface.cpp",[
    ('#include "iosurface.h"', '#include "iosurface.h"\n#include "camera_linear_layout.h"'),
    ('''  return layout_at(p, kRowAlign);
}''',
     '''  Props compact = p;
  if (layout_at(p, kRowAlign)) return true;
  if (!compact.plane_count && !compact.bytes_per_row &&
      compact.element_width <= 1 && compact.element_height <= 1) {
    const uint64_t bytes = compact.pixel_format == 0x52474241 ? 4 :
                           compact.pixel_format == 0x41303038 ? 1 : 0;
    if (bytes && (!compact.bytes_per_element || compact.bytes_per_element == bytes) &&
        infer_camera_linear_stride(compact.width, compact.height, bytes,
                                   compact.alloc_size, compact.bytes_per_row) &&
        layout_at(compact, kRowAlign)) {
      p = compact;
      return true;
    }
  }
  return false;
}'''),
])
edit("tests/host/iosurfacetest.cpp",[
    ('  test_gpu_lock_errors();', '''  for (uint32_t alignment : {64u,256u}) {
    gpu::g_rows = alignment;
    iosurface::Props p{};
    p.width = 514; p.height = 514; p.pixel_format = 0x52474241; p.alloc_size = 0x105028;
    check(iosurface::layout(p) && p.bytes_per_row == 2080 &&
          p.alloc_size == vm::round_up(2080ull * 514), "Vivo RGBA omitted pitch exact span");
    p = {}; p.width = 514; p.height = 514; p.pixel_format = 0x52474241; p.alloc_size = 0x105027;
    check(!iosurface::layout(p), "Vivo RGBA omitted pitch one byte short rejected");
  }
  gpu::g_rows = 64;
  test_gpu_lock_errors();'''),
])
for name,dest in [("camera_linear_layout.h","kernel"),("camera_linear_layout_test.cpp","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)


# During a size change the display thread uses the previous Java layout
# until its posted callback runs. Never stretch a new buffer into an old
# aspect ratio. Keep the existing watch case projection unchanged.
edit("app/src/dev/idroid/panel/DisplayLink.java",[
    ("int width, int height, boolean on) {\n        if (view == owner) setPanel(left, top, width, height, on);",
     "int width, int height, boolean on, boolean preserveAspect) {\n        if (view == owner) setPanel(left, top, width, height, on, preserveAspect);"),
    ("private static native void setPanel(int left, int top, int width, int height, boolean on);",
     "private static native void setPanel(int left, int top, int width, int height, boolean on, boolean preserveAspect);"),
])
edit("app/src/dev/idroid/panel/PanelView.java",[
    ("DisplayLink.panel(this, l, t, w, h, panelOn);",
     "DisplayLink.panel(this, l, t, w, h, panelOn, !watch);"),
])
edit("app/jni/display.c",[
    ("static int g_left, g_top, g_width, g_height;  // the panel's rectangle on the surface",
     '''#include "display_aspect.h"
static int g_left, g_top, g_width, g_height;  // the panel's rectangle on the surface
static int g_preserve_aspect;'''),
    ("    ARect dest = {g_left, g_top, g_left + g_width, g_top + g_height};\n    if (g_width > 0 && g_height > 0)",
     '''    struct IDroidAspectRect fitted = idroid_display_aspect(g_left, g_top, g_width, g_height,
                                                         width, height, g_preserve_aspect);
    ARect dest = {fitted.left, fitted.top, fitted.right, fitted.bottom};
    if (fitted.right > fitted.left && fitted.bottom > fitted.top)'''),
    ("jint width, jint height, jboolean on) {",
     "jint width, jint height, jboolean on, jboolean preserveAspect) {"),
    ("  g_left = left, g_top = top, g_width = width, g_height = height;\n  g_shown = on;",
     "  g_left = left, g_top = top, g_width = width, g_height = height;\n  g_preserve_aspect = preserveAspect;\n  g_shown = on;"),
    ("      ARect dest = {g_left, g_top, g_left + g_width, g_top + g_height};\n      ASurfaceTransaction_setGeometry(t, g_layer->control, &source, &dest, ANATIVEWINDOW_TRANSFORM_IDENTITY);",
     '''      struct IDroidAspectRect fitted = idroid_display_aspect(g_left, g_top, g_width, g_height,
                                                           g_frame_width, g_frame_height, g_preserve_aspect);
      ARect dest = {fitted.left, fitted.top, fitted.right, fitted.bottom};
      if (fitted.right > fitted.left && fitted.bottom > fitted.top)
        ASurfaceTransaction_setGeometry(t, g_layer->control, &source, &dest, ANATIVEWINDOW_TRANSFORM_IDENTITY);'''),
])
for name,dest in [("display_aspect.h","app/jni"),("display_aspect_test.c","tests/host")]:
    p=src/dest/name
    if p.exists(): raise RuntimeError(f"refuse overwrite {p}")
    shutil.copyfile(here/name,p)
