// SPDX-License-Identifier: GPL-3.0-or-later
// Independent ordinary application launch, no account route or credentials.
#import <Foundation/Foundation.h>
#include <stdio.h>
#include <unistd.h>
@interface LSApplicationWorkspace : NSObject
+ (instancetype)defaultWorkspace;
- (BOOL)applicationIsInstalled:(NSString *)identifier;
- (void)openApplicationWithBundleID:(NSString *)identifier;
@end
int main(int argc, char **argv) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=2) return 2;
    NSString *bundle=[NSString stringWithUTF8String:argv[1]];
    NSSet *allowed=[NSSet setWithArray:@[@"com.apple.Preferences",
        @"com.apple.DocumentsApp",@"com.apple.mobileslideshow",@"com.apple.MobileAddressBook"]];
    if(!bundle || ![allowed containsObject:bundle]) return 2;
    for(unsigned i=0;i<120;i++) {
        if([NSFileManager.defaultManager fileExistsAtPath:@"/private/var/idroid/home-ready"]) break;
        if(i==119){puts("normal-failed=home-timeout");return 1;}
        sleep(3);
    }
    puts("normal-home-ready=1");
    // Only the disposable test harness writes this independent observation.
    // It does not substitute for SpringBoard's original home-ready event.
    NSTimeInterval deadline=NSProcessInfo.processInfo.systemUptime+420.0;
    while(![NSFileManager.defaultManager fileExistsAtPath:@"/private/var/idroid/phase7-test-panel-observed"]) {
        if(NSProcessInfo.processInfo.systemUptime>=deadline){puts("normal-failed=panel-observation-timeout");return 1;}
        sleep(1);
    }
    puts("normal-prelaunch-frame-observed=1");
    Class cls=NSClassFromString(@"LSApplicationWorkspace");
    if(!cls || ![cls respondsToSelector:@selector(defaultWorkspace)]) {
        puts("normal-failed=workspace-unavailable");return 1;
    }
    LSApplicationWorkspace *ws=[cls defaultWorkspace];
    if(![ws respondsToSelector:@selector(applicationIsInstalled:)] ||
       ![ws respondsToSelector:@selector(openApplicationWithBundleID:)]) {
        puts("normal-failed=selectors-unavailable");return 1;
    }
    if(![ws applicationIsInstalled:bundle]) {
        puts("normal-failed=not-installed");return 1;
    }
    puts("normal-installed=1");
    sleep(20);
    printf("normal-bundle-request=%s\n",bundle.UTF8String);
    [ws openApplicationWithBundleID:bundle];
    puts("normal-bundle-returned=1");
    return 0;
 }
}
