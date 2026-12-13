// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
public final class ArCalibrationTest {
    static void check(boolean ok) { if(!ok)throw new AssertionError(); }
    public static void main(String[] args) {
        check(!ArCalibration.intrinsicsValid(null));
        check(!ArCalibration.intrinsicsValid(new float[]{1,2,3,4}));
        check(!ArCalibration.intrinsicsValid(new float[]{0,2,3,4,0}));
        check(!ArCalibration.intrinsicsValid(new float[]{2,-1,3,4,0}));
        check(!ArCalibration.intrinsicsValid(new float[]{2,1,Float.NaN,4,0}));
        check(ArCalibration.intrinsicsValid(new float[]{2000,1998,1010,900,0}));
        check(!ArCalibration.rotationValid(new float[]{0,0,0,0}));
        check(!ArCalibration.rotationValid(new float[]{0,0,0,2}));
        check(!ArCalibration.rotationValid(new float[]{0,0,0,Float.POSITIVE_INFINITY}));
        check(ArCalibration.rotationValid(new float[]{0,0,0,1}));
        check(ArCalibration.rotationValid(new float[]{0,0,0.7071068f,0.7071068f}));
        check(!ArCalibration.finite(new float[]{0,Float.NEGATIVE_INFINITY,0},3));
        check(ArCalibration.finite(new float[]{0.001f,0.002f,0.003f},3));
        // Real hardware probe: static rear is centered, per-frame rear and front report zero centers.
        check(ArCalibration.intrinsicsValid(new float[]{2709.375f,2709.375f,2048,1536,0}));
        check(!ArCalibration.intrinsicsValid(new float[]{2709.375f,2709.375f,0,0,0}));
        check(!ArCalibration.intrinsicsValid(new float[]{2843.7502f,2843.7502f,0,0,0}));
        System.out.println("PASS: reported AR calibration validation, missing/nonfinite and zero optical centers rejected");
    }
}
