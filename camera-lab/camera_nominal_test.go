// SPDX-License-Identifier: GPL-3.0-or-later
package main
import (
    "encoding/json"
    "testing"
    "github.com/blacktop/go-plist"
)
func TestCameraNominalProfileFromActualVivoValues(t *testing.T) {
    var lenses map[string]cameraLens
    raw := `{"Back Camera":{"width":4096,"height":3072,"arCalibration":{"rawIntrinsics":[2709.375,2709.375,2048,1536,0],"activeArray":[0,0,4096,3072],"preCorrectionArray":[0,0,4096,3072],"sensorOrientation":90,"distortion":[0,0,0,0,0]}},"Front Camera":{"width":4080,"height":3072,"arCalibration":{"rawIntrinsics":[2843.7502,2843.7502,0,0,0],"activeArray":[0,0,4080,3072],"preCorrectionArray":[0,0,4080,3072],"sensorOrientation":270,"distortion":[0,0,0,0,0]}}}`
    if err:=json.Unmarshal([]byte(raw),&lenses);err!=nil { t.Fatal(err) }
    var devices []any
    for _,name:=range []string{"Back Camera","Front Camera"} {
        devices=append(devices,map[string]any{"uniqueName":name,"MultiStream":map[string]any{"AVCaptureSessionPresets":map[string]any{"Photo":map[string]any{},"Video":map[string]any{}}}})
    }
    original,err:=plist.Marshal(map[string]any{"AVCaptureDevices":devices},plist.BinaryFormat)
    if err!=nil {t.Fatal(err)}
    encoded,err:=configureCameraProfile(original,lenses)
    if err!=nil {t.Fatal(err)}
    var profile map[string]any
    if _,err:=plist.Unmarshal(encoded,&profile);err!=nil {t.Fatal(err)}
    ds:=profile["AVCaptureDevices"].([]any)
    back:=ds[0].(map[string]any)
    front:=ds[1].(map[string]any)
    nominal:=back["iDroidNominalCalibration"].(map[string]any)
    if nominal["nominalOnly"]!=true || nominal["sensorWidth"]!=uint64(4096) || nominal["sensorHeight"]!=uint64(3072) {t.Fatal(nominal)}
    if _,ok:=front["iDroidNominalCalibration"];ok {t.Fatal("invalid front calibration advertised")}
    lens:=lenses["Back Camera"]
    lens.ARCalibration.RawIntrinsics[2]=0
    if nominalCameraProfile("Back Camera",lens.ARCalibration)!=nil {t.Fatal("zero center accepted")}
    lens.ARCalibration.RawIntrinsics[2]=2048
    lens.ARCalibration.Distortion[0]=0.1
    if nominalCameraProfile("Back Camera",lens.ARCalibration)!=nil {t.Fatal("nonzero distortion accepted")}
    lens.ARCalibration.Distortion[0]=0
    lens.ARCalibration.PreCorrectionArray[2]=4000
    if nominalCameraProfile("Back Camera",lens.ARCalibration)!=nil {t.Fatal("ambiguous array accepted")}
}
