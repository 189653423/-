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
        return finite(k,5) && k[0]>0 && k[1]>0;
    }
    static boolean rotationValid(float[] q) {
        if (!finite(q,4)) return false;
        double norm=0;
        for(float value:q) norm+=(double)value*value;
        return Math.abs(norm-1)<0.02;
    }
}
