// SPDX-License-Identifier: GPL-3.0-or-later
// Native own-socket capability lifetime check. No foreign task or descriptor.
#include <mach/mach.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <poll.h>
#include <string.h>

typedef int (*makeport_fn)(int,mach_port_t *);
typedef int (*makefd_fn)(mach_port_t);

static int exchange(int a,int b,char expected) {
    char got=0;
    return write(a,&expected,1)==1 && read(b,&got,1)==1 && got==expected;
}
static int closed_peer(int fd) {
    struct pollfd p={fd,POLLIN,0};
    char byte=0;
    return poll(&p,1,3000)==1 && read(fd,&byte,1)==0;
}

static int verify_file(makeport_fn makeport,makefd_fn makefd) {
    char path[]="/private/var/tmp/idroid-fileport-XXXXXX";
    int fd=mkstemp(path);
    if(fd<0 || write(fd,"abc",3)!=3)return 0;
    close(fd);
    fd=open(path,O_RDONLY);
    unlink(path);
    if(fd<0)return 0;
    mach_port_t name=MACH_PORT_NULL;
    if(makeport(fd,&name))return 0;
    close(fd);
    int a=makefd(name),b=makefd(name);
    if(a<0 || b<0 || !(fcntl(a,F_GETFD)&FD_CLOEXEC) ||
       !(fcntl(b,F_GETFD)&FD_CLOEXEC))return 0;
    char byte;
    if(read(a,&byte,1)!=1 || byte!='a' || read(b,&byte,1)!=1 || byte!='b')return 0;
    errno=0;
    if(write(a,"x",1)!=-1 || errno!=EBADF)return 0;
    if(mach_port_deallocate(mach_task_self(),name)!=KERN_SUCCESS)return 0;
    close(a);close(b);
    puts("fileport-readonly-shared-offset-cloexec=pass");
    return 1;
}

static int verify_copyout(makeport_fn makeport) {
    int p[2];
    if(socketpair(AF_UNIX,SOCK_STREAM,0,p))return 0;
    void* page=mmap(NULL,4096,PROT_NONE,MAP_PRIVATE|MAP_ANON,-1,0);
    if(page==MAP_FAILED)return 0;
    errno=0;
    int r=makeport(p[0],(mach_port_t*)page);
    int err=errno;
    munmap(page,4096);
    close(p[0]);
    if(r!=-1 || err!=EFAULT || !closed_peer(p[1]))return 0;
    close(p[1]);
    puts("fileport-copyout-failure-reclaims=pass");
    return 1;
}

// A real Mach complex message carries the child's fileport. The parent
// receives it only AFTER the exporter exits and its task has been reaped.
typedef struct {
    mach_msg_header_t header;
    mach_msg_body_t body;
    mach_msg_port_descriptor_t descriptor;
} fileport_message;
static int verify_transfer(makeport_fn makeport,makefd_fn makefd) {
    mach_port_t rendezvous=MACH_PORT_NULL, parent_name=MACH_PORT_NULL;
    int p[2], foreign[2];
    if(socketpair(AF_UNIX,SOCK_STREAM,0,p) || socketpair(AF_UNIX,SOCK_STREAM,0,foreign))return 0;
    if(makeport(foreign[0],&parent_name))return 0;
    close(foreign[0]);
    if(mach_port_allocate(mach_task_self(),MACH_PORT_RIGHT_RECEIVE,&rendezvous)!=KERN_SUCCESS ||
       mach_port_insert_right(mach_task_self(),rendezvous,rendezvous,MACH_MSG_TYPE_MAKE_SEND)!=KERN_SUCCESS)return 0;
    mach_port_t registered[3]={rendezvous,MACH_PORT_NULL,MACH_PORT_NULL};
    if(mach_ports_register(mach_task_self(),registered,3)!=KERN_SUCCESS)return 0;
    pid_t pid=fork();
    if(pid<0)return 0;
    if(pid==0) {
        close(p[1]); close(foreign[1]);
        // A name from the parent's task is NOT an inherited send right.
        int denied=makefd(parent_name);
        if(denied>=0){close(denied);_exit(20);}
        mach_port_array_t names=NULL;
        mach_msg_type_number_t count=0;
        if(mach_ports_lookup(mach_task_self(),&names,&count)!=KERN_SUCCESS || count<1 ||
           !MACH_PORT_VALID(names[0]))_exit(21);
        mach_port_t name=MACH_PORT_NULL;
        if(makeport(p[0],&name))_exit(22);
        close(p[0]);
        fileport_message msg;
        memset(&msg,0,sizeof msg);
        msg.header.msgh_bits=MACH_MSGH_BITS(MACH_MSG_TYPE_COPY_SEND,0)|MACH_MSGH_BITS_COMPLEX;
        msg.header.msgh_size=sizeof msg;
        msg.header.msgh_remote_port=names[0];
        msg.header.msgh_id=0x4650;
        msg.body.msgh_descriptor_count=1;
        msg.descriptor.name=name;
        msg.descriptor.disposition=MACH_MSG_TYPE_MOVE_SEND;
        msg.descriptor.type=MACH_MSG_PORT_DESCRIPTOR;
        if(mach_msg(&msg.header,MACH_SEND_MSG|MACH_SEND_TIMEOUT,sizeof msg,0,MACH_PORT_NULL,3000,MACH_PORT_NULL)!=MACH_MSG_SUCCESS)_exit(23);
        _exit(0);
    }
    close(p[0]);
    int st=0;
    if(waitpid(pid,&st,0)!=pid || !WIFEXITED(st) || WEXITSTATUS(st)!=0) {
        printf("fileport-child-status=%d\n",st);return 0;
    }
    puts("fileport-foreign-name-rejected=pass");
    struct pollfd pending={p[1],POLLIN,0};
    if(poll(&pending,1,0)!=0)return 0;
    union { fileport_message msg; unsigned char bytes[256]; } in;
    memset(&in,0,sizeof in);
    if(mach_msg(&in.msg.header,MACH_RCV_MSG|MACH_RCV_TIMEOUT,0,sizeof in,rendezvous,3000,MACH_PORT_NULL)!=MACH_MSG_SUCCESS ||
       in.msg.header.msgh_id!=0x4650 || !(in.msg.header.msgh_bits&MACH_MSGH_BITS_COMPLEX) ||
       in.msg.body.msgh_descriptor_count!=1 || in.msg.descriptor.type!=MACH_MSG_PORT_DESCRIPTOR ||
       !MACH_PORT_VALID(in.msg.descriptor.name))return 0;
    int fd=makefd(in.msg.descriptor.name);
    if(fd<0 || !exchange(fd,p[1],'T'))return 0;
    if(mach_port_deallocate(mach_task_self(),in.msg.descriptor.name)!=KERN_SUCCESS)return 0;
    close(fd);
    if(!closed_peer(p[1]))return 0;
    close(p[1]);
    if(mach_port_deallocate(mach_task_self(),parent_name)!=KERN_SUCCESS ||
       !closed_peer(foreign[1]))return 0;
    close(foreign[1]);
    mach_port_t empty[3]={MACH_PORT_NULL,MACH_PORT_NULL,MACH_PORT_NULL};
    if(mach_ports_register(mach_task_self(),empty,3)!=KERN_SUCCESS)return 0;
    mach_port_destroy(mach_task_self(),rendezvous);
    puts("fileport-queued-right-survives-exporter-exit=pass");
    return 1;
}

static int verify_reuse(makeport_fn makeport) {
    int p[2];
    if(socketpair(AF_UNIX,SOCK_STREAM,0,p))return 0;
    for(int i=0;i<8192;++i) {
        mach_port_t name=MACH_PORT_NULL;
        if(makeport(p[0],&name) || !MACH_PORT_VALID(name) ||
           mach_port_deallocate(mach_task_self(),name)!=KERN_SUCCESS) {
            printf("fileport-reuse-failed-at=%d errno=%d\n",i,errno);return 0;
        }
    }
    close(p[0]);
    if(!closed_peer(p[1]))return 0;
    close(p[1]);
    puts("fileport-8192-native-lifecycles=pass");
    return 1;
}

int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    alarm(180);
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
    close(first);close(second);
    if(!closed_peer(a[1]))return 1;
    close(a[1]);
    puts("fileport-final-right-reclaims=pass");
    if(!verify_file(makeport,makefd) || !verify_copyout(makeport) ||
       !verify_transfer(makeport,makefd) || !verify_reuse(makeport))return 1;
    puts("fileport-capability-finished=1");
    return 0;
}
