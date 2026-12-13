// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/necp_state.h"
#include "../../kernel/necp_interface.h"
#include "../../kernel/socket_notes.h"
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

static void check_flow_request(){
 uint8_t req[36+24+16+1]{};
 uint16_t flags=0x33,count=1;
 memcpy(req+32,&flags,2);memcpy(req+34,&count,2);
 uint32_t type=3,version=1,size=256;
 memcpy(req+36,&type,4);memcpy(req+40,&version,4);memcpy(req+44,&size,4);
 const uint8_t address[16]={16,2,0,9,127,0,0,1};
 memcpy(req+60,address,16);req[76]=IPPROTO_UDP;
 FlowRequest r;
 assert(!parse_flow_request(req,sizeof req,r)&&r.override_remote&&r.protocol==IPPROTO_UDP&&r.count==1);
 assert(!memcmp(r.remote.data(),address,sizeof address));
 assert(parse_flow_request(req,sizeof req-1,r)==EINVAL);
 req[0]=1;assert(parse_flow_request(req,sizeof req,r)==ENOTSUP);req[0]=0;
 assert(!parse_flow_request(req,sizeof req,r));
 Registry reg;int s=reg.open(0);assert(s>=0);
 Id id{},f{};id[0]=1;f[0]=2;f[9]=1;
 uint8_t p[]={11,1,0,0,0,6};assert(!reg.add(s,id,p,sizeof p));
 assert(!reg.add_flow(s,id,f,r));
 int tcp=socket(AF_INET,SOCK_STREAM,0),udp=socket(AF_INET,SOCK_DGRAM,0);
 assert(tcp>=0&&udp>=0&&reg.associate(tcp,f)==EPROTOTYPE&&!reg.associate(udp,f));
 Bytes base;word(base,7,0x24);word(base,5,4);word(base,10,1500);
 uint8_t out[512];size_t n=0;
 assert(!reg.result(s,f,base,out,sizeof out,n,false));
 Bytes result(out,out+n);assert(get_word(result,5)==1&&get_word(result,7)==0x27);
 uint64_t marker=42;memcpy(req+52,&marker,8);clear_unallocated_stats(req,r);
 memcpy(&marker,req+52,8);assert(marker==0);
 close(tcp);close(udp);close(s);
 puts("PASS: native socket flow override address/protocol, optional unallocated Skywalk stats and validation");
}

static void check_interface(){
 auto d=idroid::necp_interface::build(1,htonl(0x7f000001),htonl(0xff000000),false,false);
 assert(!strcmp(d.name,"lo0")&&d.index==1&&d.type==1&&d.mtu==16384);
 assert(d.netmask==htonl(0xff000000)&&!(d.flags&0x100)&&d.flags&0x80);
 d=idroid::necp_interface::build(4,htonl(0xc0000202),htonl(0xffffff00),true,true);
 assert(d.index==4&&d.type==2&&d.mtu==1500&&d.broadcast==htonl(0xc00002ff));
 assert((d.flags&0x3180)==0x3180&&d.v4_signature.length==0&&d.tso4==0);
 assert(!idroid::necp_interface::build(99,0,0,false,false).index);
 puts("PASS: actual Darwin NECP interface ABI and guest topology fields");
}
static void check_tick(){
 Registry reg;int s=reg.open(0);assert(s>=0);
 Id id{};id[0]=7;uint8_t params[]={11,1,0,0,0,17};assert(!reg.add(s,id,params,sizeof params));
 int a=socket(AF_INET,SOCK_DGRAM,0),b=socket(AF_INET,SOCK_DGRAM,0);assert(a>=0&&b>=0);
 sockaddr_in dst{};dst.sin_family=AF_INET;dst.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
 socklen_t len=sizeof dst;assert(!bind(b,reinterpret_cast<sockaddr*>(&dst),len));
 assert(!getsockname(b,reinterpret_cast<sockaddr*>(&dst),&len));
 assert(!connect(a,reinterpret_cast<sockaddr*>(&dst),len)&&!reg.associate(a,id));
 Bytes base;word(base,7,0x24);uint8_t out[512];size_t n=0;
 assert(!reg.result(s,id,base,out,sizeof out,n,false)&&n>30);
 reg.tick();pollfd ready{s,POLLIN,0};assert(poll(&ready,1,0)==0);
 // A real host disconnect without socket_changed(): the periodic scan
 // must discover it, notify once and remove the assigned endpoint.
 sockaddr disconnect{};disconnect.sa_family=AF_UNSPEC;
 assert(!connect(a,&disconnect,sizeof disconnect));
 reg.tick();assert(poll(&ready,1,0)==1);
 assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n==30);
 reg.tick();assert(poll(&ready,1,0)==0);
 assert(!connect(a,reinterpret_cast<sockaddr*>(&dst),len));
 reg.tick();assert(poll(&ready,1,0)==1);
 assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n>30);
 close(a);close(b);close(s);
 puts("PASS: periodic real UDP path disconnect/reconnect notifications");
}
static void check_tcp_fin(){
 namespace notes=idroid::socket_notes;
 for(int i=0;i<100;i++){
  Registry reg;int s=reg.open(0);assert(s>=0);
  Id id{};id[0]=42;uint8_t params[]={11,1,0,0,0,6};assert(!reg.add(s,id,params,sizeof params));
  int listener=socket(AF_INET,SOCK_STREAM,0),client=socket(AF_INET,SOCK_STREAM,0);
  assert(listener>=0&&client>=0);
  sockaddr_in a{};a.sin_family=AF_INET;a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
  socklen_t len=sizeof a;assert(!bind(listener,reinterpret_cast<sockaddr*>(&a),len)&&!listen(listener,1));
  assert(!getsockname(listener,reinterpret_cast<sockaddr*>(&a),&len));
  assert(!connect(client,reinterpret_cast<sockaddr*>(&a),len));
  int peer=accept(listener,nullptr,nullptr);assert(peer>=0&&!reg.associate(client,id));
  Bytes base;word(base,7,0x24);uint8_t out[512];size_t n=0;
  assert(!reg.result(s,id,base,out,sizeof out,n,false)&&n>30);
  pollfd notice{s,POLLIN,0};assert(poll(&notice,1,0)==0);
  int ep=epoll_create1(EPOLL_CLOEXEC);assert(ep>=0);
  uint32_t wanted=notes::read_closed|notes::disconnected;
  epoll_event ev{};ev.events=notes::interest(true,wanted,0);assert(!epoll_ctl(ep,EPOLL_CTL_ADD,client,&ev));
  assert(send(peer,"payload",7,0)==7&&!shutdown(peer,SHUT_WR));
  assert(epoll_wait(ep,&ev,1,1000)==1&&(ev.events&EPOLLRDHUP)&&!(ev.events&EPOLLHUP));
  bool established=true;assert(notes::transition(established,ev.events)==notes::read_closed);
  assert(!(notes::interest(true,wanted,notes::read_closed)&EPOLLRDHUP));
  reg.socket_changed(client);reg.tick();assert(poll(&notice,1,0)==0);
  assert(!reg.result(s,id,base,out,sizeof out,n,false)&&n>30);
  char bytes[8]{};assert(recv(client,bytes,7,MSG_WAITALL)==7&&!memcmp(bytes,"payload",7));
  assert(recv(client,bytes,1,0)==0&&send(client,"x",1,0)==1&&recv(peer,bytes,1,0)==1&&bytes[0]=='x');
  assert(!shutdown(client,SHUT_WR));
  ev.events=notes::interest(true,wanted,notes::read_closed);assert(!epoll_ctl(ep,EPOLL_CTL_MOD,client,&ev));
  assert(epoll_wait(ep,&ev,1,1000)==1&&(ev.events&EPOLLHUP));
  assert(notes::transition(established,ev.events)&notes::disconnected);
  reg.socket_changed(client);assert(poll(&notice,1,0)==1);
  assert(!reg.result(s,id,base,out,sizeof out,n,true)&&n==30);
  close(ep);close(peer);close(client);close(listener);close(s);
 }
 puts("PASS: 100 real TCP FIN transitions preserve assigned NECP endpoints and opposite-direction payload");
}
int main(){
 check_tcp_fin();
 check_interface();
 check_tick();
 check_path();
 check_flow_request();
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
