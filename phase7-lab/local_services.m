// SPDX-License-Identifier: GPL-3.0-or-later
// Native public APIs, isolated disposable firmware, synthetic data only.
#import <Foundation/Foundation.h>
#import <Contacts/Contacts.h>
#import <Photos/Photos.h>
#import <FileProvider/FileProvider.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#include <stdint.h>
#ifdef IDROID_VNODE_REGRESSION
#include <sys/event.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <errno.h>
#endif

static int fail(const char *step,NSError *error) {
    printf("local-failed=%s domain=%s code=%ld\n",step,error ? error.domain.UTF8String : "none",(long)(error ? error.code : 0));
    return 1;
}
static NSData *payload(unsigned generation) {
    NSMutableData *data=[NSMutableData dataWithLength:65536];
    uint8_t *p=data.mutableBytes;
    for(NSUInteger i=0;i<data.length;i++) p[i]=(uint8_t)(generation*31+i*17+(i>>8));
    return data;
}
#ifdef IDROID_VNODE_REGRESSION
static int vnode_change(int q,int fd,uint16_t flags,uint32_t notes,void* tag) {
    struct kevent change;
    EV_SET(&change,(uintptr_t)fd,EVFILT_VNODE,flags,notes,0,tag);
    return kevent(q,&change,1,NULL,0,NULL);
}
static int vnode_wait(int q,int fd,uint32_t required,void* tag) {
    uint32_t observed=0;
    for(int attempt=0;attempt<5;++attempt) {
        struct kevent ev;
        struct timespec limit={2,0};
        int count=kevent(q,NULL,0,&ev,1,&limit);
        if(count<0&&errno==EINTR)continue;
        if(count!=1)return 0;
        if(ev.ident!=(uintptr_t)fd||ev.filter!=EVFILT_VNODE||ev.udata!=tag||(ev.flags&EV_ERROR))return 0;
        observed|=ev.fflags;
        if((observed&required)==required)return 1;
    }
    return 0;
}
static int vnode_probe(NSURL* dir) {
    const char* stage="open";
    int d=-1,f=-1,q=-1,q2=-1,qd=-1,rc=1;
    static char file_tag,other_tag,dir_tag;
    NSURL* file=[dir URLByAppendingPathComponent:@"vnode.bin"];
    NSURL* moved=[dir URLByAppendingPathComponent:@"vnode-renamed.bin"];
    const char* orig=file.fileSystemRepresentation;
    const char* dest=moved.fileSystemRepresentation;
    const uint32_t mask=NOTE_WRITE|NOTE_EXTEND|NOTE_ATTRIB|NOTE_LINK|NOTE_RENAME|NOTE_DELETE|NOTE_REVOKE;
    d=open(dir.fileSystemRepresentation,O_RDONLY|O_DIRECTORY);
    q=kqueue();q2=kqueue();qd=kqueue();
    if(d<0||q<0||q2<0||qd<0)goto cleanup;
    stage="directory-watch";
    if(vnode_change(qd,d,EV_ADD|EV_CLEAR,NOTE_WRITE,&dir_tag))goto cleanup;
    f=open(orig,O_CREAT|O_EXCL|O_RDWR,0600);
    if(f<0||!vnode_wait(qd,d,NOTE_WRITE,&dir_tag))goto cleanup;
    stage="duplicate-watch";
    if(vnode_change(q,f,EV_ADD|EV_CLEAR,mask,&file_tag)||
       vnode_change(q2,f,EV_ADD|EV_CLEAR,mask,&other_tag))goto cleanup;
    stage="write-extend";
    if(write(f,"abc",3)!=3||!vnode_wait(q,f,NOTE_WRITE|NOTE_EXTEND,&file_tag)||
       !vnode_wait(q2,f,NOTE_WRITE|NOTE_EXTEND,&other_tag))goto cleanup;
    stage="remove-first-subscription";
    if(vnode_change(q2,f,EV_DELETE,0,&other_tag))goto cleanup;
    stage="disable-enable";
    if(vnode_change(q,f,EV_DISABLE,0,&file_tag)||fchmod(f,0640))goto cleanup;
    {
        struct timespec quiet={0,100000000};
        struct kevent ev;
        if(kevent(q,NULL,0,&ev,1,&quiet)!=0)goto cleanup;
    }
    if(vnode_change(q,f,EV_ENABLE,0,&file_tag)||!vnode_wait(q,f,NOTE_ATTRIB,&file_tag))goto cleanup;
    stage="rename";
    if(rename(orig,dest)||!vnode_wait(q,f,NOTE_RENAME,&file_tag))goto cleanup;
    stage="delete";
    if(unlink(dest)||!vnode_wait(q,f,NOTE_DELETE,&file_tag))goto cleanup;
    stage="closed-fd";
    close(f);f=-1;
    {
        struct timespec quiet={0,100000000};
        struct kevent ev;
        if(kevent(q,NULL,0,&ev,1,&quiet)!=0||kevent(q2,NULL,0,&ev,1,&quiet)!=0)goto cleanup;
    }
    rc=0;
cleanup:
    if(f>=0)close(f);
    if(d>=0)close(d);
    if(q>=0)close(q);
    if(q2>=0)close(q2);
    if(qd>=0)close(qd);
    unlink(orig);unlink(dest);
    if(rc)printf("vnode-native-failed=%s errno=%d\n",stage,errno);
    else puts("vnode-native-kevent=pass");
    return rc;
}
#endif
static int files(void) {
    NSFileManager *fm=NSFileManager.defaultManager;
    NSError *error=nil;
    // The test owns a randomly named directory. Never inspect a user's files.
    NSString *base=[NSTemporaryDirectory() stringByAppendingPathComponent:@"idroid-phase7-XXXXXX"];
    char *buf=strdup(base.fileSystemRepresentation);
    if(!buf)return fail("allocate-directory",nil);
    char *created=mkdtemp(buf);
    if(!created){free(buf);return fail("create-directory",nil);}
    NSURL *dir=[NSURL fileURLWithPath:[NSString stringWithUTF8String:created] isDirectory:YES];
    free(buf);
    NSURL *file=[dir URLByAppendingPathComponent:@"synthetic.bin"];
    int result=0;
    @try {
        for(unsigned i=0;i<16;i++) {
            NSData *expected=payload(i);
            error=nil;
            if(![expected writeToURL:file options:NSDataWritingAtomic error:&error]) return fail("atomic-write",error);
            NSData *actual=[NSData dataWithContentsOfURL:file options:0 error:&error];
            if(![actual isEqualToData:expected])return fail("readback",error);
        }
        puts("foundation-atomic-roundtrips=16");
        NSURL *renamed=[dir URLByAppendingPathComponent:@"renamed.bin"];
        if(![fm moveItemAtURL:file toURL:renamed error:&error])return fail("rename",error);
        NSArray *items=[fm contentsOfDirectoryAtURL:dir includingPropertiesForKeys:nil options:0 error:&error];
        if(!items || items.count!=1 || ![[items.firstObject lastPathComponent] isEqualToString:@"renamed.bin"])
            return fail("enumeration",error);
        if([fm fileExistsAtPath:file.path])return fail("old-path-present",nil);
        puts("foundation-rename-enumeration=pass");
        // Exercise actual Foundation IPC/file coordination on our own record.
        NSFileCoordinator *coordinator=[[NSFileCoordinator alloc] initWithFilePresenter:nil];
        for(unsigned i=16;i<24;i++) {
            NSData *expected=payload(i);
            __block BOOL wrote=NO;
            __block NSError *writeError=nil;
            error=nil;
            [coordinator coordinateWritingItemAtURL:renamed options:NSFileCoordinatorWritingForReplacing error:&error byAccessor:^(NSURL *url){
                NSError *inner=nil;
                wrote=[expected writeToURL:url options:NSDataWritingAtomic error:&inner];
                writeError=inner;
            }];
            if(error || !wrote || writeError)return fail("coordinated-write",error ?: writeError);
            __block NSData *actual=nil;
            __block NSError *readError=nil;
            [coordinator coordinateReadingItemAtURL:renamed options:0 error:&error byAccessor:^(NSURL *url){
                NSError *inner=nil;
                actual=[NSData dataWithContentsOfURL:url options:0 error:&inner];
                readError=inner;
            }];
            if(error || readError || ![actual isEqualToData:expected])return fail("coordinated-read",error ?: readError);
        }
        puts("foundation-coordinated-roundtrips=8");
        if(![fm removeItemAtURL:renamed error:&error] || [fm fileExistsAtPath:renamed.path])return fail("delete",error);
        puts("foundation-delete=pass");
#ifdef IDROID_VNODE_REGRESSION
        if(vnode_probe(dir))return fail("vnode-kevent",nil);
#endif
    } @finally {
        NSError *cleanupError=nil;
        if(![fm removeItemAtURL:dir error:&cleanupError])result=fail("cleanup",cleanupError);
    }
    return result;
}
static int contacts(void) {
    CNAuthorizationStatus status=[CNContactStore authorizationStatusForEntityType:CNEntityTypeContacts];
    printf("contacts-authorization-status=%ld\n",(long)status);
    // NotDetermined, Restricted, Denied, Authorized and Limited (new SDK).
    // Do not request authorization, fetch or write contacts here.
    return (status>=0 && status<=4)?0:fail("contacts-status",nil);
}
static int photos(void) {
    PHAuthorizationStatus read=[PHPhotoLibrary authorizationStatusForAccessLevel:PHAccessLevelReadWrite];
    PHAuthorizationStatus add=[PHPhotoLibrary authorizationStatusForAccessLevel:PHAccessLevelAddOnly];
    printf("photos-readwrite-status=%ld\nphotos-addonly-status=%ld\n",(long)read,(long)add);
    // The status API is not permission to read photo assets.
    return (read>=0 && read<=4 && add>=0 && add<=4)?0:fail("photos-status",nil);
}
static int provider(void) {
    __block BOOL done=NO;
    __block NSError *failure=nil;
    __block NSInteger count=-1;
    // This public API is scoped to the caller's own File Provider extension,
    // if any. This unprivileged CLI has no extension. Report actual outcome
    // without assuming it is allowed or useful as a global provider check.
    NSTimeInterval start=NSProcessInfo.processInfo.systemUptime;
    printf("diagnostic-provider-request uptime=%.3f\n",start);
    [NSFileProviderManager getDomainsWithCompletionHandler:^(NSArray<NSFileProviderDomain *> *domains,NSError *error){
        @synchronized(NSFileProviderManager.class) {
            failure=error;
            count=domains ? (NSInteger)domains.count : -1;
            done=YES;
        }
    }];
    // runUntilDate can return immediately if no sources are installed.
    // Count elapsed monotonic time, not run-loop iterations.
    const NSTimeInterval deadline=start+90.0;
    while(NSProcessInfo.processInfo.systemUptime<deadline) {
        @synchronized(NSFileProviderManager.class) {
            if(done) {
                printf("diagnostic-provider-completion elapsed=%.3f\n",NSProcessInfo.processInfo.systemUptime-start);
                printf("provider-caller-domain-count=%ld\n",(long)count);
                if(failure)return fail("provider-domains",failure);
                return count>=0?0:fail("provider-nil-domains",nil);
            }
        }
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.1]];
        // Prevent a hot spin when the run loop has no input sources.
        usleep(50000);
    }
    printf("diagnostic-provider-timeout elapsed=%.3f\n",NSProcessInfo.processInfo.systemUptime-start);
    return fail("provider-callback-timeout",nil);
}
int main(int argc,char **argv) {
    @autoreleasepool {
        setvbuf(stdout,NULL,_IONBF,0);
        // Headless mode is a separate synthetic filesystem regression, never
        // evidence of original Home or Files UI readiness.
        const int headless=argc==3 && !strcmp(argv[1],"files") && !strcmp(argv[2],"--headless-files");
        if(argc!=2 && !headless)return 2;
        NSString *mode=[NSString stringWithUTF8String:argv[1]];
        if(headless) {
            puts("diagnostic-headless-files=1");
        } else {
            // Preserve the full UI boot prerequisite exactly.
            for(unsigned i=0;i<120;i++) {
                if([NSFileManager.defaultManager fileExistsAtPath:@"/private/var/idroid/home-ready"])break;
                if(i==119)return fail("home-timeout",nil);
                sleep(3);
            }
            sleep(5);
        }
        printf("local-mode=%s\n",mode.UTF8String);
        int rc=2;
        if([mode isEqualToString:@"files"])rc=files();
        else if([mode isEqualToString:@"contacts"])rc=contacts();
        else if([mode isEqualToString:@"photos"])rc=photos();
        else if([mode isEqualToString:@"provider"])rc=provider();
        if(!rc)puts("local-finished=1");
        return rc;
    }
}
