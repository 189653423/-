// SPDX-License-Identifier: GPL-3.0-or-later
#import <UIKit/UIKit.h>
#import <ARKit/ARKit.h>
#import <AVFoundation/AVFoundation.h>
#import <CoreVideo/CoreVideo.h>
#include <math.h>
#include <stdio.h>

@interface ARProbeController : UIViewController <ARSessionDelegate>
@property(nonatomic,strong) ARSCNView *preview;
@property(nonatomic,strong) UITextView *status;
@property(nonatomic,strong) NSMutableArray *events;
@property(nonatomic,strong) UIButton *start;
@property(nonatomic,strong) UIButton *orientation;
@property(nonatomic,strong) UIButton *basicWorld;
@property(nonatomic,strong) ARSession *diagnosticSession;
@property(nonatomic) BOOL detectPlanes;
@property(nonatomic,strong) UIButton *stop;
@property(nonatomic) BOOL running, world, failed, interrupted;
@property(nonatomic) NSUInteger frames, tracked, bad, stale, planes, maxFeatures;
@property(nonatomic) NSTimeInterval previous;
@property(nonatomic) simd_float3 origin;
@property(nonatomic) BOOL haveOrigin;
@property(nonatomic) float displacement;
@property(nonatomic) NSUInteger generation;
@end

@implementation ARProbeController
- (void)viewDidLoad {
    [super viewDidLoad];
    self.view.backgroundColor=UIColor.systemBackgroundColor;
    // No ARSCNView is constructed in this diagnostic.
    // Headless ARSession: isolate ARKit from the SceneKit rendering path.
    self.diagnosticSession=[ARSession new];
    self.diagnosticSession.delegate=self;
    self.diagnosticSession.delegateQueue=dispatch_get_main_queue();
    self.status=[UITextView new];
    self.status.editable=NO;
    self.status.font=[UIFont monospacedSystemFontOfSize:12 weight:UIFontWeightRegular];
    self.status.text=@"iDroid ARKit probe\nGrant camera permission. Use a textured, well-lit room. Move sideways about 30 cm, then return; rotate and look at a flat surface. Run orientation and world modes separately.";
    self.start=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.start setTitle:@"World tracking (6DoF)" forState:UIControlStateNormal];
    [self.start addTarget:self action:@selector(startWorld) forControlEvents:UIControlEventTouchUpInside];
    self.orientation=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.orientation setTitle:@"Orientation only (3DoF)" forState:UIControlStateNormal];
    [self.orientation addTarget:self action:@selector(startOrientation) forControlEvents:UIControlEventTouchUpInside];
    self.stop=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.stop setTitle:@"Stop and share report" forState:UIControlStateNormal];
    [self.stop addTarget:self action:@selector(stopRun) forControlEvents:UIControlEventTouchUpInside];
    self.basicWorld=[UIButton buttonWithType:UIButtonTypeSystem];
    [self.basicWorld setTitle:@"6DoF without plane detection" forState:UIControlStateNormal];
    [self.basicWorld addTarget:self action:@selector(startBasicWorld) forControlEvents:UIControlEventTouchUpInside];
    UIStackView *stack=[[UIStackView alloc] initWithArrangedSubviews:@[self.start,self.basicWorld,self.orientation,self.stop,self.status]];
    stack.axis=UILayoutConstraintAxisVertical;
    stack.spacing=6;
    stack.translatesAutoresizingMaskIntoConstraints=NO;
    [self.view addSubview:stack];
    UILayoutGuide *safe=self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[
        [stack.topAnchor constraintEqualToAnchor:safe.topAnchor],
        [stack.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor],
        [stack.leadingAnchor constraintEqualToAnchor:safe.leadingAnchor constant:8],
        [stack.trailingAnchor constraintEqualToAnchor:safe.trailingAnchor constant:-8]
    ]];
    self.events=[NSMutableArray new];
}
- (void)addEvent:(NSDictionary *)event {
    if(self.events.count<3000)[self.events addObject:event];
    NSData *line=[NSJSONSerialization dataWithJSONObject:event options:0 error:NULL];
    if(line){fprintf(stderr,"IDROID_AR_PROBE %s\n",[[[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding] UTF8String]);fflush(stderr);}
}
- (void)startWorld { if(!self.running){self.detectPlanes=YES;[self requestRun:YES];} }
- (void)startBasicWorld { if(!self.running){self.detectPlanes=NO;[self requestRun:YES];} }
- (void)startOrientation { if(!self.running){self.detectPlanes=NO;[self requestRun:NO];} }
- (void)requestRun:(BOOL)world {
    if(self.running)return;
    self.start.enabled=NO;self.orientation.enabled=NO;self.basicWorld.enabled=NO;
    [AVCaptureDevice requestAccessForMediaType:AVMediaTypeVideo completionHandler:^(BOOL granted){
        dispatch_async(dispatch_get_main_queue(), ^{
            if(!granted){
                self.status.text=@"Camera permission denied.";
                self.start.enabled=YES;self.orientation.enabled=YES;self.basicWorld.enabled=YES;
                return;
            }
            [self beginRun:world];
        });
    }];
}
- (void)beginRun:(BOOL)world {
    self.world=world;self.failed=NO;self.interrupted=NO;self.frames=0;self.tracked=0;
    self.bad=0;self.stale=0;self.planes=0;self.maxFeatures=0;self.previous=0;
    self.haveOrigin=NO;self.displacement=0;self.generation++;
    self.events=[NSMutableArray new];
    BOOL supported=world?[ARWorldTrackingConfiguration isSupported]:[AROrientationTrackingConfiguration isSupported];
    NSArray<ARVideoFormat *> *formats=world?[ARWorldTrackingConfiguration supportedVideoFormats]:[AROrientationTrackingConfiguration supportedVideoFormats];
    NSMutableArray *video=[NSMutableArray new];
    for(ARVideoFormat *f in formats)[video addObject:@{@"w":@(f.imageResolution.width),@"h":@(f.imageResolution.height),@"fps":@(f.framesPerSecond)}];
    [self addEvent:@{@"event":@"capabilities",@"world":@(world),@"planeDetection":@(self.detectPlanes),@"supported":@(supported),@"formats":video}];
    if(!supported){
        self.status.text=@"Requested AR configuration is unsupported. Stop and share to export.";
        self.start.enabled=YES;self.orientation.enabled=YES;self.basicWorld.enabled=YES;
        return;
    }
    ARConfiguration *cfg;
    if(world){
        ARWorldTrackingConfiguration *w=[ARWorldTrackingConfiguration new];
        w.planeDetection=self.detectPlanes?(ARPlaneDetectionHorizontal|ARPlaneDetectionVertical):ARPlaneDetectionNone;
        cfg=w;
    }else cfg=[AROrientationTrackingConfiguration new];
    self.running=YES;
    self.status.text=@"Running. Move slowly sideways, rotate, then point at a flat surface.";
    [self addEvent:@{@"event":@"start",@"world":@(world),@"planes":@(self.detectPlanes)}];
    [self.diagnosticSession runWithConfiguration:cfg options:ARSessionRunOptionResetTracking|ARSessionRunOptionRemoveExistingAnchors];
    NSUInteger generation=self.generation;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,30*NSEC_PER_SEC),dispatch_get_main_queue(),^{
        if(self.running&&self.generation==generation)[self finishRun];
    });
}
- (void)session:(ARSession *)session didUpdateFrame:(ARFrame *)frame {
    (void)session;
    if(!self.running)return;
    self.frames++;
    matrix_float3x3 k=frame.camera.intrinsics;
    matrix_float4x4 p=frame.camera.transform;
    simd_float3 translation={p.columns[3].x,p.columns[3].y,p.columns[3].z};
    BOOL valid=isfinite(frame.timestamp)&&frame.timestamp>0&&frame.capturedImage!=NULL;
    for(int col=0;col<3;col++)for(int row=0;row<3;row++)valid=valid&&isfinite(k.columns[col][row]);
    for(int col=0;col<4;col++)for(int row=0;row<4;row++)valid=valid&&isfinite(p.columns[col][row]);
    valid=valid&&k.columns[0].x>0&&k.columns[1].y>0&&k.columns[2].x>0&&k.columns[2].y>0;
    if(!valid)self.bad++;
    if(self.frames>1&&frame.timestamp<=self.previous)self.stale++;
    self.previous=frame.timestamp;
    BOOL normal=frame.camera.trackingState==ARTrackingStateNormal;
    if(valid&&normal){
        self.tracked++;
        if(!self.haveOrigin){self.origin=translation;self.haveOrigin=YES;}
        self.displacement=fmaxf(self.displacement,simd_distance(translation,self.origin));
    }
    self.maxFeatures=MAX(self.maxFeatures,frame.rawFeaturePoints.count);
    if(self.frames%15==1){
        NSMutableArray *matrix=[NSMutableArray new],*pose=[NSMutableArray new];
        if(valid){
            for(int col=0;col<3;col++)for(int row=0;row<3;row++)[matrix addObject:@(k.columns[col][row])];
            for(int col=0;col<4;col++)for(int row=0;row<4;row++)[pose addObject:@(p.columns[col][row])];
        }
        [self addEvent:@{@"event":@"frame",@"index":@(self.frames),@"timestamp":isfinite(frame.timestamp)?@(frame.timestamp):NSNull.null,
            @"state":@(frame.camera.trackingState),@"reason":@(frame.camera.trackingStateReason),@"valid":@(valid),
            @"intrinsicsColumnMajor":matrix,@"transformColumnMajor":pose,@"features":@(frame.rawFeaturePoints.count),
            @"imageW":@(frame.capturedImage?CVPixelBufferGetWidth(frame.capturedImage):0),
            @"imageH":@(frame.capturedImage?CVPixelBufferGetHeight(frame.capturedImage):0)}];
        self.status.text=[NSString stringWithFormat:@"Frames %lu; normal %lu; invalid %lu; stale %lu\nPlanes %lu; features %lu\nReported displacement %.3f m\nTracking state %ld / reason %ld",
            (unsigned long)self.frames,(unsigned long)self.tracked,(unsigned long)self.bad,(unsigned long)self.stale,
            (unsigned long)self.planes,(unsigned long)self.maxFeatures,self.displacement,(long)frame.camera.trackingState,(long)frame.camera.trackingStateReason];
    }
}
- (void)session:(ARSession *)session didAddAnchors:(NSArray<ARAnchor *> *)anchors {
    (void)session;
    if(!self.running)return;
    for(ARAnchor *a in anchors)if([a isKindOfClass:ARPlaneAnchor.class])self.planes++;
}
- (void)session:(ARSession *)session didFailWithError:(NSError *)error {
    (void)session;
    if(!self.running)return;
    self.failed=YES;
    [self addEvent:@{@"event":@"failure",@"domain":error.domain,@"code":@(error.code),@"description":error.localizedDescription}];
    [self finishRun];
}
- (void)sessionWasInterrupted:(ARSession *)session {
    (void)session;
    if(!self.running)return;
    self.interrupted=YES;
    [self addEvent:@{@"event":@"interrupted"}];
}
- (void)finishRun {
    if(self.running){self.running=NO;[self.diagnosticSession pause];}
    self.start.enabled=YES;self.orientation.enabled=YES;self.basicWorld.enabled=YES;
    [self addEvent:@{@"event":@"summary",@"world":@(self.world),@"frames":@(self.frames),
        @"normal":@(self.tracked),@"invalid":@(self.bad),@"stale":@(self.stale),
        @"planes":@(self.planes),@"features":@(self.maxFeatures),@"reportedDisplacementM":@(self.displacement),
        @"failed":@(self.failed),@"interrupted":@(self.interrupted),@"physicalAccuracyVerified":@NO}];
    self.status.text=[self.status.text stringByAppendingString:@"\nFinished. Stop and share report. Reported displacement is not an independent accuracy measurement."];
}
- (void)stopRun {
    if(self.running)[self finishRun];
    if(!self.events.count)return;
    NSError *err=nil;
    NSData *data=[NSJSONSerialization dataWithJSONObject:@{@"schema":@"idroid.guest-ar-probe/1",@"events":self.events} options:NSJSONWritingPrettyPrinted error:&err];
    NSURL *url=[[[NSFileManager defaultManager] URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject URLByAppendingPathComponent:self.world?@"idroid-ar-world.json":@"idroid-ar-orientation.json"];
    if(!data||![data writeToURL:url options:NSDataWritingAtomic error:&err]){
        self.status.text=err.localizedDescription?:@"Cannot save report";
        return;
    }
    UIActivityViewController *share=[[UIActivityViewController alloc] initWithActivityItems:@[url] applicationActivities:nil];
    share.popoverPresentationController.sourceView=self.stop;
    share.popoverPresentationController.sourceRect=self.stop.bounds;
    [self presentViewController:share animated:YES completion:nil];
}
@end
@interface ProbeDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation ProbeDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application;(void)options;
    self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController=[ARProbeController new];
    [self.window makeKeyAndVisible];
    return YES;
}
@end
int main(int argc,char **argv){
    @autoreleasepool { return UIApplicationMain(argc,argv,nil,NSStringFromClass(ProbeDelegate.class)); }
}
