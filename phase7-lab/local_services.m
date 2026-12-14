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
        if(argc!=2)return 2;
        NSString *mode=[NSString stringWithUTF8String:argv[1]];
        // Start after the original system reports readiness; do not make a fake event.
        for(unsigned i=0;i<120;i++) {
            if([NSFileManager.defaultManager fileExistsAtPath:@"/private/var/idroid/home-ready"])break;
            if(i==119)return fail("home-timeout",nil);
            sleep(3);
        }
        sleep(5);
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
