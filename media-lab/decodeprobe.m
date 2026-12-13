// SPDX-License-Identifier: GPL-3.0-or-later
#import <Foundation/Foundation.h>
#import <AVFoundation/AVFoundation.h>
#import <VideoToolbox/VideoToolbox.h>
#include <stdio.h>
#include <stdint.h>
#include <unistd.h>
#include <dlfcn.h>

static NSDictionary* decoder_spec(BOOL software){
 if(!software)return nil;
 // Resolve the real VideoToolbox export at runtime: SDKs differ in
 // availability. Never report software selection if the key is absent.
 const CFStringRef* key=dlsym(RTLD_DEFAULT,"kVTVideoDecoderSpecification_EnableHardwareAcceleratedVideoDecoder");
 if(!key||!*key)return nil;
 return @{(__bridge NSString*)*key:@NO};
}
static void report_decoder(VTDecompressionSessionRef s){
 const CFStringRef* key=dlsym(RTLD_DEFAULT,"kVTDecompressionPropertyKey_UsingHardwareAcceleratedVideoDecoder");
 if(!key||!*key){puts("Decoder hardware mode unknown");return;}
 CFTypeRef value=NULL;
 OSStatus err=VTSessionCopyProperty(s,*key,kCFAllocatorDefault,&value);
 if(!err&&value&&CFGetTypeID(value)==CFBooleanGetTypeID())
   printf("Decoder hardware accelerated=%d\n",CFBooleanGetValue(value));
 else printf("Decoder hardware mode unavailable status=%d\n",(int)err);
 if(value)CFRelease(value);
}

static unsigned frames,distinct;
static uint64_t previous;
static OSStatus failure;
static void decoded(void* ref,void* source,OSStatus status,VTDecodeInfoFlags flags,
                    CVImageBufferRef image,CMTime time,CMTime duration){
 if(status){failure=status;return;}
 if(!image)return;
 if(CVPixelBufferLockBaseAddress(image,kCVPixelBufferLock_ReadOnly)!=kCVReturnSuccess){failure=-1;return;}
 size_t w=CVPixelBufferGetWidth(image),h=CVPixelBufferGetHeight(image);
 const uint8_t* bytes=CVPixelBufferGetBaseAddressOfPlane(image,0);
 size_t stride=CVPixelBufferGetBytesPerRowOfPlane(image,0);
 uint64_t hash=1469598103934665603ULL;
 if(bytes&&w==320&&h==180&&stride>=w){
  for(size_t y=0;y<h;y+=4)for(size_t x=0;x<w;x+=4)hash=(hash^bytes[y*stride+x])*1099511628211ULL;
  if(!frames||hash!=previous)++distinct;
  previous=hash;++frames;
 }else failure=-2;
 CVPixelBufferUnlockBaseAddress(image,kCVPixelBufferLock_ReadOnly);
}
int main(int argc,char** argv){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);
 BOOL software=argc==3&&!strcmp(argv[2],"software");
 if(argc==3&&(!strcmp(argv[2],"boot")||software)) {
  // Codec services are demand-launched; do not make decoding depend on SpringBoard.
  // The actual service lookup and decoded frame checks remain mandatory.
  puts("booted guest media probe starting");
 }else if(argc!=2)return 2;
 NSDictionary* spec=decoder_spec(software);
 if(software&&!spec){puts("Software decoder specification is unavailable");return 1;}
 printf("Decoder selection: %s\n",software?"software requested":"native default");
 NSString* path=[NSString stringWithUTF8String:argv[1]];
 NSError* statError=nil;
 NSDictionary* fileInfo=[[NSFileManager defaultManager] attributesOfItemAtPath:path error:&statError];
 printf("MP4 fixture %s bytes=%llu\n",argv[1],[fileInfo[NSFileSize] unsignedLongLongValue]);
 if(!fileInfo||![fileInfo[NSFileSize] unsignedLongLongValue]){NSLog(@"Fixture unavailable: %@",statError);return 1;}
 puts("AVURLAsset create begin");
 AVURLAsset* asset=[AVURLAsset URLAssetWithURL:[NSURL fileURLWithPath:path] options:nil];
 puts("AVURLAsset create end");
 dispatch_semaphore_t loaded=dispatch_semaphore_create(0);
 puts("AVAsset async track request begin");
 [asset loadValuesAsynchronouslyForKeys:@[@"tracks"] completionHandler:^{puts("AVAsset async completion");dispatch_semaphore_signal(loaded);}];
 puts("AVAsset async track request returned");
 if(dispatch_semaphore_wait(loaded,dispatch_time(DISPATCH_TIME_NOW,30*NSEC_PER_SEC))){puts("AVAsset tracks timed out");return 1;}
 NSError* tracksError=nil;
 if([asset statusOfValueForKey:@"tracks" error:&tracksError]!=AVKeyValueStatusLoaded){NSLog(@"AVAsset track load failed: %@",tracksError);return 1;}
 puts("AVAsset tracks loaded");
 NSArray<AVAssetTrack*>* tracks=[asset tracksWithMediaType:AVMediaTypeVideo];
 if(!tracks.count){puts("No video track");return 1;}
 NSError* error=nil;AVAssetReader* reader=[[AVAssetReader alloc] initWithAsset:asset error:&error];
 AVAssetReaderTrackOutput* out=[[AVAssetReaderTrackOutput alloc] initWithTrack:tracks[0] outputSettings:nil];
 if(!reader||![reader canAddOutput:out]){NSLog(@"Reader error %@",error);return 1;}
 puts("AVAssetReader start begin");
 [reader addOutput:out];if(![reader startReading]){NSLog(@"Start error %@",reader.error);return 1;}
 VTDecompressionSessionRef session=NULL;
 NSDictionary* attrs=@{(__bridge NSString*)kCVPixelBufferPixelFormatTypeKey:@(kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)};
 VTDecompressionOutputCallbackRecord cb={decoded,NULL};
 puts("AVAssetReader started");
 int samples=0,markers=0;CMSampleBufferRef sample;
 while(samples<72&&(sample=[out copyNextSampleBuffer])){
  CMItemCount count=CMSampleBufferGetNumSamples(sample);
  CMFormatDescriptionRef fmt0=CMSampleBufferGetFormatDescription(sample);
  size_t bytes=CMSampleBufferGetTotalSampleSize(sample);
  if(!count&&!bytes&&!fmt0){
   // CoreMedia emits zero-sample marker buffers for edit-list gaps and
   // duration boundaries. They are not compressed video access units.
   printf("Native empty sample marker %d status=%ld\n",++markers,(long)reader.status);
   CFRelease(sample);
   if(markers>128){puts("Excessive empty sample markers");return 1;}
   continue;
  }
  if(!fmt0||count<=0||!bytes||!CMSampleBufferGetDataBuffer(sample)){
   printf("Invalid compressed sample format=%p count=%ld bytes=%zu status=%ld\n",fmt0,(long)count,bytes,(long)reader.status);
   CFRelease(sample);return 1;
  }
  if(!session){
   CMFormatDescriptionRef fmt=CMSampleBufferGetFormatDescription(sample);
   if(!fmt){puts("Missing compressed sample format");CFRelease(sample);return 1;}
   FourCharCode codec=CMFormatDescriptionGetMediaSubType(fmt);
   CMVideoDimensions dim=CMVideoFormatDescriptionGetDimensions(fmt);
   printf("Compressed sample codec=%08x size=%d x %d\n",(unsigned)codec,dim.width,dim.height);
   if(codec!=kCMVideoCodecType_H264||dim.width!=320||dim.height!=180){CFRelease(sample);return 1;}
   OSStatus s=VTDecompressionSessionCreate(NULL,fmt,(__bridge CFDictionaryRef)spec,(__bridge CFDictionaryRef)attrs,&cb,&session);
   if(s||!session){printf("VT create status %d\n",(int)s);CFRelease(sample);return 1;}
   report_decoder(session);
  }
  OSStatus s=VTDecompressionSessionDecodeFrame(session,sample,0,NULL,NULL);
  CFRelease(sample);++samples;
  if(s){printf("VT decode status %d\n",(int)s);failure=s;break;}
  VTDecompressionSessionWaitForAsynchronousFrames(session);
  if(failure)break;
 }
 if(session){VTDecompressionSessionFinishDelayedFrames(session);VTDecompressionSessionWaitForAsynchronousFrames(session);VTDecompressionSessionInvalidate(session);CFRelease(session);}
 printf("VideoToolbox compressed samples=%d decoded frames=%u distinct consecutive hashes=%u status=%d markers=%d reader=%ld\n",samples,frames,distinct,(int)failure,markers,(long)reader.status);
 if(failure||frames<24||distinct<12)return 1;
 puts("done");return 0;
}}
