#import <Foundation/Foundation.h>
#include <unistd.h>
@interface LSApplicationWorkspace:NSObject
+(instancetype)defaultWorkspace;
-(BOOL)_LSPrivateRebuildApplicationDatabasesForSystemApps:(BOOL)s internal:(BOOL)i user:(BOOL)u;
-(BOOL)applicationIsInstalled:(NSString*)ident;
-(BOOL)openApplicationWithBundleID:(NSString*)ident;
@end
int main(void){@autoreleasepool{
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);puts("launcher started");
 NSString *ident=@"dev.idroid.webprobe";
 for(int i=0;i<60;i++){@autoreleasepool{
 LSApplicationWorkspace *w=[NSClassFromString(@"LSApplicationWorkspace") defaultWorkspace];
 if(i%6==0)printf("attempt %d workspace=%d\n",i,w!=nil);
 if(w){puts("querying registration");BOOL installed=[w applicationIsInstalled:ident];printf("installed=%d\n",installed);if(!installed&&i%6==0){puts("rebuilding application database");BOOL rebuilt=[w _LSPrivateRebuildApplicationDatabasesForSystemApps:YES internal:NO user:NO];printf("rebuilt=%d\n",rebuilt);}
 puts("requesting application launch");if([w applicationIsInstalled:ident]&&[w openApplicationWithBundleID:ident]){puts("launch accepted");return 0;}}
 }sleep(3);}puts("launch failed");return 1;
}}
