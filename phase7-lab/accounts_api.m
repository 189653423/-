// SPDX-License-Identifier: GPL-3.0-or-later
// Independent read-only compatibility diagnostics; disposable offline guest.
// No credentials, account creation, private entitlements or identity changes.
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#import <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <time.h>

static void error_line(const char *operation, NSError *error) {
    printf("%s error-domain=%s error-code=%ld\n",operation,
           error ? error.domain.UTF8String : "none",(long)(error ? error.code : 0));
}
static const char *result_class(id value) {
    return value ? object_getClassName(value) : "nil";
}
static int finish(BOOL ok, const char *reason) {
    if(!ok)printf("accounts-failed=%s\n",reason);
    puts("accounts-probe-finished");
    return ok ? 0 : 1;
}
int main(int argc, char **argv) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=2)return finish(NO,"invalid-arguments");
    const char *mode=argv[1];
    BOOL isType=strcmp(mode,"known-type")==0;
    BOOL isItem=strcmp(mode,"missing-account")==0;
    BOOL isList=strcmp(mode,"enumeration")==0;
    BOOL isUnknown=strcmp(mode,"unknown-type")==0;
    if(!isType && !isItem && !isList && !isUnknown)return finish(NO,"invalid-mode");
    printf("accounts-step=%s\n",mode);
    // Cold boot: prior trace showed type requests arriving before the
    // account migrator reported completion. Wait once, without reconnecting,
    // busy-spinning, granting permissions, or changing any guest data.
    struct timespec delay={15,0}, remaining={0,0};
    while(nanosleep(&delay,&remaining)!=0) {
        if(errno!=EINTR)return finish(NO,"delay-failed");
        delay=remaining;
    }
    puts("settled-delay-complete");
    void *lib=dlopen("/System/Library/Frameworks/Accounts.framework/Accounts",RTLD_NOW|RTLD_LOCAL);
    if(!lib)return finish(NO,"framework-load");
    Class storeClass=NSClassFromString(@"ACAccountStore");
    Class typeClass=NSClassFromString(@"ACAccountType");
    if(!storeClass || !typeClass)return finish(NO,"runtime-classes");
    id store=[[storeClass alloc] init];
    if(!store)return finish(NO,"store-init");
    SEL sel=NSSelectorFromString((isType || isUnknown) ? @"accountTypeWithAccountTypeIdentifier:error:" :
        isItem ? @"accountWithIdentifier:error:" : @"accountsWithAccountTypeIdentifiers:error:");
    if(![store respondsToSelector:sel])return finish(NO,"runtime-selector-unavailable");
    typedef id (*Lookup)(id,SEL,id,NSError *__autoreleasing *);
    Lookup invoke=(Lookup)objc_msgSend;
    NSError *error=nil;
    // Identifier present in stock AppleIDAuthentication and CloudDocs/CloudKit notification metadata.
    NSString *known=@"com.apple.account.AppleAccount";

    // One RPC per process. A blocked type lookup must not prevent the
    // other native calls from executing. No repeated XPC reconnections.
    if(isUnknown) {
        NSString *unknown=[@"dev.idroid.phase7.unknown." stringByAppendingString:NSUUID.UUID.UUIDString];
        id type=invoke(store,sel,unknown,&error);
        error_line(mode,error);
        printf("unknown-type-result-class=%s\n",result_class(type));
        BOOL ok=!type && !error;
        if(ok)puts("unknown-type-empty=1");
        return finish(ok,mode);
    }
    if(isType) {
        id type=invoke(store,sel,known,&error);
        error_line(mode,error);
        printf("known-type-result-class=%s\n",result_class(type));
        SEL identifierSel=NSSelectorFromString(@"identifier");
        BOOL ok=NO;
        if(!error && [type isKindOfClass:typeClass] && [type respondsToSelector:identifierSel]) {
            id identifier=((id(*)(id,SEL))objc_msgSend)(type,identifierSel);
            ok=[identifier isKindOfClass:NSString.class] && [identifier isEqualToString:known];
        }
        if(ok)puts("known-type-match=1");
        return finish(ok,mode);
    }
    if(isItem) {
        NSString *missing=[@"dev.idroid.phase7.nonexistent." stringByAppendingString:NSUUID.UUID.UUIDString];
        id account=invoke(store,sel,missing,&error);
        error_line(mode,error);
        printf("missing-account-result-class=%s\n",result_class(account));
        BOOL ok=!account && !error;
        if(ok)puts("missing-account-empty=1");
        return finish(ok,mode);
    }
    id items=invoke(store,sel,@[known],&error);
    error_line(mode,error);
    printf("enumeration-result-class=%s\n",result_class(items));
    BOOL ok=NO;
    if(!error && [items isKindOfClass:NSArray.class]) {
        printf("enumeration-count=%lu\n",(unsigned long)[items count]);
        ok=[items count]==0;
    }
    return finish(ok,mode);
 }
}
