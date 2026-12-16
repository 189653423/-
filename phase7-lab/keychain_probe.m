// SPDX-License-Identifier: GPL-3.0-or-later
// Disposable guest-only diagnostic. Ad-hoc test namespaces are NOT Apple provisioning.
#import <Foundation/Foundation.h>
#import <Security/Security.h>
#include <stdio.h>
#include <unistd.h>
#ifndef OWNER
#define OWNER 0
#endif
static NSString *const ownerGroup=@"IDROIDTEST.dev.idroid.phase7.owner";
static NSString *const otherGroup=@"IDROIDTEST.dev.idroid.phase7.other";
static NSMutableDictionary *query(NSString *group,NSString *nonce,NSString *account) {
    return [@{(__bridge NSString*)kSecClass:(__bridge NSString*)kSecClassGenericPassword,
        (__bridge NSString*)kSecAttrService:[@"dev.idroid.phase7.synthetic." stringByAppendingString:nonce],
        (__bridge NSString*)kSecAttrAccount:account,
        (__bridge NSString*)kSecAttrAccessGroup:group} mutableCopy];
}
static OSStatus add(NSDictionary *q,NSData *data) {
    NSMutableDictionary *a=[q mutableCopy];
    a[(__bridge NSString*)kSecValueData]=data;
    a[(__bridge NSString*)kSecAttrAccessible]=(__bridge NSString*)kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly;
    return SecItemAdd((__bridge CFDictionaryRef)a,NULL);
}
static OSStatus read_item(NSDictionary *q,NSData **value) {
    NSMutableDictionary *r=[q mutableCopy];
    r[(__bridge NSString*)kSecReturnData]=@YES;
    r[(__bridge NSString*)kSecMatchLimit]=(__bridge NSString*)kSecMatchLimitOne;
    CFTypeRef result=NULL;
    OSStatus status=SecItemCopyMatching((__bridge CFDictionaryRef)r,&result);
    id obj=CFBridgingRelease(result);
    if(value)*value=[obj isKindOfClass:NSData.class]?obj:nil;
    return status;
}
static BOOL expect(NSString *step,OSStatus actual,OSStatus expected) {
    printf("%s status=%d expected=%d\n",step.UTF8String,(int)actual,(int)expected);
    return actual==expected;
}
static int finish(BOOL ok){puts(ok?"done":"failed");return ok?0:1;}
int main(int argc,char **argv) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=3)return finish(NO);
    NSString *mode=[NSString stringWithUTF8String:argv[1]],*nonce=[NSString stringWithUTF8String:argv[2]];
    if(![[NSUUID alloc]initWithUUIDString:nonce])return finish(NO);
    NSData *initial=[@"synthetic-initial" dataUsingEncoding:NSUTF8StringEncoding];
    NSData *updated=[nonce dataUsingEncoding:NSUTF8StringEncoding];
    NSDictionary *q=query(ownerGroup,nonce,@"owner");
    NSData *actual=nil;
    if(OWNER && [mode isEqual:@"seed"]){
        if(!expect(@"absent",read_item(q,NULL),errSecItemNotFound))return finish(NO);
        if(!expect(@"add",add(q,initial),errSecSuccess))return finish(NO);
        if(!expect(@"duplicate",add(q,initial),errSecDuplicateItem))return finish(NO);
        if(!expect(@"read-initial",read_item(q,&actual),errSecSuccess)||![actual isEqual:initial])return finish(NO);
        NSDictionary *change=@{(__bridge NSString*)kSecValueData:updated};
        if(!expect(@"update",SecItemUpdate((__bridge CFDictionaryRef)q,(__bridge CFDictionaryRef)change),errSecSuccess))return finish(NO);
        return finish(expect(@"read-updated",read_item(q,&actual),errSecSuccess)&&[actual isEqual:updated]);
    }
    if(!OWNER && [mode isEqual:@"cross"]){
        // Establish that this second process can actually use its own test namespace.
        NSDictionary *mine=query(otherGroup,nonce,@"other");
        if(!expect(@"other-own-add",add(mine,initial),errSecSuccess))return finish(NO);
        BOOL own=expect(@"other-own-read",read_item(mine,&actual),errSecSuccess)&&[actual isEqual:initial];
        BOOL cleanup=expect(@"other-own-delete",SecItemDelete((__bridge CFDictionaryRef)mine),errSecSuccess);
        if(!own||!cleanup)return finish(NO);
        // Wait for the owner's actual completed seed, not merely launch.
        BOOL seeded=NO;
        for(int i=0;i<30;i++){
            NSString *log=[NSString stringWithContentsOfFile:@"/private/var/tmp/phase7-key-seed.log" encoding:NSUTF8StringEncoding error:NULL];
            if([log hasSuffix:@"done\n"]){seeded=YES;break;}
            if([log hasSuffix:@"failed\n"])break;
            sleep(1);
        }
        if(!seeded){puts("owner-seed-unavailable");return finish(NO);}
        actual=nil;OSStatus status=read_item(q,&actual);
        printf("foreign-read status=%d no-data=%d\n",(int)status,actual==nil);
        BOOL denied=(status==errSecMissingEntitlement||status==errSecItemNotFound)&&actual==nil;
        NSDictionary *foreign=query(ownerGroup,nonce,@"cross-write");
        OSStatus write=add(foreign,initial);
        BOOL writeDenied=expect(@"foreign-add",write,errSecMissingEntitlement);
        if(write==errSecSuccess)SecItemDelete((__bridge CFDictionaryRef)foreign);
        NSDictionary *change=@{(__bridge NSString*)kSecValueData:initial};
        OSStatus update=SecItemUpdate((__bridge CFDictionaryRef)q,(__bridge CFDictionaryRef)change);
        printf("foreign-update status=%d\n",(int)update);
        BOOL updateDenied=(update==errSecMissingEntitlement||update==errSecItemNotFound);
        OSStatus removal=SecItemDelete((__bridge CFDictionaryRef)q);
        printf("foreign-delete status=%d\n",(int)removal);
        BOOL deleteDenied=(removal==errSecMissingEntitlement||removal==errSecItemNotFound);
        // Owner's separately launched post-reboot verifier must still
        // read the original updated synthetic value before its own deletion.
        return finish(denied&&writeDenied&&updateDenied&&deleteDenied);
    }
    if(OWNER && [mode isEqual:@"verify"]){
        if(!expect(@"reboot-read",read_item(q,&actual),errSecSuccess)||![actual isEqual:updated])return finish(NO);
        if(!expect(@"delete",SecItemDelete((__bridge CFDictionaryRef)q),errSecSuccess))return finish(NO);
        return finish(expect(@"deleted",read_item(q,NULL),errSecItemNotFound));
    }
    return finish(NO);
 }
}
