// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/tcp_readiness.h"
#include <cassert>
#include <cstdio>
#include <poll.h>
#include <unistd.h>
#include <arpa/inet.h>
using idroid::tcp_readiness::fresh;
int main(){
 for(int i=0;i<1000;++i){
  int tcp=socket(AF_INET,SOCK_STREAM,0),listener=socket(AF_INET,SOCK_STREAM,0),udp=socket(AF_INET,SOCK_DGRAM,0);
  assert(tcp>=0&&listener>=0&&udp>=0);
  assert(fresh(tcp,false)&&!fresh(tcp,true)&&!fresh(udp,false));
  pollfd p{tcp,POLLIN,0};assert(poll(&p,1,0)==1&&(p.revents&POLLHUP));
  sockaddr_in a{};a.sin_family=AF_INET;a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
  assert(!bind(listener,(sockaddr*)&a,sizeof a));assert(fresh(listener,false));
  assert(!listen(listener,1)&&!fresh(listener,false));
  socklen_t n=sizeof a;assert(!getsockname(listener,(sockaddr*)&a,&n));
  assert(!connect(tcp,(sockaddr*)&a,n)&&!fresh(tcp,true));
  int peer=accept(listener,nullptr,nullptr);assert(peer>=0&&!fresh(peer,false));
  assert(!shutdown(peer,SHUT_WR));p.revents=0;assert(poll(&p,1,1000)==1);
  char ch;assert(read(tcp,&ch,1)==0&&!fresh(tcp,true));
  close(peer);close(tcp);close(listener);close(udp);
 }
 puts("PASS: 1000 fresh TCP/listener/connected/EOF readiness cycles");
}
