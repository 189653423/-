// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/necp_state.h"
#include <arpa/inet.h>
#include <poll.h>
#include <sys/wait.h>
#include <cassert>
#include <cstdio>
using namespace idroid::necp_state;
static void check_path(){
 for(int i=0;i<1000;i++){
  Bytes base;word(base,7,0x24);word(base,5,4);word(base,10,1500);
  uint8_t ep4[28]={16,2,0,9,127,0,0,1},ep6[28]={28,30,0,9};ep6[23]=1;
  for(auto* ep:{ep4,ep6}){
   Bytes p;tlv(p,201,ep,28);
   auto b=base;select_path(b,p);
   assert(get_word(b,5)==1&&get_word(b,10)==16384);
   assert(get_word(b,7)==(ep[1]==2?0x27u:0x2bu));
   tlv(p,9,"en0",4);b=base;select_path(b,p);
   assert(!get_word(b,7)&&!get_word(b,5));
   p.clear();tlv(p,201,ep,28);tlv(p,100,"lo0",4);
   b=base;select_path(b,p);assert(!get_word(b,7)&&!get_word(b,5));
  }
  Bytes p;tlv(p,9,"lo0",4);auto b=base;select_path(b,p);
  assert(get_word(b,7)==0x2f&&get_word(b,5)==1);
  p.clear();tlv(p,9,"xx0",4);b=base;select_path(b,p);assert(!get_word(b,7));
 }
 puts("PASS: 8000 endpoint-specific NECP paths and interface constraints");
}
int main(){
 check_path();
 Registry reg;uint8_t params[]={11,2,0,0,0,17,0};
 for(int i=0;i<1000;i++){
  int s=reg.open(0),other=reg.open(0);assert(s>=0&&other>=0);
  Id id{},flow{};id[0]=1;flow[0]=2;flow[9]=1;
  assert(reg.add(s,id,params,sizeof params)==0);
  assert(reg.add(s,id,params,sizeof params)==EEXIST);
  assert(reg.add_flow(s,id,flow)==0&&reg.add_flow(other,id,flow)==ENOENT);
  uint8_t out[512];size_t n=0;
  assert(reg.copy_parameters(other,id,out,sizeof out,n)==ENOENT);
  assert(reg.copy_parameters(s,id,out,1,n)==EINVAL);
  assert(!reg.copy_parameters(s,id,out,sizeof out,n)&&n==sizeof params&&!memcmp(out,params,n));
  pollfd ready{s,POLLIN,0};assert(poll(&ready,1,0)==1);
  int a=socket(AF_INET,SOCK_DGRAM,0),b=socket(AF_INET,SOCK_DGRAM,0);assert(a>=0&&b>=0);
  sockaddr_in address{};address.sin_family=AF_INET;address.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
  socklen_t len=sizeof address;
  assert(!bind(b,reinterpret_cast<sockaddr*>(&address),len));
  assert(!getsockname(b,reinterpret_cast<sockaddr*>(&address),&len));
  assert(!reg.associate(a,flow)&&reg.association(a)==flow);
  Bytes base;word(base,7,0x24);
  const size_t plain=base.size()+21;
  assert(!reg.result(s,Id{},base,out,sizeof out,n,true)&&n==plain&&out[9]==1&&!memcmp(out+14,id.data(),16));
  assert(poll(&ready,1,0)==0);
  assert(reg.result(s,Id{},base,out,sizeof out,n,true)==ENOENT);
  assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n==0);
  assert(!connect(a,reinterpret_cast<sockaddr*>(&address),len));
  reg.socket_changed(a);
  assert(poll(&ready,1,0)==1);
  assert(!reg.result(s,flow,base,out,sizeof out,n,true)&&n>plain&&out[plain]==11);
  assert(!reg.result(s,flow,base,out,sizeof out,n,true)&&n==0);
  reg.socket_changed(a);assert(poll(&ready,1,0)==0);
  assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n>plain&&out[plain]==11);
  int dupfd=dup(a);assert(dupfd>=0);close(a);
  assert(reg.association(dupfd)==flow);
  assert(!reg.result(s,id,base,out,sizeof out,n,false)&&n>plain);
  close(dupfd);
  assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n==plain);
  assert(!reg.remove(s,flow,true)&&reg.remove(s,flow,true)==ENOENT);
  assert(poll(&ready,1,0)==1);
  assert(reg.result(s,Id{},base,out,1,n,true,true)==EINVAL);
  assert(poll(&ready,1,0)==0&&reg.result(s,Id{},base,out,sizeof out,n,true)==ENOENT);
  int copy=dup(s);assert(copy>=0);uint64_t key=cookie(s);close(s);reg.closed(key);
  assert(!reg.copy_parameters(copy,id,out,sizeof out,n));
  assert(!reg.remove(copy,id,false)&&reg.remove(copy,id,false)==ENOENT);
  close(copy);reg.closed(key);int fresh=reg.open(0);assert(fresh>=0);
  assert(reg.copy_parameters(fresh,id,out,sizeof out,n)==ENOENT);
  close(fresh);close(other);close(b);
 }
 int s=reg.open(0);Id id{};id[0]=3;assert(!reg.add(s,id,params,sizeof params));
 reg.before_fork();pid_t p=fork();reg.after_fork(p==0);
 if(!p)_exit(reg.is_session(s)?1:0);
 int status=0;assert(p>0&&waitpid(p,&status,0)==p&&status==0&&reg.is_session(s));close(s);
 puts("PASS: 1000 real NECP registration/flow lifecycles, descriptor alias/reuse, endpoint TLVs, readiness, fork isolation");
}
