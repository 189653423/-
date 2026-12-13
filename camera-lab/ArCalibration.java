// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

/** Validate reported Camera2 calibration without inventing missing coefficients. */
final class ArCalibration {
    static boolean finite(float[] values, int n) {
        if (values == null || values.length != n) return false;
        for (float value : values) if (Float.isNaN(value) || Float.isInfinite(value)) return false;
        return true;
    }
    static boolean intrinsicsValid(float[] k) {
        // A zero principal point on both axes is not a usable AR calibration.
        // Keep the raw value for diagnostics, never invent a centered substitute.
        return finite(k,5) && k[0]>0 && k[1]>0 && k[2]>0 && k[3]>0;
    }
    // Nominal static pinhole model for the exact uncropped, unrotated
    // aspect ratio only. Not a calibrated processed-frame matrix: OIS,
    // distortion and unknown vendor geometry may move the actual center.
    static double[] nominalFullFrame(float[] k,int sensorWidth,int sensorHeight,int width,int height,int rotation) {
        if(!intrinsicsValid(k) || rotation!=0 || sensorWidth<=0 || sensorHeight<=0
            || width<=0 || height<=0 || k[2]>=sensorWidth || k[3]>=sensorHeight
            || (long)sensorWidth*height!=(long)sensorHeight*width) return null;
        double scale=(double)width/sensorWidth;
        return new double[]{k[0]*scale,k[1]*scale,k[2]*scale,k[3]*scale,k[4]*scale};
    }
    static boolean rotationValid(float[] q) {
        if (!finite(q,4)) return false;
        double norm=0;
        for(float value:q) norm+=(double)value*value;
        return Math.abs(norm-1)<0.02;
    }
}
