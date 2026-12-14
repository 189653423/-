// SPDX-License-Identifier: GPL-3.0-or-later
// Native Darwin socket-state checks, plus independent launchd socket activation.
#include <sys/socket.h>
#include <sys/un.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sys/stat.h>
#include <errno.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int option(int fd, int key, int expected) {
    int value = -1;
    socklen_t len = sizeof value;
    int rc = getsockopt(fd, SOL_SOCKET, key, &value, &len);
    printf("socket-option key=%#x rc=%d errno=%d value=%d expected=%d len=%u\n",
           key, rc, rc ? errno : 0, value, expected, (unsigned)len);
    return rc == 0 && value == expected && len == sizeof value;
}

static int local(void) {
    int a[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, a)) return 0;
    int ok = option(a[0], SO_TYPE, SOCK_STREAM) &&
             option(a[0], SO_ACCEPTCONN, 0) && option(a[0], SO_ERROR, 0);
    close(a[0]); close(a[1]);
    if (socketpair(AF_UNIX, SOCK_DGRAM, 0, a)) return 0;
    ok &= option(a[0], SO_TYPE, SOCK_DGRAM);
    close(a[0]); close(a[1]);
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return 0;
    struct sockaddr_un addr = {.sun_family=AF_UNIX};
    snprintf(addr.sun_path, sizeof addr.sun_path, "/private/var/tmp/phase7-socket-%d", getpid());
    addr.sun_len = SUN_LEN(&addr);
    ok &= option(fd, SO_ACCEPTCONN, 0);
    int client = -1, peer = -1;
    if (bind(fd, (struct sockaddr*)&addr, addr.sun_len) || listen(fd, 1)) ok = 0;
    else {
        ok &= option(fd, SO_ACCEPTCONN, 1) && option(fd, SO_TYPE, SOCK_STREAM);
        client = socket(AF_UNIX, SOCK_STREAM, 0);
        if (client < 0 || connect(client, (struct sockaddr*)&addr, addr.sun_len)) ok=0;
        else {
            peer = accept(fd, NULL, NULL);
            char got = 0;
            if (peer < 0 || write(client, "X", 1) != 1 || read(peer, &got, 1) != 1 || got != 'X')
                ok = 0;
            else ok &= option(peer, SO_ACCEPTCONN, 0) && option(peer, SO_TYPE, SOCK_STREAM);
        }
    }
    if (peer >= 0) close(peer);
    if (client >= 0) close(client);
    close(fd); unlink(addr.sun_path);
    fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return 0;
    struct sockaddr_in ip = {.sin_len=sizeof ip, .sin_family=AF_INET,
                              .sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
    ok &= option(fd, SO_ACCEPTCONN, 0);
    if (bind(fd, (struct sockaddr*)&ip, sizeof ip) || listen(fd, 1)) ok=0;
    else ok &= option(fd, SO_ACCEPTCONN, 1);
    close(fd);
    return ok;
}

static int activated(void) {
    typedef int (*makefd_fn)(unsigned);
    makefd_fn makefd = (makefd_fn)dlsym(RTLD_DEFAULT,"fileport_makefd");
    if (!makefd) { puts("fileport-symbol-missing"); return 0; }
    errno=0;
    int bad=makefd(0);
    printf("invalid-fileport-rejected=%d\n",bad<0);
    if(bad>=0){close(bad);return 0;}
    typedef int (*activate_fn)(const char*, int**, size_t*);
    activate_fn activate = (activate_fn)dlsym(RTLD_DEFAULT,"launch_activate_socket");
    if (!activate) { puts("activation-symbol-missing"); return 0; }
    int *fds=NULL;
    size_t count=0;
    int rc=activate("Phase7Listener", &fds, &count);
    printf("activation-result=%d count=%zu\n",rc,count);
    int ok=rc==0 && count==1 && fds!=NULL;
    if (ok) {
        struct sockaddr_un a={0};
        socklen_t n=sizeof a;
        ok = option(fds[0],SO_TYPE,SOCK_STREAM) &&
             option(fds[0],SO_ACCEPTCONN,1) &&
             getsockname(fds[0],(struct sockaddr*)&a,&n)==0 &&
             a.sun_family==AF_UNIX &&
             !strcmp(a.sun_path,"/private/var/tmp/phase7-activation.sock");
        printf("activation-native-listener=%d\n",ok);
        // Verify the exact listening open-file description works, not a fake
        // descriptor or a newly created socket with similar metadata.
        if (ok) {
            int client=socket(AF_UNIX,SOCK_STREAM,0), peer=-1;
            char byte=0;
            if (client < 0 || connect(client,(struct sockaddr*)&a,n)) ok=0;
            else {
                peer=accept(fds[0],NULL,NULL);
                ok=peer>=0 && write(client,"F",1)==1 &&
                   read(peer,&byte,1)==1 && byte=='F';
            }
            if(peer>=0)close(peer);
            if(client>=0)close(client);
            printf("activation-native-payload=%d\n",ok);
        }
    }
    if (rc==0 && fds) {
        for(size_t i=0;i<count;i++) close(fds[i]);
        free(fds);
    }
    return ok;
}
int main(int argc,char **argv) {
    setvbuf(stdout,NULL,_IONBF,0);
    alarm(20);
    if(argc!=2)return 2;
    if(!strcmp(argv[1],"local")) {
        int ok=local();
        puts(ok?"socket-state=pass":"socket-state=fail");
        return ok?0:1;
    }
    if(!strcmp(argv[1],"activated")) {
        int ok=activated();
        puts(ok?"activation=pass":"activation=fail");
        return ok?0:1;
    }
    return 2;
}
