// SPDX-License-Identifier: GPL-3.0-or-later
// Native public endpoints only. Default TLS trust, no credentials or device identity overrides.
#import <Foundation/Foundation.h>
#import <Network/Network.h>
#include <stdio.h>
@interface NoRedirect : NSObject <NSURLSessionTaskDelegate>
@end
@implementation NoRedirect
- (void)URLSession:(NSURLSession *)session task:(NSURLSessionTask *)task
 willPerformHTTPRedirection:(NSHTTPURLResponse *)response
 newRequest:(NSURLRequest *)request completionHandler:(void (^)(NSURLRequest *))completion {
    completion(nil);
}
@end
static void report(NSDictionary *d) {
    NSData *data=[NSJSONSerialization dataWithJSONObject:d options:0 error:NULL];
    if(data){ fwrite(data.bytes,1,data.length,stdout); fputc('\n',stdout); fflush(stdout); }
}
static void wait_for_network(void) {
    // Observe the real Network.framework path; never mark it satisfied ourselves.
    nw_path_monitor_t monitor=nw_path_monitor_create();
    dispatch_semaphore_t ready=dispatch_semaphore_create(0);
    dispatch_queue_t q=dispatch_queue_create("dev.idroid.phase7.path",DISPATCH_QUEUE_SERIAL);
    __block BOOL signalled=NO;
    nw_path_monitor_set_queue(monitor,q);
    nw_path_monitor_set_update_handler(monitor,^(nw_path_t path){
        nw_path_status_t status=nw_path_get_status(path);
        report(@{@"diagnostic":@"network-path",@"status":@(status),
                 @"ipv4":@(nw_path_has_ipv4(path)),@"ipv6":@(nw_path_has_ipv6(path)),
                 @"dns":@(nw_path_has_dns(path))});
        if(status==nw_path_status_satisfied && nw_path_has_dns(path) && !signalled) {
            signalled=YES; dispatch_semaphore_signal(ready);
        }
    });
    nw_path_monitor_start(monitor);
    long result=dispatch_semaphore_wait(ready,dispatch_time(DISPATCH_TIME_NOW,20*NSEC_PER_SEC));
    nw_path_monitor_cancel(monitor);
    report(@{@"diagnostic":@"path-wait",@"ready":@(result==0)});
    // Even an unsatisfied monitor is diagnostic only: try normal requests and retain errors.
}
int main(void) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    wait_for_network();
    NSURLSessionConfiguration *cfg=NSURLSessionConfiguration.ephemeralSessionConfiguration;
    cfg.HTTPCookieStorage=nil; cfg.HTTPShouldSetCookies=NO;
    cfg.URLCredentialStorage=nil; cfg.URLCache=nil;
    // Network readiness was already observed with a bounded wait above.
    cfg.waitsForConnectivity=NO;
    cfg.timeoutIntervalForRequest=12; cfg.timeoutIntervalForResource=24;
    NSURLSession *session=[NSURLSession sessionWithConfiguration:cfg delegate:[NoRedirect new] delegateQueue:nil];
    NSArray *requests=@[
        @[@"account", @"https://account.apple.com/", @"HEAD"],
        @[@"store", @"https://apps.apple.com/", @"HEAD"],
        @[@"cloud", @"https://www.icloud.com/", @"HEAD"],
        @[@"catalog", @"https://itunes.apple.com/lookup?id=361309726&country=us&entity=software", @"GET"]
    ];
    dispatch_group_t group=dispatch_group_create();
    NSLock *lock=[NSLock new]; __block unsigned passed=0;
    for(NSArray *entry in requests) {
        NSString *name=entry[0]; NSURL *url=[NSURL URLWithString:entry[1]];
        NSMutableURLRequest *req=[NSMutableURLRequest requestWithURL:url];
        req.HTTPMethod=entry[2];
        dispatch_group_enter(group);
        NSURLSessionDataTask *task=[session dataTaskWithRequest:req completionHandler:^(NSData *data, NSURLResponse *response, NSError *error){
            NSHTTPURLResponse *http=[response isKindOfClass:NSHTTPURLResponse.class]?(NSHTTPURLResponse *)response:nil;
            BOOL transport=!error && http && [http.URL.scheme isEqual:@"https"] &&
                [http.URL.host isEqual:url.host] && http.statusCode>=100 && http.statusCode<=599;
            BOOL valid=transport;
            if([name isEqual:@"catalog"]) {
                valid=NO;
                if(transport && http.statusCode==200 && data.length<=1024*1024) {
                    id obj=[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
                    if([obj isKindOfClass:NSDictionary.class] && [obj[@"results"] isKindOfClass:NSArray.class]) {
                        for(id row in obj[@"results"]) {
                            if(![row isKindOfClass:NSDictionary.class])continue;
                            if([row[@"trackId"] isEqual:@361309726] &&
                               [row[@"bundleId"] isKindOfClass:NSString.class] && [row[@"bundleId"] length]>0 &&
                               [row[@"trackName"] isKindOfClass:NSString.class] && [row[@"trackName"] length]>0) {
                                valid=YES;break;
                            }
                        }
                    }
                }
            }
            [lock lock];
            if(valid)passed++;
            report(@{@"service":name,@"transport":transport?@"http-response-only":@"failed",
                     @"httpStatus":@(http?http.statusCode:0),
                     @"catalogValidated":@([name isEqual:@"catalog"]&&valid),
                     @"errorDomain":error.domain?:@"none",@"errorCode":@(error.code)});
            [lock unlock];dispatch_group_leave(group);
        }];
        [task resume];
    }
    if(dispatch_group_wait(group,dispatch_time(DISPATCH_TIME_NOW,30*NSEC_PER_SEC))) {
        [session invalidateAndCancel];puts("probe-timeout");return 2;
    }
    [session finishTasksAndInvalidate];
    printf("public-checks=%u/4\n",passed);
    puts("scope=transport-and-public-catalog-only; account/licensing not tested");
    puts("probe-finished");return passed==4?0:1;
 }
}
