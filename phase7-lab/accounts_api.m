// SPDX-License-Identifier: GPL-3.0-or-later
// Read-only compatibility diagnostic in a fresh offline guest.
// No credentials, account creation, private entitlements or identity changes.
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <objc/runtime.h>
#import <dlfcn.h>
#include <stdio.h>
#include <unistd.h>

static void error_line(const char *operation, NSError *error) {
    printf("%s error-domain=%s error-code=%ld\n",operation,
           error ? error.domain.UTF8String : "none",(long)(error ? error.code : 0));
}
static const char *result_class(id value) {
    return value ? object_getClassName(value) : "nil";
}
static int fail(const char *reason) {
    printf("accounts-failed=%s\n",reason);
    puts("accounts-probe-finished");
    return 1;
}
int main(void) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    void *lib=dlopen("/System/Library/Frameworks/Accounts.framework/Accounts",RTLD_NOW|RTLD_LOCAL);
    if(!lib)return fail("framework-load");
    Class storeClass=NSClassFromString(@"ACAccountStore");
    Class typeClass=NSClassFromString(@"ACAccountType");
    if(!storeClass||!typeClass)return fail("runtime-classes");
    SEL typeSel=NSSelectorFromString(@"accountTypeWithAccountTypeIdentifier:error:");
    SEL listSel=NSSelectorFromString(@"accountsWithAccountTypeIdentifiers:error:");
    SEL itemSel=NSSelectorFromString(@"accountWithIdentifier:error:");
    SEL identifierSel=NSSelectorFromString(@"identifier");
    typedef id (*Lookup)(id,SEL,id,NSError *__autoreleasing *);
    Lookup invoke=(Lookup)objc_msgSend;
    NSError *error=nil;
    id store=nil;
    id type=nil;
    NSString *known=@"com.apple.account.iCloud";

    // launchd runs the client and daemon concurrently. A Mach lookup is not
    // service readiness. Retry only an ambiguous nil/no-error response with
    // a fresh store, and never retry or hide an explicit authorization error.
    // The host watchdog still bounds a hung synchronous call.
    puts("accounts-step=known-type");
    for(unsigned attempt=1; attempt<=12; ++attempt) {
        @autoreleasepool {
            store=[[storeClass alloc] init];
            if(!store)return fail("store-init");
            if(![store respondsToSelector:typeSel] || ![store respondsToSelector:listSel] ||
               ![store respondsToSelector:itemSel])return fail("runtime-selectors-unavailable");
            error=nil;
            type=invoke(store,typeSel,known,&error);
            printf("known-type-attempt=%u result-class=%s\n",attempt,result_class(type));
            error_line("known-type-attempt",error);
        }
        if(type || error || attempt==12)break;
        sleep(1);
    }
    error_line("known-type",error);
    BOOL typeOK=NO;
    if(!error && [type isKindOfClass:typeClass] && [type respondsToSelector:identifierSel]) {
        id identifier=((id(*)(id,SEL))objc_msgSend)(type,identifierSel);
        typeOK=[identifier isKindOfClass:NSString.class] && [identifier isEqualToString:known];
    }
    if(typeOK)puts("known-type-match=1");
    else puts("accounts-failed=known-type");

    // Continue independent, read-only operations even when type lookup fails.
    // A nil account with an explicit error is not proof of a successful lookup.
    NSString *missing=[@"dev.idroid.phase7.nonexistent." stringByAppendingString:NSUUID.UUID.UUIDString];
    puts("accounts-step=missing-account");
    error=nil;
    id account=invoke(store,itemSel,missing,&error);
    error_line("missing-account",error);
    printf("missing-account-result-class=%s\n",result_class(account));
    BOOL missingOK=!account && !error;
    if(missingOK)puts("missing-account-empty=1");
    else puts("accounts-failed=missing-account");

    puts("accounts-step=enumeration");
    error=nil;
    id items=invoke(store,listSel,@[known],&error);
    error_line("enumeration",error);
    printf("enumeration-result-class=%s\n",result_class(items));
    BOOL enumerationOK=NO;
    if(!error && [items isKindOfClass:NSArray.class]) {
        printf("enumeration-count=%lu\n",(unsigned long)[items count]);
        enumerationOK=[items count]==0;
    }
    if(!enumerationOK)puts("accounts-failed=enumeration");
    unsigned checks=(unsigned)typeOK+(unsigned)missingOK+(unsigned)enumerationOK;
    printf("accounts-api-checks=%u/3\n",checks);
    puts("accounts-probe-finished");
    return checks==3 ? 0 : 1;
 }
}
