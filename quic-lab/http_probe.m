// SPDX-License-Identifier: GPL-3.0-or-later
// Native iOS Foundation HTTP/2 and HTTP/3 acceptance; not a proxy or
// alternative network stack. Trust only the ephemeral fixture CA, with
// normal hostname verification. A successful TCP downgrade is a failure.
#import <Foundation/Foundation.h>
#import <Security/Security.h>
#include <stdio.h>
@interface Probe : NSObject<NSURLSessionDataDelegate>
@property(nonatomic,strong) NSData *anchor;
@property(nonatomic,strong) NSMutableData *body;
@property(nonatomic,strong) NSURLSessionTaskMetrics *metrics;
@property(nonatomic,strong) NSError *error;
@property(nonatomic,strong) NSHTTPURLResponse *response;
@property(nonatomic,strong) dispatch_semaphore_t done;
@property(nonatomic) BOOL trusted;
@end
@implementation Probe
- (void)verify:(NSURLAuthenticationChallenge*)challenge completion:(void (^)(NSURLSessionAuthChallengeDisposition,NSURLCredential*))completion {
  printf("TLS challenge method=%s host=%s\n",challenge.protectionSpace.authenticationMethod.UTF8String,challenge.protectionSpace.host.UTF8String);
  if(![challenge.protectionSpace.authenticationMethod isEqualToString:NSURLAuthenticationMethodServerTrust] ||
     ![challenge.protectionSpace.host isEqualToString:@"127.0.0.1"]){
    completion(NSURLSessionAuthChallengeCancelAuthenticationChallenge,nil);return;
  }
  SecTrustRef trust=challenge.protectionSpace.serverTrust;
  SecCertificateRef cert=SecCertificateCreateWithData(NULL,(__bridge CFDataRef)self.anchor);
  BOOL ok=NO;
  if(trust&&cert){
    NSArray *anchors=@[(__bridge id)cert];
    OSStatus anchor=SecTrustSetAnchorCertificates(trust,(__bridge CFArrayRef)anchors);
    OSStatus only=anchor==errSecSuccess?SecTrustSetAnchorCertificatesOnly(trust,true):anchor;
    CFErrorRef trustError=NULL;
    ok=anchor==errSecSuccess && only==errSecSuccess && SecTrustEvaluateWithError(trust,&trustError);
    NSError* detail=CFBridgingRelease(trustError);
    printf("TLS trust anchor=%d only=%d accepted=%d error=%s\n",(int)anchor,(int)only,ok,detail.description.UTF8String?:"none");
  }
  if(cert)CFRelease(cert);
  self.trusted=ok;
  completion(ok?NSURLSessionAuthChallengeUseCredential:NSURLSessionAuthChallengeCancelAuthenticationChallenge,
             ok?[NSURLCredential credentialForTrust:trust]:nil);
}
- (void)URLSession:(NSURLSession*)session didReceiveChallenge:(NSURLAuthenticationChallenge*)challenge completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition,NSURLCredential*))completion {
  [self verify:challenge completion:completion];
}
- (void)URLSession:(NSURLSession*)session task:(NSURLSessionTask*)task didReceiveChallenge:(NSURLAuthenticationChallenge*)challenge completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition,NSURLCredential*))completion {
  [self verify:challenge completion:completion];
}
- (void)URLSession:(NSURLSession*)session dataTask:(NSURLSessionDataTask*)task didReceiveResponse:(NSURLResponse*)response completionHandler:(void (^)(NSURLSessionResponseDisposition))completion {
  self.response=[response isKindOfClass:NSHTTPURLResponse.class]?(NSHTTPURLResponse*)response:nil;
  completion(NSURLSessionResponseAllow);
}
- (void)URLSession:(NSURLSession*)session dataTask:(NSURLSessionDataTask*)task didReceiveData:(NSData*)data {
  if(self.body.length+data.length>4096){[task cancel];return;}
  [self.body appendData:data];
}
- (void)URLSession:(NSURLSession*)session task:(NSURLSessionTask*)task didFinishCollectingMetrics:(NSURLSessionTaskMetrics*)metrics {self.metrics=metrics;}
- (void)URLSession:(NSURLSession*)session task:(NSURLSessionTask*)task didCompleteWithError:(NSError*)error {self.error=error;dispatch_semaphore_signal(self.done);}
@end
int main(int argc,char** argv){@autoreleasepool{
  setvbuf(stdout,NULL,_IONBF,0);
  if(argc!=3)return 2;
  NSString* protocol=[NSString stringWithUTF8String:argv[1]];
  BOOL h3=[protocol isEqualToString:@"h3"];
  if(!h3&&![protocol isEqualToString:@"h2"])return 2;
  Probe* probe=[Probe new];probe.anchor=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[2]]];
  if(!probe.anchor.length)return 2;
  probe.done=dispatch_semaphore_create(0);probe.body=[NSMutableData data];
  NSURLSessionConfiguration* cfg=[NSURLSessionConfiguration ephemeralSessionConfiguration];
  cfg.timeoutIntervalForRequest=20;cfg.timeoutIntervalForResource=30;cfg.waitsForConnectivity=NO;cfg.URLCache=nil;
  NSOperationQueue* queue=[NSOperationQueue new];queue.maxConcurrentOperationCount=1;
  NSURLSession* session=[NSURLSession sessionWithConfiguration:cfg delegate:probe delegateQueue:queue];
  NSString* url=[NSString stringWithFormat:@"https://127.0.0.1:%d/guest-check",h3?38443:38444];
  NSMutableURLRequest* request=[NSMutableURLRequest requestWithURL:[NSURL URLWithString:url]];
  request.assumesHTTP3Capable=h3;
  NSURLSessionDataTask* task=[session dataTaskWithRequest:request];[task resume];
  if(dispatch_semaphore_wait(probe.done,dispatch_time(DISPATCH_TIME_NOW,45*NSEC_PER_SEC))){
    [session invalidateAndCancel];puts("TIMEOUT: no task completion");return 1;
  }
  NSString* negotiated=probe.metrics.transactionMetrics.lastObject.networkProtocolName;
  NSString* body=[[NSString alloc] initWithData:probe.body encoding:NSUTF8StringEncoding];
  NSString* expected=[NSString stringWithFormat:@"idroid-%@",protocol];
  printf("requested=%s negotiated=%s status=%ld trusted=%d bytes=%zu error=%s\n",
      protocol.UTF8String,negotiated.UTF8String?:"none",(long)probe.response.statusCode,
      probe.trusted,(size_t)probe.body.length,probe.error.description.UTF8String?:"none");
  BOOL ok=!probe.error&&probe.trusted&&probe.response.statusCode==200&&[body isEqual:expected]&&[negotiated isEqual:protocol];
  [session finishTasksAndInvalidate];
  if(!ok)return 1;
  puts("done");return 0;
}}
