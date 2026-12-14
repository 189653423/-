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
int main(void) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    for(unsigned i=0;i<120;i++) {
        if([NSFileManager.defaultManager fileExistsAtPath:@"/private/var/idroid/home-ready"]) break;
        if(i==119){puts("normal-failed=home-timeout");return 1;}
        sleep(3);
    }
    puts("normal-home-ready=1");
    Class cls=NSClassFromString(@"LSApplicationWorkspace");
    if(!cls || ![cls respondsToSelector:@selector(defaultWorkspace)]) {
        puts("normal-failed=workspace-unavailable");return 1;
    }
    LSApplicationWorkspace *ws=[cls defaultWorkspace];
    if(![ws respondsToSelector:@selector(applicationIsInstalled:)] ||
       ![ws respondsToSelector:@selector(openApplicationWithBundleID:)]) {
        puts("normal-failed=selectors-unavailable");return 1;
    }
    if(![ws applicationIsInstalled:@"com.apple.Preferences"]) {
        puts("normal-failed=not-installed");return 1;
    }
    puts("normal-installed=1");
    sleep(20);
    puts("normal-bundle-request=com.apple.Preferences");
    [ws openApplicationWithBundleID:@"com.apple.Preferences"];
    puts("normal-bundle-returned=1");
    return 0;
 }
}
