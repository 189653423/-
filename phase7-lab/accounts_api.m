// SPDX-License-Identifier: GPL-3.0-or-later
// Read-only compatibility diagnostic in a fresh offline guest.
// No credentials, account creation, private entitlements or identity changes.
#import <Foundation/Foundation.h>
#import <objc/message.h>
#import <dlfcn.h>
#include <stdio.h>
#include <unistd.h>

static void error_line(const char *operation, NSError *error) {
    printf("%s error-domain=%s error-code=%ld\n",operation,
           error ? error.domain.UTF8String : "none",(long)(error ? error.code : 0));
}
static int fail(const char *reason) {
    printf("accounts-failed=%s\n",reason);
    puts("accounts-probe-finished");
    return 1;
}
int main(void) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    // SDKs can omit deprecated Accounts headers; execute the original framework.
    void *lib=dlopen("/System/Library/Frameworks/Accounts.framework/Accounts",RTLD_NOW|RTLD_LOCAL);
    if(!lib)return fail("framework-load");
    Class storeClass=NSClassFromString(@"ACAccountStore");
    Class typeClass=NSClassFromString(@"ACAccountType");
    if(!storeClass||!typeClass)return fail("runtime-classes");
    id store=[[storeClass alloc] init];
    if(!store)return fail("store-init");
    // The error-returning variants permit distinguishing a rejected RPC from
    // an empty response. They are diagnostic, not stable public application APIs.
    SEL typeSel=NSSelectorFromString(@"accountTypeWithAccountTypeIdentifier:error:");
    SEL listSel=NSSelectorFromString(@"accountsWithAccountTypeIdentifiers:error:");
    SEL itemSel=NSSelectorFromString(@"accountWithIdentifier:error:");
    if(![store respondsToSelector:typeSel] || ![store respondsToSelector:listSel] ||
       ![store respondsToSelector:itemSel])return fail("runtime-selectors-unavailable");
    typedef id (*Lookup)(id,SEL,id,NSError *__autoreleasing *);
    Lookup invoke=(Lookup)objc_msgSend;
    NSError *error=nil;
    // Query only the definition of a system account type, never an actual
    // Apple account or its credentials. The caller has no special entitlement.
    NSString *known=@"com.apple.account.iCloud";
    puts("accounts-step=known-type");
    id type=invoke(store,typeSel,known,&error);
    error_line("known-type",error);
    if(error || ![type isKindOfClass:typeClass])return fail("known-type");
    SEL identifierSel=NSSelectorFromString(@"identifier");
    if(![type respondsToSelector:identifierSel])return fail("type-identifier-selector");
    NSString *identifier=((id(*)(id,SEL))objc_msgSend)(type,identifierSel);
    if(![identifier isKindOfClass:NSString.class] || ![identifier isEqualToString:known])
        return fail("wrong-type");
    puts("known-type-match=1");

    // A real response to a unique nonexistent identifier must not disclose an account.
    NSString *missing=[@"dev.idroid.phase7.nonexistent." stringByAppendingString:NSUUID.UUID.UUIDString];
    puts("accounts-step=missing-account");
    error=nil;
    id account=invoke(store,itemSel,missing,&error);
    error_line("missing-account",error);
    if(account)return fail("nonexistent-account-returned");
    puts("missing-account-empty=1");
    // Empty result is diagnostic only; require the previous successful type RPC.
    // No attempt is made to grant ourselves access to protected account data.
    puts("accounts-step=enumeration");
    error=nil;
    id items=invoke(store,listSel,@[known],&error);
    error_line("enumeration",error);
    if(error)return fail("enumeration-denied-or-unavailable");
    if(![items isKindOfClass:NSArray.class])return fail("enumeration-not-array");
    // The root is disposable and unsigned-in. Never print identities or fields.
    printf("enumeration-count=%lu\n",(unsigned long)[items count]);
    if([items count]!=0)return fail("unexpected-account-present");
    puts("accounts-api-checks=3/3");
    puts("accounts-probe-finished");
    return 0;
 }
}
