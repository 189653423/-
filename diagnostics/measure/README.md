# Measure / AR compatibility investigation

Measure is not fixed. The original guest application must stay intact. The source already has a Camera2 NV12 bridge and CoreMotion event transport. It does not contain a dedicated ARKit adaptation. The camera provider currently rebases the first image timestamp to its arrival on the guest host clock and only provides PortType/YCbCr metadata. Camera capture time, IMU time, calibrated intrinsics, crop/orientation and camera-to-IMU calibration must agree for visual-inertial odometry. Missing or unsupported hardware services remain possible; no specific ARKit crash is present in the supplied logs.

`arprobe.m` reports world-tracking support, frame delivery, timestamps, calibration validity, tracking state and plane detection using public ARKit APIs. It requires a real guest with camera permission; a command-line process denied camera access is an inconclusive environment result, not a proof of broken ARKit.

First validate original ARKit with corrected camera metadata/timing. If that path is not viable, evaluate an Android tracking provider through the real ARKit session interface. ARCore's official device list does not explicitly name Vivo X100 Ultra / V2366; do not assume support. An open-source visual-inertial tracker is another candidate, subject to calibration and performance tests.

Acceptance: stock Measure measures 10, 50 and 100 cm objects in multiple orientations, follows anchors when camera moves, reports lost tracking honestly, and does not invent distances or require a LiDAR sensor. No APK compilation is authorized by this change.
