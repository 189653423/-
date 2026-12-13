// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_options.h"
#include <sys/socket.h>
#include <unistd.h>
#include <cassert>
#include <cstdio>
using idroid::network_options::translate;
static void check(int fd,int level,int darwin,int native,int value){
  assert(translate(level,darwin)==native);
  assert(!setsockopt(fd,level,native,&value,sizeof value));
  int actual=-1;socklen_t n=sizeof actual;
  assert(!getsockopt(fd,level,native,&actual,&n)&&n==sizeof actual&&actual==value);
}
int main(){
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
