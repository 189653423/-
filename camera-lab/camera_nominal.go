// SPDX-License-Identifier: GPL-3.0-or-later
package main

import "math"

// This is a conservative factory model, not an ARKit calibration. It is
// independent of model name and is never generated from guessed values.
type cameraNominalCalibration struct {
    RawIntrinsics []float64
    Distortion []float64
    ActiveArray, PreCorrectionArray []int
    SensorOrientation *int
}

func nominalCameraProfile(name string, c *cameraNominalCalibration) map[string]any {
    if name != "Back Camera" || c == nil || c.SensorOrientation == nil || *c.SensorOrientation != 90 ||
        len(c.RawIntrinsics)!=5 || len(c.Distortion)!=5 || len(c.ActiveArray)!=4 || len(c.PreCorrectionArray)!=4 {
        return nil
    }
    for i, v := range c.ActiveArray {
        if v != c.PreCorrectionArray[i] { return nil }
    }
    w,h := c.ActiveArray[2],c.ActiveArray[3]
    if c.ActiveArray[0]!=0 || c.ActiveArray[1]!=0 || w<2 || h<2 || w>16384 || h>16384 { return nil }
    for _, v := range c.RawIntrinsics {
        if math.IsNaN(v) || math.IsInf(v,0) { return nil }
    }
    k := c.RawIntrinsics
    if k[0]<=0 || k[1]<=0 || k[2]<=0 || k[2]>=float64(w) || k[3]<=0 || k[3]>=float64(h) { return nil }
    for _, v := range c.Distortion {
        if v!=0 { return nil }
    }
    return map[string]any{"nominalOnly":true,"sensorWidth":w,"sensorHeight":h,
        "intrinsics":append([]float64(nil),k...)}
}
