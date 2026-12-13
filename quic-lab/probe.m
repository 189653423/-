// SPDX-License-Identifier: GPL-3.0-or-later
#import <Foundation/Foundation.h>
#import <Network/Network.h>
#import <Security/Security.h>
#include <stdio.h>
static BOOL trusted(SecTrustRef trust,NSData* der){
 if(!trust||!der)return NO;
 SecCertificateRef root=SecCertificateCreateWithData(NULL,(__bridge CFDataRef)der);
 if(!root)return NO;
 SecPolicyRef policy=SecPolicyCreateSSL(true,CFSTR("127.0.0.1"));
 NSArray* roots=@[(__bridge id)root];
 BOOL ok=policy&&SecTrustSetPolicies(trust,policy)==errSecSuccess&&
  SecTrustSetAnchorCertificates(trust,(__bridge CFArrayRef)roots)==errSecSuccess&&
  SecTrustSetAnchorCertificatesOnly(trust,true)==errSecSuccess&&
  SecTrustSetNetworkFetchAllowed(trust,false)==errSecSuccess&&SecTrustEvaluateWithError(trust,NULL);
 if(policy)CFRelease(policy);CFRelease(root);return ok;
}
@interface Probe:NSObject<NSURLSessionDataDelegate>
@property(nonatomic,strong) NSData* root;
@property(nonatomic,strong) NSMutableData* body;
@property(nonatomic,strong) NSMutableArray<NSString*>* protocols;
@property(nonatomic,strong) dispatch_semaphore_t done;
@property(nonatomic,strong) NSError* failure;
@property(nonatomic) NSInteger status;
@end
@implementation Probe
-(void)URLSession:(NSURLSession*)s didReceiveChallenge:(NSURLAuthenticationChallenge*)c completionHandler:(void (^)(NSURLSessionAuthChallengeDisposition,NSURLCredential*))completion{
 (void)s;
 if([c.protectionSpace.host isEqual:@"127.0.0.1"]&&[c.protectionSpace.authenticationMethod isEqual:NSURLAuthenticationMethodServerTrust]&&trusted(c.protectionSpace.serverTrust,self.root))
  completion(NSURLSessionAuthChallengeUseCredential,[NSURLCredential credentialForTrust:c.protectionSpace.serverTrust]);
 else completion(NSURLSessionAuthChallengeCancelAuthenticationChallenge,nil);
}
-(void)URLSession:(NSURLSession*)s dataTask:(NSURLSessionDataTask*)task didReceiveResponse:(NSURLResponse*)r completionHandler:(void(^)(NSURLSessionResponseDisposition))completion{
 (void)s;(void)task;self.status=[r isKindOfClass:NSHTTPURLResponse.class]?[(NSHTTPURLResponse*)r statusCode]:0;completion(NSURLSessionResponseAllow);
}
-(void)URLSession:(NSURLSession*)s dataTask:(NSURLSessionDataTask*)task didReceiveData:(NSData*)d{
 (void)s;(void)task;[self.body appendData:d];
}
-(void)URLSession:(NSURLSession*)s task:(NSURLSessionTask*)t didFinishCollectingMetrics:(NSURLSessionTaskMetrics*)m{
 (void)s;(void)t;
 for(NSURLSessionTaskTransactionMetrics* entry in m.transactionMetrics)
  [self.protocols addObject:entry.networkProtocolName?:@"unknown"];
}
-(void)URLSession:(NSURLSession*)s task:(NSURLSessionTask*)t didCompleteWithError:(NSError*)error{
 (void)s;(void)t;self.failure=error;dispatch_semaphore_signal(self.done);
}
@end
static int http(NSData* root,BOOL h3){
 Probe* delegate=[Probe new];delegate.root=root;delegate.body=[NSMutableData data];delegate.protocols=[NSMutableArray array];delegate.done=dispatch_semaphore_create(0);
 NSURLSessionConfiguration* cfg=[NSURLSessionConfiguration ephemeralSessionConfiguration];cfg.timeoutIntervalForRequest=30;cfg.timeoutIntervalForResource=35;
 NSOperationQueue* q=[NSOperationQueue new];q.maxConcurrentOperationCount=1;
 NSURLSession* s=[NSURLSession sessionWithConfiguration:cfg delegate:delegate delegateQueue:q];
 NSMutableURLRequest* request=[NSMutableURLRequest requestWithURL:[NSURL URLWithString:@"https://127.0.0.1:38443/fixture"]];request.assumesHTTP3Capable=h3;
 [[s dataTaskWithRequest:request] resume];
 if(dispatch_semaphore_wait(delegate.done,dispatch_time(DISPATCH_TIME_NOW,45*NSEC_PER_SEC))){puts("URLSession timeout");[s invalidateAndCancel];return 1;}
 NSString* protocol=delegate.protocols.lastObject;
 BOOL ok=!delegate.failure&&delegate.status==200&&[delegate.body isEqual:[@"idroid protocol fixture\n" dataUsingEncoding:NSUTF8StringEncoding]]&&[protocol isEqual:h3?@"h3":@"h2"];
 NSLog(@"HTTP expected %@ actual %@ status %ld bytes %lu error %@",h3?@"h3":@"h2",delegate.protocols,(long)delegate.status,(unsigned long)delegate.body.length,delegate.failure);
 [s finishTasksAndInvalidate];return ok?0:1;
}
static int echo(NSData* root){
 dispatch_queue_t q=dispatch_queue_create("dev.idroid.quic-test",DISPATCH_QUEUE_SERIAL);
 dispatch_semaphore_t done=dispatch_semaphore_create(0);
 __block BOOL sent=NO,passed=NO,finished=NO;
 const char* phrase="idroid native QUIC stream";
 size_t n=strlen(phrase);
 nw_parameters_t p=nw_parameters_create_quic(^(nw_protocol_options_t options){
  sec_protocol_options_t sec=nw_quic_copy_sec_protocol_options(options);
  sec_protocol_options_add_tls_application_protocol(sec,"idroid-echo");
  sec_protocol_options_set_tls_server_name(sec,"127.0.0.1");
  sec_protocol_options_set_verify_block(sec,^(sec_protocol_metadata_t md,sec_trust_t tr,sec_protocol_verify_complete_t complete){
   (void)md;SecTrustRef trust=sec_trust_copy_ref(tr);BOOL ok=trusted(trust,root);if(trust)CFRelease(trust);
   printf("QUIC certificate verification=%d\n",ok);complete(ok);
  },q);
 });
 nw_endpoint_t endpoint=nw_endpoint_create_host("127.0.0.1","38444");
 nw_connection_t c=nw_connection_create(endpoint,p);nw_connection_set_queue(c,q);
 nw_connection_set_state_changed_handler(c,^(nw_connection_state_t state,nw_error_t error){
  printf("QUIC state %d error %d\n",(int)state,error?nw_error_get_error_code(error):0);
  if(state==nw_connection_state_ready&&!sent){
   sent=YES;
   dispatch_data_t data=dispatch_data_create(phrase,n,q,DISPATCH_DATA_DESTRUCTOR_DEFAULT);
   nw_connection_receive(c,(uint32_t)n,(uint32_t)n,^(dispatch_data_t content,nw_content_context_t context,bool complete,nw_error_t e){
    (void)context;(void)complete;
    if(content&&!e){const void* bytes=NULL;size_t len=0;dispatch_data_t map=dispatch_data_create_map(content,&bytes,&len);passed=map&&len==n&&!memcmp(bytes,phrase,n);}
    if(!finished){finished=YES;dispatch_semaphore_signal(done);}
   });
   nw_connection_send(c,data,NW_CONNECTION_FINAL_MESSAGE_CONTEXT,true,^(nw_error_t e){
    if(e&&!finished){finished=YES;dispatch_semaphore_signal(done);}
   });
  }else if(state==nw_connection_state_failed&&!finished){finished=YES;dispatch_semaphore_signal(done);}
 });
 nw_connection_start(c);
 if(dispatch_semaphore_wait(done,dispatch_time(DISPATCH_TIME_NOW,45*NSEC_PER_SEC))){puts("QUIC stream timeout");nw_connection_cancel(c);return 1;}
 nw_connection_cancel(c);return passed?0:1;
}
int main(int argc,char** argv){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(argc!=3)return 2;
 NSData* root=[NSData dataWithContentsOfFile:[NSString stringWithUTF8String:argv[2]]];
 if(!root.length)return 2;
 int result=!strcmp(argv[1],"quic")?echo(root):http(root,!strcmp(argv[1],"h3"));
 if(!result)puts("done");return result;
}}
