// SPDX-License-Identifier: GPL-3.0-or-later
#import <Foundation/Foundation.h>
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
static uint32_t word(const uint8_t* p){return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];}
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
 NSError* fileError=nil;
 NSData* file=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[1]] options:0 error:&fileError];
 printf("Raw fixture %s bytes=%zu\n",argv[1],(size_t)file.length);
 if(file.length<16||file.length>16*1024*1024){NSLog(@"Bad fixture file: %@",fileError);return 1;}
 const uint8_t* p=file.bytes;size_t left=file.length;
 if(memcmp(p,"IDH1",4))return 1;
 size_t ns=word(p+4),np=word(p+8),count=word(p+12);
 p+=16;left-=16;
 if(!ns||!np||ns+np>left||!count||count>1000)return 1;
 const uint8_t* sets[]={p,p+ns};size_t lens[]={ns,np};
 CMVideoFormatDescriptionRef fmt=NULL;
 puts("Creating H264 format description");
 OSStatus err=CMVideoFormatDescriptionCreateFromH264ParameterSets(NULL,2,sets,lens,4,&fmt);
 if(err||!fmt){printf("format status %d\n",(int)err);return 1;}
 p+=ns+np;left-=ns+np;
 VTDecompressionSessionRef session=NULL;
 NSDictionary* attrs=@{(__bridge NSString*)kCVPixelBufferPixelFormatTypeKey:@(kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange)};
 VTDecompressionOutputCallbackRecord cb={decoded,NULL};
 puts("Creating VideoToolbox session");
 err=VTDecompressionSessionCreate(NULL,fmt,(__bridge CFDictionaryRef)spec,(__bridge CFDictionaryRef)attrs,&cb,&session);
 if(err||!session){printf("VT create status %d\n",(int)err);CFRelease(fmt);return 1;}
 puts("VideoToolbox session created");report_decoder(session);
 for(size_t i=0;i<count&&i<72;i++){
  if(i==0)puts("Submitting first compressed access unit");
  if(left<4){failure=-3;break;}
  size_t n=word(p);p+=4;left-=4;
  if(!n||n>left){failure=-4;break;}
  CMBlockBufferRef block=NULL;CMSampleBufferRef sample=NULL;
  err=CMBlockBufferCreateWithMemoryBlock(NULL,NULL,n,kCFAllocatorDefault,NULL,0,n,0,&block);
  if(!err)err=CMBlockBufferReplaceDataBytes(p,block,0,n);
  CMSampleTimingInfo timing={CMTimeMake(1,24),CMTimeMake(i,24),kCMTimeInvalid};
  if(!err)err=CMSampleBufferCreateReady(NULL,block,fmt,1,1,&timing,1,&n,&sample);
  if(!err)err=VTDecompressionSessionDecodeFrame(session,sample,0,NULL,NULL);
  if(sample)CFRelease(sample);if(block)CFRelease(block);
  if(err){failure=err;break;}
  VTDecompressionSessionWaitForAsynchronousFrames(session);
  if(failure)break;p+=n;left-=n;
 }
 VTDecompressionSessionFinishDelayedFrames(session);VTDecompressionSessionWaitForAsynchronousFrames(session);VTDecompressionSessionInvalidate(session);CFRelease(session);CFRelease(fmt);
 printf("Raw VideoToolbox decoded frames=%u distinct consecutive hashes=%u status=%d\n",frames,distinct,(int)failure);
 if(failure||frames<24||distinct<12)return 1;
 puts("done");return 0;
}}
