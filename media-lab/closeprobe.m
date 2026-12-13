// SPDX-License-Identifier: GPL-3.0-or-later
#import <Foundation/Foundation.h>
#include <stdio.h>
int main(void){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);
 NSURLSessionConfiguration *cfg=NSURLSessionConfiguration.ephemeralSessionConfiguration;
 cfg.timeoutIntervalForRequest=5;cfg.timeoutIntervalForResource=8;
 NSURLSession *session=[NSURLSession sessionWithConfiguration:cfg];
 for(int i=0;i<8;i++){
  dispatch_semaphore_t sem=dispatch_semaphore_create(0);
  __block BOOL ok=NO;
  NSURL *url=[NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:38080/close-test?i=%d",i]];
  NSURLSessionDataTask *task=[session dataTaskWithURL:url completionHandler:^(NSData *data,NSURLResponse *r,NSError *error){
   NSDictionary *obj=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
   ok=!error&&[(NSHTTPURLResponse*)r statusCode]==200&&[obj[@"value"] isEqual:@42]&&data.length==13;
   NSLog(@"HTTP close iteration %d bytes=%lu error=%@",i,(unsigned long)data.length,error);
   dispatch_semaphore_signal(sem);
  }];
  [task resume];
  if(dispatch_semaphore_wait(sem,dispatch_time(DISPATCH_TIME_NOW,10*NSEC_PER_SEC))||!ok){
   [task cancel];puts("http-result=1");return 1;
  }
 }
 [session finishTasksAndInvalidate];puts("http-result=0");puts("done");return 0;
}}
