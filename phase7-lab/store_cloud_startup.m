// SPDX-License-Identifier: GPL-3.0-or-later
// Native original Store/Cloud Mach service discovery. No account data, no
// authentication, no purchases, no cloud writes and no network request.
#import <Foundation/Foundation.h>
#include <mach/mach.h>
#include <mach/task_special_ports.h>
#include <stdio.h>
#include <unistd.h>
extern kern_return_t bootstrap_look_up(mach_port_t,const char*,mach_port_t*);

int main(void) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    alarm(120);
    NSData *data=[NSData dataWithContentsOfFile:@"/usr/local/share/idroid-phase7/store-cloud.json"];
    if(!data)return 2;
    id obj=[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    if(![obj isKindOfClass:NSDictionary.class] || [obj count]!=3)return 2;
    mach_port_t boot=MACH_PORT_NULL;
    kern_return_t kr=task_get_special_port(mach_task_self(),TASK_BOOTSTRAP_PORT,&boot);
    if(kr!=KERN_SUCCESS || !MACH_PORT_VALID(boot))return 2;
    unsigned good=0;
    for(NSString *label in [[obj allKeys] sortedArrayUsingSelector:@selector(compare:)]) {
        NSDictionary *entry=obj[label];
        if(![entry isKindOfClass:NSDictionary.class])return 2;
        NSString *name=entry[@"machService"];
        if(![name isKindOfClass:NSString.class] || !name.length || name.length>127)return 2;
        mach_port_t port=MACH_PORT_NULL;
        kr=bootstrap_look_up(boot,name.UTF8String,&port);
        BOOL valid=kr==KERN_SUCCESS && MACH_PORT_VALID(port);
        printf("store-cloud-lookup %s %s kr=%d port-valid=%d\n",label.UTF8String,name.UTF8String,kr,valid);
        if(valid){++good;mach_port_deallocate(mach_task_self(),port);}
    }
    mach_port_deallocate(mach_task_self(),boot);
    printf("store-cloud-lookups=%u/3\n",good);
    puts("store-cloud-finished=1");
    return good==3?0:1;
 }
}
