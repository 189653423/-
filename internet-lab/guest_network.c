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
  // Actual private Darwin NECP syscall ABI (501/502), no Apple SDK header required.
  int nc=(int)syscall(501,0),nc2=(int)syscall(501,0);assert(nc>=0&&nc2>=0);
  uint8_t id[16]={0},flow[36]={0},param[]={11,2,0,0,0,17,0},reply[1024];
  uint32_t loop_index=if_nametoindex("lo0"),iface_index=0,iface_type=0,iface_mtu=0,mask=0;
  memset(reply,0xa5,sizeof reply);
  assert(loop_index==1&&syscall(502,nc,9,&loop_index,4,reply,sizeof reply)==0);
  memcpy(&iface_index,reply+24,4);memcpy(&iface_type,reply+32,4);
  memcpy(&iface_mtu,reply+44,4);memcpy(&mask,reply+92,4);
  assert(!strcmp((char*)reply,"lo0")&&iface_index==loop_index&&iface_type==1&&iface_mtu==16384&&mask==htonl(0xff000000));
  assert(reply[116]==0xa5);
  assert(syscall(502,nc,9,&loop_index,4,reply,115)==-1&&errno==EINVAL);
  uint32_t invalid_index=0;
  assert(syscall(502,nc,9,&invalid_index,4,reply,sizeof reply)==-1&&errno==ENOENT);
  puts("PASS guest NECP interface ABI and bounds");
  assert(syscall(502,nc,1,id,16,param,sizeof param)==0);
  assert(syscall(502,nc,3,id,16,reply,sizeof reply)==sizeof param&&!memcmp(reply,param,sizeof param));
  assert(syscall(502,nc2,3,id,16,reply,sizeof reply)==-1&&errno==ENOENT);
  assert(syscall(502,nc,17,id,16,flow,sizeof flow)==0);
  int sock=socket(AF_INET,SOCK_DGRAM,0);assert(sock>=0);
  assert(!setsockopt(sock,SOL_SOCKET,0x1111,flow+16,16));
  socklen_t sn=16;assert(!getsockopt(sock,SOL_SOCKET,0x1111,reply,&sn)&&sn==16&&!memcmp(reply,flow+16,16));
  int listener=socket(AF_INET,SOCK_DGRAM,0);assert(listener>=0);
  struct sockaddr_in local={.sin_len=16,.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
  sn=sizeof local;assert(!bind(listener,(struct sockaddr*)&local,sn)&&!getsockname(listener,(struct sockaddr*)&local,&sn));
  assert(!connect(sock,(struct sockaddr*)&local,sn));
  int nr=(int)syscall(502,nc,4,id,16,reply,sizeof reply);
  assert(nr>57&&reply[36]==1&&reply[57]==11);
  assert(syscall(502,nc,16,id,16,reply,sizeof reply)==0);
  close(sock);assert(syscall(502,nc,16,id,16,reply,sizeof reply)==57);
  assert(syscall(502,nc,18,flow+16,16,NULL,0)==0);
  assert(syscall(502,nc,16,NULL,0,reply,sizeof reply)==57&&reply[36]==1&&!memcmp(reply+41,id,16));
  assert(syscall(502,nc,16,NULL,0,reply,sizeof reply)==-1&&errno==ENOENT);
  assert(syscall(502,nc,2,id,16,NULL,0)==0);
  assert(syscall(502,nc,4,id,16,reply,sizeof reply)==-1&&errno==ENOENT);
  uint8_t path[33]={201,28,0,0,0,16,2,0,9,127,0,0,1};
  assert(syscall(502,nc,1,id,16,path,sizeof path)==0);
  assert(syscall(502,nc,4,id,16,reply,sizeof reply)==57);
  uint32_t flags,idx,mtu;memcpy(&flags,reply+5,4);memcpy(&idx,reply+23,4);memcpy(&mtu,reply+32,4);
  assert(flags==0x27&&idx==1&&mtu==16384);

  // A BSD socket flow with an explicit destination/protocol, no fake Nexus.
  uint8_t override[53]={0};uint16_t flowFlags=0x30;
  memcpy(override+32,&flowFlags,2);
  memcpy(override+36,path+5,16);override[52]=IPPROTO_UDP;
  assert(syscall(502,nc,17,id,16,override,sizeof override)==0);
  int wrong=socket(AF_INET,SOCK_STREAM,0);assert(wrong>=0);
  assert(setsockopt(wrong,SOL_SOCKET,0x1111,override+16,16)==-1&&errno==EPROTOTYPE);
  close(wrong);
  int real=socket(AF_INET,SOCK_DGRAM,0);assert(real>=0);
  assert(!setsockopt(real,SOL_SOCKET,0x1111,override+16,16));close(real);
  assert(syscall(502,nc,4,override+16,16,reply,sizeof reply)==57);
  memcpy(&idx,reply+23,4);assert(idx==1);
  assert(syscall(502,nc,18,override+16,16,NULL,0)==0);
  assert(syscall(502,nc,2,id,16,NULL,0)==0);
  close(listener);close(nc2);close(nc);puts("PASS guest NECP registration and actual socket endpoint");
  puts("done");
}
