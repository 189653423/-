#import <Foundation/Foundation.h>
#include <unistd.h>
#include <stdio.h>
@interface LSApplicationWorkspace:NSObject
+(instancetype)defaultWorkspace;
-(BOOL)applicationIsInstalled:(NSString*)ident;
-(BOOL)openApplicationWithBundleID:(NSString*)ident;
@end
int main(void){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 puts("Waiting for standard installer and SpringBoard readiness");
 NSString* receipt=@"/private/var/mobile/Media/iDroidInbox/.results/web-probe";
 NSString* home=@"/private/var/idroid/home-ready";
 for(int i=0;i<600;i++){@autoreleasepool{
  NSString* result=[NSString stringWithContentsOfFile:receipt encoding:NSUTF8StringEncoding error:NULL];
  BOOL ready=[[NSFileManager defaultManager] fileExistsAtPath:home];
  if(i%10==0)NSLog(@"home=%d receipt=%@",ready,result?:@"none");
  if([result hasPrefix:@"invalid\n"]||[result hasPrefix:@"failed\n"]||[result hasPrefix:@"restored\n"])return 1;
  if(ready&&[result hasPrefix:@"installed\n"]){
   LSApplicationWorkspace* ws=[NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
   puts("querying installed application");
   if([ws applicationIsInstalled:@"dev.idroid.webprobe"]&&[ws openApplicationWithBundleID:@"dev.idroid.webprobe"]){puts("launch accepted");return 0;}
  }
 }sleep(3);}
 puts("launch failed: home or installer not ready");return 1;
}}
