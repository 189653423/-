// SPDX-License-Identifier: GPL-3.0-or-later
#import <Foundation/Foundation.h>
#include <stdio.h>
#include <unistd.h>
@interface LSApplicationWorkspace:NSObject
+ (instancetype)defaultWorkspace;
- (BOOL)applicationIsInstalled:(NSString*)identifier;
- (BOOL)openSensitiveURL:(NSURL*)url withOptions:(NSDictionary*)options;
- (BOOL)openURL:(NSURL*)url withOptions:(NSDictionary*)options error:(NSError**)error;
@end
int main(int argc,char **argv){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(argc!=2)return 2;
 NSURL *url=[NSURL URLWithString:[NSString stringWithUTF8String:argv[1]]];
 if(!url||![url.host isEqual:@"127.0.0.1"])return 2;
 NSFileManager *fm=[NSFileManager defaultManager];
 for(int i=0;i<300;i++){
  if([fm fileExistsAtPath:@"/private/var/idroid/home-ready"])break;
  if(i==299){puts("home readiness timeout");return 1;}
  sleep(3);
 }
 LSApplicationWorkspace *ws=[NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
 if(![ws applicationIsInstalled:@"com.apple.mobilesafari"]){puts("Safari not installed");return 1;}
 BOOL ok=NO;NSError *err=nil;
 if([ws respondsToSelector:@selector(openURL:withOptions:error:)])
  ok=[ws openURL:url withOptions:@{} error:&err];
 if(!ok&&[ws respondsToSelector:@selector(openSensitiveURL:withOptions:)])
  ok=[ws openSensitiveURL:url withOptions:@{}];
 if(!ok){NSLog(@"Safari URL open rejected %@",err);return 1;}
 puts("Safari URL accepted");
 puts("done");return 0;
}}
