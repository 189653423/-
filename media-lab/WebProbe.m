#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
@interface Controller:UIViewController<WKScriptMessageHandler,WKNavigationDelegate>
@property(nonatomic,strong) WKWebView *web;
@property(nonatomic,strong) NSMutableDictionary *report;
@property(nonatomic,strong) NSURL *file;
@end
@implementation Controller
-(void)save{
 NSData *d=[NSJSONSerialization dataWithJSONObject:self.report options:0 error:NULL];
 if(d)[d writeToURL:self.file options:NSDataWritingAtomic error:NULL];
 NSLog(@"IDROID_WEB_PROBE %@",self.report);
}
-(void)viewDidLoad{
 [super viewDidLoad];self.report=[@{@"status":@"running"} mutableCopy];
 NSURL *dir=[[NSFileManager defaultManager] URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
 [[NSFileManager defaultManager] createDirectoryAtURL:dir withIntermediateDirectories:YES attributes:nil error:NULL];
 self.file=[dir URLByAppendingPathComponent:@"idroid-web-probe.json"];[self save];
 WKWebViewConfiguration *cfg=[WKWebViewConfiguration new];cfg.allowsInlineMediaPlayback=YES;cfg.mediaTypesRequiringUserActionForPlayback=WKAudiovisualMediaTypeNone;
 [cfg.userContentController addScriptMessageHandler:self name:@"probe"];
 self.web=[[WKWebView alloc] initWithFrame:self.view.bounds configuration:cfg];self.web.autoresizingMask=UIViewAutoresizingFlexibleWidth|UIViewAutoresizingFlexibleHeight;self.web.navigationDelegate=self;[self.view addSubview:self.web];
 [self.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:@"http://127.0.0.1:38080/"]]];
 dispatch_after(dispatch_time(DISPATCH_TIME_NOW,120*NSEC_PER_SEC),dispatch_get_main_queue(),^{if([self.report[@"status"] isEqual:@"running"]){self.report[@"status"]=@"timeout";[self save];}});
}
-(void)userContentController:(WKUserContentController*)c didReceiveScriptMessage:(WKScriptMessage*)m{
 if(!m.frameInfo.isMainFrame||![m.body isKindOfClass:NSDictionary.class]||![self.report[@"status"] isEqual:@"running"])return;
 NSDictionary *r=m.body;if(![r[@"test"] isKindOfClass:NSString.class]||![r[@"ok"] isKindOfClass:NSNumber.class])return;
 self.report[r[@"test"]]=r;if([r[@"test"] isEqual:@"finished"])self.report[@"status"]=[r[@"ok"] boolValue]?@"pass":@"fail";[self save];
}
-(void)webView:(WKWebView*)w didFailProvisionalNavigation:(WKNavigation*)n withError:(NSError*)e{self.report[@"status"]=@"navigation failed";self.report[@"error"]=e.description;[self save];}
-(void)webViewWebContentProcessDidTerminate:(WKWebView*)w{self.report[@"status"]=@"web process terminated";[self save];}
@end
@interface Delegate:UIResponder<UIApplicationDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation Delegate
-(BOOL)application:(UIApplication*)a didFinishLaunchingWithOptions:(NSDictionary*)o{self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];self.window.rootViewController=[Controller new];[self.window makeKeyAndVisible];return YES;}
@end
int main(int argc,char **argv){@autoreleasepool{return UIApplicationMain(argc,argv,nil,NSStringFromClass(Delegate.class));}}
