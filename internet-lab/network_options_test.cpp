// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_options.h"
#include <sys/socket.h>
#include <unistd.h>
#include <cassert>
#include <cstdio>
#include <initializer_list>
using idroid::network_options::translate;
static void check(int fd,int level,int darwin,int native,int value){
  assert(translate(level,darwin)==native);
  assert(!setsockopt(fd,level,native,&value,sizeof value));
  int actual=-1;socklen_t n=sizeof actual;
  assert(!getsockopt(fd,level,native,&actual,&n)&&n==sizeof actual&&actual==value);
}

static void check_readable(){
  int f[2];int count=-1;
  for(int type:{SOCK_STREAM,SOCK_DGRAM}){
    assert(!socketpair(AF_UNIX,type,0,f));
    assert(!idroid::network_options::readable_bytes(f[1],count)&&count==0);
    assert(send(f[0],"abc",3,0)==3&&send(f[0],"1234567",7,0)==7);
    int expected=type==SOCK_STREAM?10:3;
    assert(!idroid::network_options::readable_bytes(f[1],count)&&count==expected);
    assert(!idroid::network_options::readable_bytes(f[1],count)&&count==expected);
    char b[16];assert(recv(f[1],b,sizeof b,0)==expected);
    if(type==SOCK_DGRAM){
      assert(!idroid::network_options::readable_bytes(f[1],count)&&count==7);
      assert(recv(f[1],b,sizeof b,0)==7);
    }
    assert(!idroid::network_options::readable_bytes(f[1],count)&&count==0);
    close(f[0]);close(f[1]);
  }
  assert(idroid::network_options::readable_bytes(-1,count)<0&&errno==EBADF);
}

int main(){
 check_readable();
 for(int i=0;i<1000;i++){
   int a=socket(AF_INET,SOCK_STREAM,0),b=socket(AF_INET6,SOCK_DGRAM,0);
   assert(a>=0&&b>=0);
   check(a,IPPROTO_TCP,1,TCP_NODELAY,1);check(a,IPPROTO_TCP,0x10,TCP_KEEPIDLE,30);
   check(a,IPPROTO_TCP,0x101,TCP_KEEPINTVL,5);check(a,IPPROTO_TCP,0x102,TCP_KEEPCNT,3);
   check(a,IPPROTO_TCP,0x201,TCP_NOTSENT_LOWAT,16384);
   check(a,IPPROTO_IP,4,IP_TTL,64);check(a,IPPROTO_IP,3,IP_TOS,0x20);
   check(b,IPPROTO_IPV6,4,IPV6_UNICAST_HOPS,64);check(b,IPPROTO_IPV6,27,IPV6_V6ONLY,1);
   check(b,IPPROTO_IPV6,36,IPV6_TCLASS,0x20);
   assert(translate(IPPROTO_TCP,0x7fff)==-1&&translate(IPPROTO_IPV6,0x7fff)==-1);
   close(a);close(b);
 }
 puts("PASS: 10000 real socket option round trips and unknown option rejection");
}
