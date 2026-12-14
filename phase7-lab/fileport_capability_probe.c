// SPDX-License-Identifier: GPL-3.0-or-later
// Native own-socket capability lifetime check. No foreign task or descriptor.
#include <mach/mach.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>
#include <errno.h>

typedef int (*makeport_fn)(int,mach_port_t *);
typedef int (*makefd_fn)(mach_port_t);

static int exchange(int a,int b,char expected) {
    char got=0;
    return write(a,&expected,1)==1 && read(b,&got,1)==1 && got==expected;
}
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    alarm(20);
    makeport_fn makeport=(makeport_fn)dlsym(RTLD_DEFAULT,"fileport_makeport");
    makefd_fn makefd=(makefd_fn)dlsym(RTLD_DEFAULT,"fileport_makefd");
    if(!makeport || !makefd)return 1;
    int a[2]={-1,-1};
    if(socketpair(AF_UNIX,SOCK_STREAM,0,a))return 1;
    struct timeval tv={2,0};
    if(setsockopt(a[1],SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv))return 1;
    mach_port_t name=MACH_PORT_NULL;
    if(makeport(a[0],&name) || !MACH_PORT_VALID(name))return 1;
    close(a[0]);
    int first=makefd(name), second=makefd(name);
    if(first<0 || second<0 || first==second)return 1;
    if(setsockopt(first,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv))return 1;
    if(!exchange(first,a[1],'A') || !exchange(a[1],second,'B'))return 1;
    puts("fileport-owned-right-payload=pass");
    mach_port_urefs_t refs=0;
    kern_return_t kr=mach_port_get_refs(mach_task_self(),name,MACH_PORT_RIGHT_SEND,&refs);
    printf("diagnostic-fileport-before kr=%d refs=%u\n",kr,refs);
    if(kr!=KERN_SUCCESS || refs!=1)return 1;
    if(mach_port_mod_refs(mach_task_self(),name,MACH_PORT_RIGHT_SEND,1)!=KERN_SUCCESS)return 1;
    if(mach_port_deallocate(mach_task_self(),name)!=KERN_SUCCESS)return 1;
    if(mach_port_get_refs(mach_task_self(),name,MACH_PORT_RIGHT_SEND,&refs)!=KERN_SUCCESS || refs!=1)return 1;
    int retained=makefd(name);
    if(retained<0 || !exchange(retained,a[1],'R'))return 1;
    close(retained);
    puts("fileport-partial-deallocate-retains-right=pass");
    if(mach_port_deallocate(mach_task_self(),name)!=KERN_SUCCESS)return 1;
    refs=0;
    kr=mach_port_get_refs(mach_task_self(),name,MACH_PORT_RIGHT_SEND,&refs);
    printf("diagnostic-fileport-after kr=%d refs=%u\n",kr,refs);
    if(kr==KERN_SUCCESS && refs!=0)return 1;
    errno=0;
    int denied=makefd(name);
    if(denied>=0){close(denied);return 1;}
    puts("fileport-deallocated-right-rejected=pass");
    if(!exchange(first,a[1],'C') || !exchange(a[1],second,'D'))return 1;
    puts("fileport-acquired-fds-retained=pass");
    if(makefd(MACH_PORT_NULL)>=0)return 1;
    puts("fileport-null-right-rejected=pass");
    close(first);close(second);close(a[1]);
    puts("fileport-capability-finished=1");
    return 0;
}
