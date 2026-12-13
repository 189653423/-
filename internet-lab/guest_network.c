// SPDX-License-Identifier: GPL-3.0-or-later
// Runs inside genuine iOS userspace via ikernel on ARM64 Linux. The CI
// host provides the same framed resolver socket Android normally exposes.
#include <arpa/inet.h>
#include <assert.h>
#include <errno.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/socket.h>
#include <unistd.h>

static int resolve(const char *key,const char *name,uint8_t *out,size_t *size) {
  return sysctlbyname(key,out,size,(void*)name,strlen(name));
}

static void queued_bytes(void) {
  int rx=socket(AF_INET,SOCK_DGRAM,0),tx=socket(AF_INET,SOCK_DGRAM,0);
  assert(rx>=0&&tx>=0);
  struct sockaddr_in addr={.sin_len=sizeof addr,.sin_family=AF_INET,.sin_addr={.s_addr=htonl(INADDR_LOOPBACK)}};
  assert(!bind(rx,(struct sockaddr*)&addr,sizeof addr));
  socklen_t len=sizeof addr;assert(!getsockname(rx,(struct sockaddr*)&addr,&len));
  assert(!connect(tx,(struct sockaddr*)&addr,len));
  int n=-1;len=sizeof n;assert(!getsockopt(rx,SOL_SOCKET,SO_NREAD,&n,&len)&&n==0&&len==sizeof n);
  assert(send(tx,"abc",3,0)==3&&send(tx,"1234567",7,0)==7);
  for(int expected=3;expected<=7;expected+=4){
    n=-1;len=sizeof n;assert(!getsockopt(rx,SOL_SOCKET,SO_NREAD,&n,&len)&&n==expected);
    n=-1;len=sizeof n;assert(!getsockopt(rx,SOL_SOCKET,SO_NREAD,&n,&len)&&n==expected);
    char b[16];assert(recv(rx,b,sizeof b,0)==expected);
  }
  n=-1;len=sizeof n;assert(!getsockopt(rx,SOL_SOCKET,SO_NREAD,&n,&len)&&n==0);
  len=sizeof n;assert(!getsockopt(tx,IPPROTO_IP,0x25e0,&n,&len)&&n==1);
  close(rx);close(tx);puts("PASS guest SO_NREAD and loopback IP_OUT_IF");
}

int main(void) {
  queued_bytes();
  const char* names[]={"net.idroid.resolve4","net.idroid.resolve6","net.idroid.resolveall"};
  for(int i=0;i<3;i++){
    int oid[8];size_t n=8;
    assert(sysctlnametomib(names[i],oid,&n)==0&&n==1&&oid[0]==0x1fff-i);
  }
  uint8_t out[640];size_t size=sizeof out;
  uint8_t v4[4]={192,0,2,42},v6[16]={0x20,1,0x0d,0xb8};v6[15]=42;
  assert(resolve("net.idroid.resolve4","dual.idroid.invalid",out,&size)==0);
  assert(size==4&&!memcmp(out,v4,4));
  size=sizeof out;
  assert(resolve("net.idroid.resolve6","dual.idroid.invalid",out,&size)==0);
  assert(size==16&&!memcmp(out,v6,16));
  size=sizeof out;
  assert(resolve("net.idroid.resolveall","dual.idroid.invalid",out,&size)==0);
  assert(size==40&&out[0]==6&&!memcmp(out+4,v6,16)&&out[20]==4&&!memcmp(out+24,v4,4));
  size=sizeof out;
  assert(resolve("net.idroid.resolveall","absent.idroid.invalid",out,&size)==0&&size==0);
  size=sizeof out;
  assert(resolve("net.idroid.resolveall","transient.idroid.invalid",out,&size)==-1&&errno==EIO&&size==0);
  size=sizeof out;
  assert(resolve("net.idroid.resolveall","truncated.idroid.invalid",out,&size)==-1&&errno==EIO&&size==0);
  struct ifaddrs *list=NULL;assert(getifaddrs(&list)==0);
  int loop6=0;
  for(struct ifaddrs *i=list;i;i=i->ifa_next) {
    if(i->ifa_addr&&i->ifa_addr->sa_family==AF_INET6&&!strcmp(i->ifa_name,"lo0"))
      loop6|=IN6_IS_ADDR_LOOPBACK(&((struct sockaddr_in6*)i->ifa_addr)->sin6_addr);
  }
  freeifaddrs(list);assert(loop6);
  int tcp=socket(AF_INET,SOCK_STREAM,0),udp=socket(AF_INET6,SOCK_DGRAM,0);
  assert(tcp>=0&&udp>=0);
  struct {int fd,level,opt,value;} opts[]={
    {tcp,IPPROTO_TCP,1,1},{tcp,IPPROTO_TCP,0x10,30},{tcp,IPPROTO_TCP,0x101,5},
    {tcp,IPPROTO_TCP,0x102,3},{tcp,IPPROTO_TCP,0x201,16384},
    {tcp,IPPROTO_IP,4,64},{tcp,IPPROTO_IP,3,32},
    {udp,IPPROTO_IPV6,4,64},{udp,IPPROTO_IPV6,27,1},{udp,IPPROTO_IPV6,36,32}};
  for(unsigned i=0;i<sizeof opts/sizeof opts[0];i++){
    int actual=-1;socklen_t n=sizeof actual;
    assert(!setsockopt(opts[i].fd,opts[i].level,opts[i].opt,&opts[i].value,sizeof(int)));
    assert(!getsockopt(opts[i].fd,opts[i].level,opts[i].opt,&actual,&n)&&n==sizeof actual&&actual==opts[i].value);
  }
  close(tcp);close(udp);puts("PASS guest socket options");
  puts("done");
}
