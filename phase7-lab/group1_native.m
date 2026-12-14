// SPDX-License-Identifier: GPL-3.0-or-later
// Native ordinary app launch and caller-scoped provider diagnostics only.
// Test control is restricted to TCP loopback in a disposable offline namespace.
#import <Foundation/Foundation.h>
#import <FileProvider/FileProvider.h>
#include <dispatch/dispatch.h>
#include <mach/mach.h>
#include <mach/task_special_ports.h>
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sys/time.h>
extern kern_return_t bootstrap_look_up(mach_port_t,const char*,mach_port_t*);

@interface LSApplicationWorkspace : NSObject
+ (instancetype)defaultWorkspace;
- (BOOL)applicationIsInstalled:(NSString *)identifier;
- (void)openApplicationWithBundleID:(NSString *)identifier;
@end

static int fail(const char *step,int error) {
    printf("group1-failed=%s code=%d\n",step,error);
    return 1;
}
static int wait_request(void) {
    // The host and the guest share this private test network namespace.
    // No pathname crossing a guest mount, no external listener, no privileged
    // service request. The runner bounds this test process.
    puts("group1-waiting-for-request=1");
    int fd=-1;
    struct sockaddr_in addr={0};
    addr.sin_len=sizeof addr;
    addr.sin_family=AF_INET;
    addr.sin_port=htons(27049);
    addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    for (;;) {
        fd=socket(AF_INET,SOCK_STREAM,0);
        if(fd<0)return fail("control-socket",errno);
        if(connect(fd,(struct sockaddr *)&addr,sizeof addr)==0)break;
        int e=errno;close(fd);
        if(e!=ECONNREFUSED && e!=EINTR && e!=ETIMEDOUT)return fail("control-connect",e);
        sleep(1);
    }
    puts("group1-control-connected=1");
    const char hello[]="IDROID-GROUP1\n";
    size_t off=0;
    while(off<sizeof hello-1) {
        ssize_t n=write(fd,hello+off,sizeof hello-1-off);
        if(n<0 && errno==EINTR)continue;
        if(n<=0){int e=errno;close(fd);return fail("control-hello",e);}
        off+=(size_t)n;
    }
    char request[3];off=0;
    while(off<sizeof request) {
        ssize_t n=read(fd,request+off,sizeof request-off);
        if(n<0 && errno==EINTR)continue;
        if(n<=0){int e=n<0?errno:0;close(fd);return fail("control-read",e);}
        off+=(size_t)n;
    }
    close(fd);
    if(memcmp(request,"GO\n",3))return fail("control-token",EINVAL);
    puts("group1-request-received=1");
    if(access("/private/var/idroid/home-ready",F_OK)!=0)return fail("home-marker-not-visible",errno);
    puts("group1-original-home-ready=1");
    return 0;
}
static int open_bundle(NSString *bundle) {
    Class cls=NSClassFromString(@"LSApplicationWorkspace");
    if(!cls || ![cls respondsToSelector:@selector(defaultWorkspace)])return fail("workspace",0);
    LSApplicationWorkspace *ws=[cls defaultWorkspace];
    if(![ws respondsToSelector:@selector(applicationIsInstalled:)] ||
       ![ws respondsToSelector:@selector(openApplicationWithBundleID:)])return fail("selectors",0);
    if(![ws applicationIsInstalled:bundle])return fail("not-installed",0);
    printf("group1-native-bundle-request=%s\n",bundle.UTF8String);
    [ws openApplicationWithBundleID:bundle];
    puts("group1-native-bundle-returned=1");
    return 0;
}
static int provider(int argc,char **argv) {
    // Lookup is a separate observation of the original launchd configuration,
    // not proof of provider access. Never claim access for a different caller.
    mach_port_t bootstrap=MACH_PORT_NULL;
    kern_return_t kr=task_get_special_port(mach_task_self(),TASK_BOOTSTRAP_PORT,&bootstrap);
    if(kr!=KERN_SUCCESS || !MACH_PORT_VALID(bootstrap))return fail("bootstrap",kr);
    unsigned good=0;
    for(int i=2;i<argc;i++) {
        const char *name=argv[i];
        if(!name[0] || strlen(name)>127){mach_port_deallocate(mach_task_self(),bootstrap);return fail("service-name",EINVAL);}
        mach_port_t service=MACH_PORT_NULL;
        kr=bootstrap_look_up(bootstrap,name,&service);
        BOOL valid=kr==KERN_SUCCESS && MACH_PORT_VALID(service);
        printf("group1-provider-lookup %s kr=%d port-valid=%d\n",name,kr,valid);
        if(valid){good++;mach_port_deallocate(mach_task_self(),service);}
    }
    mach_port_deallocate(mach_task_self(),bootstrap);
    printf("group1-provider-lookup-valid=%u/%d\n",good,argc-2);
    // CLI has no File Provider extension. Its legitimate caller-scoped result
    // may be denial, which we record without any entitlement or identity change.
    puts("group1-provider-request=1");
    [NSFileProviderManager getDomainsWithCompletionHandler:^(NSArray<NSFileProviderDomain *> *domains,NSError *error){
        printf("group1-provider-callback=1 domain=%s code=%ld count=%ld\n",
               error?error.domain.UTF8String:"none",(long)(error?error.code:0),
               (long)(domains?(NSInteger)domains.count:-1));
        if(error && !domains && [error.domain isEqualToString:NSFileProviderErrorDomain] &&
           error.code==NSFileProviderErrorProviderNotFound) {
            // Expected possibility for this standalone unregistered CLI.
            // Separate transport/error handling from positive domain access.
            puts("group1-provider-unregistered-caller=1");
        }
        if(error || !domains){puts("group1-provider-finished=0");exit(1);}
        puts("group1-provider-finished=1");
        exit(0);
    }];
    // Run the real dispatch main queue so completion delivery is not starved by
    // a spinning run loop. A host wall-clock bound detects missing completion.
    dispatch_main();
}
int main(int argc,char **argv) {
    @autoreleasepool {
        setvbuf(stdout,NULL,_IONBF,0);
        if(argc<3)return 2;
        NSString *target=[NSString stringWithUTF8String:argv[1]];
        if([target isEqualToString:@"contacts"]) {
            if(argc!=3 || strcmp(argv[2],"com.apple.MobileAddressBook"))return 2;
        } else if([target isEqualToString:@"files"]) {
            if(argc!=3 || strcmp(argv[2],"com.apple.DocumentsApp"))return 2;
        } else if(![target isEqualToString:@"provider"])return 2;
        if(wait_request())return 1;
        if([target isEqualToString:@"provider"])return provider(argc,argv);
        return open_bundle([NSString stringWithUTF8String:argv[2]]);
    }
}
