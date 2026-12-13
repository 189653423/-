// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/network_cmsg.h"
#include <arpa/inet.h>
#include <cassert>
#include <cstdio>
#include <unistd.h>
using namespace idroid::network_cmsg;
static void check(int family) {
 int a=socket(family,SOCK_DGRAM,0),b=socket(family,SOCK_DGRAM,0);assert(a>=0&&b>=0);
 sockaddr_storage addr{};addr.ss_family=family;
 socklen_t n;
 int level=family==AF_INET?IPPROTO_IP:IPPROTO_IPV6;
 int one=1;
 if(family==AF_INET){
   auto& v=reinterpret_cast<sockaddr_in&>(addr);v.sin_addr.s_addr=htonl(INADDR_LOOPBACK);n=sizeof v;
   assert(!setsockopt(b,level,IP_RECVTOS,&one,4));assert(!setsockopt(b,level,IP_RECVTTL,&one,4));
 }else{
   auto& v=reinterpret_cast<sockaddr_in6&>(addr);v.sin6_addr=in6addr_loopback;n=sizeof v;
   assert(!setsockopt(b,level,IPV6_RECVTCLASS,&one,4));assert(!setsockopt(b,level,IPV6_RECVHOPLIMIT,&one,4));
 }
 assert(!bind(b,reinterpret_cast<sockaddr*>(&addr),n));assert(!getsockname(b,reinterpret_cast<sockaddr*>(&addr),&n));
 char payload='Q';iovec iov{&payload,1};
 int traffic=2;auto r=outgoing(level,family==AF_INET?3:36,&traffic,4);assert(r.valid);
 std::vector<uint8_t> native;
 append_native(native,r.level,r.type,&r.value,4);
 msghdr m{};m.msg_name=&addr;m.msg_namelen=n;m.msg_iov=&iov;m.msg_iovlen=1;m.msg_control=native.data();m.msg_controllen=native.size();
 assert(sendmsg(a,&m,0)==1);
 alignas(cmsghdr) uint8_t control[128];m={};m.msg_iov=&iov;m.msg_iovlen=1;m.msg_control=control;m.msg_controllen=sizeof control;
 assert(recvmsg(b,&m,0)==1);
 unsigned seen=0;uint8_t guest[32];uint32_t at=0;bool trunc=false;
 for(auto* c=CMSG_FIRSTHDR(&m);c;c=CMSG_NXTHDR(&m,c)){
   auto p=incoming(c->cmsg_level,c->cmsg_type,CMSG_DATA(c),c->cmsg_len-CMSG_LEN(0));
   if(!p.valid)continue;
   if(p.type==(family==AF_INET?27:36)){assert(p.value==2);seen|=1;}
   if(p.type==(family==AF_INET?24:47)){assert(p.value>0);seen|=2;}
   assert(append_guest(guest,sizeof guest,at,p,&trunc));
 }
 assert(seen==3&&at==32&&!trunc);
 uint32_t old=at;assert(!append_guest(guest,sizeof guest,at,r,&trunc)&&at==old&&trunc);
 close(a);close(b);
}
int main(){
 for(int i=0;i<1000;i++){check(AF_INET);check(AF_INET6);}
 puts("PASS: 2000 real dual-stack UDP sends and ECN/hop-limit control conversions; bounded guest output");
}
