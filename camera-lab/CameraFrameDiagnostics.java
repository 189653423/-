// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import android.hardware.camera2.CaptureResult;
import android.hardware.camera2.TotalCaptureResult;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;
import java.util.Arrays;

/** Per-client, camera-handler confined diagnostics. Capture results may be
 * delivered before or after their images. Keep a bounded recent history.
 * These are reported sensor-space values, not verified output intrinsics. */
final class CameraFrameDiagnostics {
    private static final class Frame {
        final int width,height,rotation;
        final boolean realtime;
        final long received;
        Frame(int w,int h,int r,boolean rt) {
            width=w;height=h;rotation=r;realtime=rt;
            received=SystemClock.elapsedRealtimeNanos();
        }
    }
    private long nextSample, nextLog;
    private final CameraFramePair<Frame,TotalCaptureResult> pairs=
        new CameraFramePair<>(16,this::matched);

    void frame(long timestamp,int width,int height,int rotation,boolean realtime) {
        long now=SystemClock.elapsedRealtimeNanos();
        if(now<nextSample) return;
        nextSample=now+1_000_000_000L;
        pairs.frame(timestamp,new Frame(width,height,rotation,realtime));
    }
    void result(TotalCaptureResult result) {
        Long timestamp=result.get(CaptureResult.SENSOR_TIMESTAMP);
        if(timestamp!=null) pairs.result(timestamp,result);
    }
    private void matched(long ts,Frame f,TotalCaptureResult r) {
        long now=SystemClock.elapsedRealtimeNanos();
        if(now<nextLog) return;
        nextLog=now+1_000_000_000L;
        try {
            StringBuilder s=new StringBuilder("AR frame diagnostic: timestamp=").append(ts)
                .append(" image=").append(f.width).append('x').append(f.height)
                .append(" softwareRotation=").append(f.rotation)
                .append(" ageAtImageNs=").append(f.realtime && ts<=f.received ? Long.toString(f.received-ts):"unknown")
                .append(" crop=").append(r.get(CaptureResult.SCALER_CROP_REGION))
                .append(" focal=").append(r.get(CaptureResult.LENS_FOCAL_LENGTH))
                .append(" exposureNs=").append(r.get(CaptureResult.SENSOR_EXPOSURE_TIME))
                .append(" rollingShutterNs=").append(r.get(CaptureResult.SENSOR_ROLLING_SHUTTER_SKEW))
                .append(" videoStabilization=").append(r.get(CaptureResult.CONTROL_VIDEO_STABILIZATION_MODE))
                .append(" opticalStabilization=").append(r.get(CaptureResult.LENS_OPTICAL_STABILIZATION_MODE));
            if(Build.VERSION.SDK_INT>=23) {
                float[] k=r.get(CaptureResult.LENS_INTRINSIC_CALIBRATION);
                s.append(" rawIntrinsics=").append(k==null?"unavailable":Arrays.toString(k))
                 .append(" rawIntrinsicsUsable=").append(ArCalibration.intrinsicsValid(k));
            }
            if(Build.VERSION.SDK_INT>=28)
                s.append(" distortionMode=").append(r.get(CaptureResult.DISTORTION_CORRECTION_MODE))
                 .append(" physicalCamera=").append(r.get(CaptureResult.LOGICAL_MULTI_CAMERA_ACTIVE_PHYSICAL_ID));
            if(Build.VERSION.SDK_INT>=30)
                s.append(" zoomRatio=").append(r.get(CaptureResult.CONTROL_ZOOM_RATIO));
            if(Build.VERSION.SDK_INT>=31)
                s.append(" halRotation=").append(r.get(CaptureResult.SCALER_ROTATE_AND_CROP));
            Log.i("iDroidCamera",s.append(" outputIntrinsicsVerified=false").toString());
        } catch(RuntimeException e) {
            // Diagnostics must not interrupt frame delivery on vendor HALs.
            Log.w("iDroidCamera","Capture metadata unavailable",e);
        }
    }
}
