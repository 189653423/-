#import <Foundation/Foundation.h>
#include <unistd.h>
@interface LSApplicationWorkspace:NSObject
+(instancetype)defaultWorkspace;
-(BOOL)_LSPrivateRebuildApplicationDatabasesForSystemApps:(BOOL)s internal:(BOOL)i user:(BOOL)u;
-(BOOL)applicationIsInstalled:(NSString*)ident;
-(BOOL)openApplicationWithBundleID:(NSString*)ident;
@end
int main(void){@autoreleasepool{
 NSString *ident=@"dev.idroid.webprobe";
 for(int i=0;i<60;i++){@autoreleasepool{
 LSApplicationWorkspace *w=[NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
 if(w){if(![w applicationIsInstalled:ident]&&i%6==0)[w _LSPrivateRebuildApplicationDatabasesForSystemApps:YES internal:NO user:NO];
 if([w applicationIsInstalled:ident]&&[w openApplicationWithBundleID:ident]){puts("launch accepted");return 0;}}
 }sleep(3);}puts("launch failed");return 1;
}}
