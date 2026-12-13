// SPDX-License-Identifier: GPL-3.0-or-later
// Native Mach service lookup only; no account or credential operations.
#import <Foundation/Foundation.h>
#include <mach/mach.h>
#include <mach/task_special_ports.h>
#include <stdio.h>
#include <string.h>
extern kern_return_t bootstrap_look_up(mach_port_t, const char*, mach_port_t*);
int main(int argc, char **argv) {
 @autoreleasepool {
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc==2 && !strcmp(argv[1],"--baseline")) {
      mach_port_t port=MACH_PORT_NULL;
      kern_return_t kr=task_get_special_port(mach_task_self(),TASK_BOOTSTRAP_PORT,&port);
      printf("baseline-bootstrap kr=%d port-valid=%d\n",kr,MACH_PORT_VALID(port));
      if(kr!=KERN_SUCCESS || !MACH_PORT_VALID(port))return 1;
      mach_port_deallocate(mach_task_self(),port);
      puts("baseline-finished");
      return 0;
    }
    if(argc!=1)return 2;
    NSData *data=[NSData dataWithContentsOfFile:@"/usr/local/share/idroid-phase7/account-startup.json"];
    if(!data){puts("manifest-missing");return 2;}
    id obj=[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    if(![obj isKindOfClass:NSDictionary.class] || [obj count]!=4)return 2;
    mach_port_t bootstrap=MACH_PORT_NULL;
    kern_return_t ret=task_get_special_port(mach_task_self(),TASK_BOOTSTRAP_PORT,&bootstrap);
    if(ret!=KERN_SUCCESS || !MACH_PORT_VALID(bootstrap)){
      printf("bootstrap-error=%d\n",ret);return 2;
    }
    unsigned good=0;
    for(NSString *label in [[obj allKeys] sortedArrayUsingSelector:@selector(compare:)]) {
        NSString *name=obj[label][@"machService"];
        if(![name isKindOfClass:NSString.class] || !name.length || name.length>127)return 2;
        mach_port_t service=MACH_PORT_NULL;
        kern_return_t kr=bootstrap_look_up(bootstrap,name.UTF8String,&service);
        BOOL valid=kr==KERN_SUCCESS && MACH_PORT_VALID(service);
        printf("lookup %s %s kr=%d port-valid=%d\n",label.UTF8String,name.UTF8String,kr,valid);
        if(valid){good++;mach_port_deallocate(mach_task_self(),service);}
    }
    mach_port_deallocate(mach_task_self(),bootstrap);
    printf("mach-lookup=%u/4\n",good);
    puts("startup-probe-finished");
    return good==4?0:1;
 }
}
