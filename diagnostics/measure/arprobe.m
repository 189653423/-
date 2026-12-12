// SPDX-License-Identifier: GPL-3.0-or-later
// Foreground guest diagnostic, not an ARKit replacement.
// Requires actual camera permission and a booted iOS guest.
// Build: xcrun -sdk iphoneos clang -arch arm64e -miphoneos-version-min=27.0 -fobjc-arc -framework Foundation -framework ARKit -framework CoreVideo arprobe.m -o arprobe
#import <Foundation/Foundation.h>
#import <ARKit/ARKit.h>
#import <CoreVideo/CoreVideo.h>
#include <math.h>
#include <stdio.h>

@interface Probe : NSObject <ARSessionDelegate>
@property(nonatomic) NSUInteger frames, tracked, planes, invalid, stale;
@property(nonatomic) NSTimeInterval previous;
@property(nonatomic) BOOL failed;
@end

@implementation Probe
- (void)session:(ARSession *)session didFailWithError:(NSError *)error {
    (void)session;
    self.failed = YES;
    fprintf(stderr, "AR session error %s:%ld\n", error.domain.UTF8String, (long)error.code);
}
- (void)session:(ARSession *)session didUpdateFrame:(ARFrame *)frame {
    (void)session;
    self.frames++;
    if (frame.camera.trackingState == ARTrackingStateNormal) self.tracked++;
    if (self.frames > 1 && frame.timestamp <= self.previous) self.stale++;
    self.previous = frame.timestamp;
    matrix_float3x3 k = frame.camera.intrinsics;
    matrix_float4x4 pose = frame.camera.transform;
    if (!isfinite(frame.timestamp) || frame.timestamp <= 0 ||
        !isfinite(k.columns[0].x) || k.columns[0].x <= 0 ||
        !isfinite(k.columns[1].y) || k.columns[1].y <= 0 ||
        !isfinite(pose.columns[3].x) || !isfinite(pose.columns[3].y) ||
        !isfinite(pose.columns[3].z) || !frame.capturedImage) self.invalid++;
    if (self.frames % 30 == 1) {
        printf("frames=%lu tracked=%lu state=%ld reason=%ld timestamp=%.6f image=%zux%zu\n",
            (unsigned long)self.frames,(unsigned long)self.tracked,
            (long)frame.camera.trackingState,(long)frame.camera.trackingStateReason,
            frame.timestamp,frame.capturedImage ? CVPixelBufferGetWidth(frame.capturedImage) : 0,
            frame.capturedImage ? CVPixelBufferGetHeight(frame.capturedImage) : 0);
        fflush(stdout);
    }
}
- (void)session:(ARSession *)session didAddAnchors:(NSArray<ARAnchor *> *)anchors {
    (void)session;
    for (ARAnchor *anchor in anchors) if ([anchor isKindOfClass:[ARPlaneAnchor class]]) self.planes++;
}
@end

int main(void) {
    @autoreleasepool {
        if (![ARWorldTrackingConfiguration isSupported]) {
            fprintf(stderr, "ARWorldTrackingConfiguration unsupported\n");
            return 2;
        }
        Probe *probe = [Probe new];
        ARSession *session = [ARSession new];
        session.delegate = probe;
        session.delegateQueue = dispatch_get_main_queue();
        ARWorldTrackingConfiguration *cfg = [ARWorldTrackingConfiguration new];
        cfg.planeDetection = ARPlaneDetectionHorizontal | ARPlaneDetectionVertical;
        [session runWithConfiguration:cfg];
        NSDate *end = [NSDate dateWithTimeIntervalSinceNow:20];
        while (!probe.failed && [end timeIntervalSinceNow] > 0) {
            @autoreleasepool {
                [[NSRunLoop mainRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.1]];
            }
        }
        [session pause];
        printf("AR result frames=%lu tracked=%lu planes=%lu invalid=%lu stale=%lu failed=%d\n",
            (unsigned long)probe.frames,(unsigned long)probe.tracked,(unsigned long)probe.planes,
            (unsigned long)probe.invalid,(unsigned long)probe.stale,probe.failed);
        if (probe.failed || probe.invalid || probe.stale || !probe.frames || !probe.tracked) return 1;
        if (!probe.planes) return 3;
        return 0;
    }
}
