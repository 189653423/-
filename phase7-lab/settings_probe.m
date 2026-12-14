// SPDX-License-Identifier: GPL-3.0-or-later
// Native original Settings URL dispatch only. No account data, no credentials,
// no added entitlements and no sensitive-URL or permission override.
#import <Foundation/Foundation.h>
#include <stdio.h>
#include <unistd.h>

@interface LSApplicationWorkspace : NSObject
+ (instancetype)defaultWorkspace;
- (BOOL)applicationIsInstalled:(NSString *)identifier;
- (BOOL)openURL:(NSURL *)url withOptions:(NSDictionary *)options error:(NSError **)error;
@end

int main(int argc, char **argv) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=2)return 2;
    NSString *route=[NSString stringWithUTF8String:argv[1]];
    if(![route isEqualToString:@"prefs:root=APPLE_ACCOUNT"])return 2;
    NSFileManager *fm=NSFileManager.defaultManager;
    for(unsigned i=0;i<120;i++) {
        if([fm fileExistsAtPath:@"/private/var/idroid/home-ready"])break;
        if(i==119){puts("settings-failed=home-timeout");return 1;}
        sleep(3);
    }
    puts("settings-home-ready=1");
    Class cls=NSClassFromString(@"LSApplicationWorkspace");
    if(!cls || ![cls respondsToSelector:@selector(defaultWorkspace)]) {
        puts("settings-failed=workspace-unavailable");return 1;
    }
    LSApplicationWorkspace *ws=[cls defaultWorkspace];
    if(![ws respondsToSelector:@selector(applicationIsInstalled:)] ||
       ![ws respondsToSelector:@selector(openURL:withOptions:error:)]) {
        puts("settings-failed=selectors-unavailable");return 1;
    }
    if(![ws applicationIsInstalled:@"com.apple.Preferences"]) {
        puts("settings-failed=not-installed");return 1;
    }
    puts("settings-installed=1");
    NSURL *url=[NSURL URLWithString:route];
    if(!url){puts("settings-failed=invalid-url");return 1;}
    NSError *error=nil;
    puts("settings-route-request=prefs:root=APPLE_ACCOUNT");
    BOOL ok=[ws openURL:url withOptions:@{} error:&error];
    printf("settings-route-error-domain=%s code=%ld\n",
           error ? error.domain.UTF8String : "none",(long)(error ? error.code : 0));
    if(!ok || error){puts("settings-failed=route-rejected");return 1;}
    puts("settings-route-dispatched=1");
    puts("settings-probe-finished");
    return 0;
 }
}
