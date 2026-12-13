// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <sys/socket.h>
#include <sys/un.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <dirent.h>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <array>
#include <atomic>
#include <cstddef>
#include <utility>
#include <algorithm>
#include <mutex>
#include <vector>
#include "network_source.h"
#ifndef SO_COOKIE
#define SO_COOKIE 57
#endif
namespace idroid::necp_state {
using Id=std::array<uint8_t,16>;
using Bytes=std::vector<uint8_t>;
inline bool zero(const Id& id){return id==Id{};}
inline uint64_t cookie(int fd){
 uint64_t v=0;socklen_t n=sizeof v;
 return !getsockopt(fd,SOL_SOCKET,SO_COOKIE,&v,&n)&&n==sizeof v?v:0;
}
// Linux cookie identifies the socket object, not its recyclable fd number.
// Duplicates retain their identity. A transient dup pins the socket during
// each inspection; no persistent duplicate prolongs a closed connection.
inline int pin(uint64_t key,int hint){
 if(!key)return -1;
 auto check=[&](int fd){int p=fcntl(fd,F_DUPFD_CLOEXEC,0);if(p<0)return -1;
  if(cookie(p)==key)return p;
  close(p);return -1;};
 int p=check(hint);if(p>=0)return p;
 DIR* dir=opendir("/proc/self/fd");if(!dir)return -1;
 while(auto* e=readdir(dir)){
  char* end=nullptr;long fd=strtol(e->d_name,&end,10);
  if(*end||fd<0||fd>INT32_MAX||fd==dirfd(dir)||fd==hint)continue;
  if(cookie(static_cast<int>(fd))==key){p=check(static_cast<int>(fd));if(p>=0)break;}
 }
 closedir(dir);return p;
}
inline void tlv(Bytes& out,uint8_t type,const void* p,uint32_t n){
 out.push_back(type);auto b=reinterpret_cast<const uint8_t*>(&n);
 out.insert(out.end(),b,b+4);
 if(n){b=static_cast<const uint8_t*>(p);out.insert(out.end(),b,b+n);}
}
inline void word(Bytes& out,uint8_t type,uint32_t v){tlv(out,type,&v,4);}
inline bool parameters_valid(const uint8_t* p,size_t n){
 if(!n||n>1024)return false;
 while(n){
  if(n<5)return false;
  uint32_t len;memcpy(&len,p+1,4);
  if(len>n-5)return false;
  p+=5+len;n-=5+len;
 }
 return true;
}
inline bool endpoint(const sockaddr_storage& a,socklen_t n,uint8_t (&out)[28]){
 if((a.ss_family==AF_INET&&n==16)||(a.ss_family==AF_INET6&&n==28)){
  memcpy(out,&a,n);out[0]=uint8_t(n);out[1]=a.ss_family==AF_INET?2:30;return true;
 }
 return false;
}
// An endpoint-specific path must describe the destination, not the
// existence of an unrelated default route. Respect required/prohibited
// guest interfaces; never translate a scoped address into a host index.
struct RequestedPath {
 std::array<uint8_t,28> remote{};
 uint32_t required=0;
 bool prohibit_lo=false,prohibit_en=false,have_remote=false,unsupported=false;
};
inline RequestedPath parse_path(const Bytes& p){
 RequestedPath path;
 if(!parameters_valid(p.data(),p.size())){path.unsupported=true;return path;}
 for(size_t at=0;at<p.size();){
  uint8_t type=p[at];uint32_t n=0;memcpy(&n,p.data()+at+1,4);
  const uint8_t* v=p.data()+at+5;
  if((type==201&&n>=28)||(type==13&&n>=29)){
   if(type==13)++v;
   if((v[0]==16&&v[1]==2)||(v[0]==28&&v[1]==30)){
    path.remote={};memcpy(path.remote.data(),v,v[0]);path.have_remote=true;
   }
  }
  if((type==9||type==100)&&n>0&&n<=16){
   uint32_t iface=(n==4&&!memcmp(v,"lo0",4))?1u:(n==4&&!memcmp(v,"en0",4))?4u:0u;
   if(type==9){if(iface)path.required=iface;else path.unsupported=true;}
   else if(iface==1)path.prohibit_lo=true;
   else if(iface==4)path.prohibit_en=true;
  }
  at+=5+n;
 }
 return path;
}
inline uint32_t get_word(const Bytes& base,uint8_t type){
 for(size_t at=0;at+5<=base.size();){
  uint32_t n=0;memcpy(&n,base.data()+at+1,4);if(n>base.size()-at-5)break;
  if(base[at]==type&&n==4){uint32_t value;memcpy(&value,base.data()+at+5,4);return value;}
  at+=5+n;
 }
 return 0;
}
inline void set_word(Bytes& base,uint8_t type,uint32_t value){
 for(size_t at=0;at+5<=base.size();){
  uint32_t n=0;memcpy(&n,base.data()+at+1,4);if(n>base.size()-at-5)break;
  if(base[at]==type&&n==4){memcpy(base.data()+at+5,&value,4);return;}
  at+=5+n;
 }
}
inline void select_path(Bytes& base,const Bytes& params){
 auto path=parse_path(params);
 if(!path.have_remote&&!path.required&&!path.prohibit_en&&!path.prohibit_lo&&!path.unsupported)return;
 uint32_t flags=get_word(base,7),index=4,mtu=1500;
 bool ok=false;
 if(path.have_remote){
  sockaddr_storage destination{};size_t len=path.remote[0];
  memcpy(&destination,path.remote.data(),len);
  destination.ss_family=path.remote[1]==2?AF_INET:AF_INET6;
  bool local=network_source::loopback(destination);
  index=local?1:4;mtu=local?16384:1500;
  auto source=path.remote;
  ok=!network_source::select(index,source.data(),len);
  flags=ok?(path.remote[1]==2?4u:8u)|0x20u|(local?3u:0u):0u;
 }else if(path.required==1||path.prohibit_en){
  index=1;mtu=16384;
  uint8_t v4[16]={16,2,0,9,127,0,0,1};
  uint8_t v6[28]={28,30,0,9};v6[23]=1;
  bool a=!network_source::select(1,v4,sizeof v4),b=!network_source::select(1,v6,sizeof v6);
  ok=a||b;flags=(a?4u:0u)|(b?8u:0u)|(ok?0x23u:0u);
 }else ok=(flags&0x20)!=0;
 if(path.unsupported||(path.required&&path.required!=index)||(index==1?path.prohibit_lo:path.prohibit_en))ok=false;
 if(!ok){flags=0;index=0;mtu=0;}
 set_word(base,7,flags);set_word(base,5,index);set_word(base,10,mtu);
}
// XNU necp_client_add_flow: packed 36-byte prefix, naturally aligned
// 24-byte stats descriptors, then optional sockaddr and protocol byte.
// On a BSD-only path a zero agent UUID never advertises a Nexus. Register
// the socket flow; a requested but unavailable Skywalk stats mapping
// remains explicitly unallocated (addr=0), as in non-SKYWALK XNU.
struct FlowRequest{
 uint16_t flags=0,count=0;
 uint8_t protocol=0;
 std::array<uint8_t,28> remote{};
 bool override_remote=false;
};
inline int parse_flow_request(const uint8_t* p,size_t n,FlowRequest& r){
 r={};
 if(!p||n<36||n>240)return EINVAL;
 memcpy(&r.flags,p+32,2);memcpy(&r.count,p+34,2);
 static constexpr uint8_t none[16]{};
 if(memcmp(p,none,16)||(r.flags&~0x33u))return ENOTSUP;
 if(r.count>(n-36)/24)return EINVAL;
 size_t at=36;
 for(unsigned i=0;i<r.count;++i,at+=24){
  uint32_t type,version,size;memcpy(&type,p+at,4);memcpy(&version,p+at+4,4);memcpy(&size,p+at+8,4);
  if(type<1||type>3||version!=1||size<16||size>16384)return EINVAL;
 }
 if(r.flags&0x10u){
  if(n-at<2)return EINVAL;
  uint8_t len=p[at],family=p[at+1];
  if(!((len==16&&family==2)||(len==28&&family==30))||len>n-at)return EINVAL;
  memcpy(r.remote.data(),p+at,len);r.override_remote=true;at+=len;
 }
 if(r.flags&0x20u){
  if(at>=n)return EINVAL;
  r.protocol=p[at++];
  if(r.protocol!=IPPROTO_TCP&&r.protocol!=IPPROTO_UDP)return ENOTSUP;
 }
 return 0;
}
inline void clear_unallocated_stats(uint8_t* p,const FlowRequest& r){
 const uint64_t address=0;
 for(unsigned i=0;i<r.count;++i)memcpy(p+36+i*24+16,&address,8);
}
// Source selection is real host routing, without sending packets.
// It detects a changed default source even when the path flags stay equal.
struct DefaultPaths {
 std::array<uint8_t,16> v4{};
 std::array<uint8_t,28> v6{};
 bool operator==(const DefaultPaths&)const=default;
};
inline DefaultPaths default_paths(){
 DefaultPaths p;
 p.v4={16,2,0,9,192,0,2,1};
 p.v6={28,30,0,9,0,0,0,0,0x20,1,0x0d,0xb8};
 p.v6[23]=1;
 if(network_source::select(4,p.v4.data(),p.v4.size()))p.v4={};
 if(network_source::select(4,p.v6.data(),p.v6.size()))p.v6={};
 return p;
}
struct Binding{Id id;uint64_t socket;int hint;Bytes observed;};
struct Flow{Id id;Bytes last;bool unread=true;FlowRequest request;};
struct Client{Id id;Bytes parameters;std::vector<Flow> flows;Bytes last;bool unread=true;};
struct Session{uint64_t key;int hint;std::vector<Client> clients;};
class Registry{
 std::mutex lock;
 std::atomic<bool> active{false};
 std::vector<Session> sessions;
 std::vector<Binding> bindings;
 DefaultPaths paths{};
 bool paths_known=false;
 size_t binding_cursor=0;
 static constexpr size_t max_sessions=64,max_clients=512,max_flows=64,max_bindings=2048;
 Session* session(uint64_t k){
  for(auto& s:sessions)if(s.key==k)return &s;
  return nullptr;
 }
 static Flow* flow(Client& c,const Id& id){
  for(auto& f:c.flows)if(f.id==id)return &f;
  return nullptr;
 }
 Client* client(Session& s,const Id& id){
  for(auto& c:s.clients)if(c.id==id||flow(c,id))return &c;
  return nullptr;
 }
 static bool unread(const Client& c){
  if(c.unread)return true;
  for(const auto& f:c.flows)if(f.unread)return true;
  return false;
 }
 bool known(const Id& id){for(auto& s:sessions)if(client(s,id))return true;return false;}
 void drop(const Id& id){
  bindings.erase(std::remove_if(bindings.begin(),bindings.end(),[&](const Binding& b){return b.id==id;}),bindings.end());
 }
 void erase_client(Client& c){drop(c.id);for(auto& f:c.flows)drop(f.id);}
 void prune(){
  for(auto i=sessions.begin();i!=sessions.end();){
   int p=pin(i->key,i->hint);
   if(p>=0){close(p);++i;continue;}
   for(auto& c:i->clients)erase_client(c);
   i=sessions.erase(i);
  }
  for(auto i=bindings.begin();i!=bindings.end();){
   int p=pin(i->socket,i->hint);
   if(p>=0){close(p);++i;}else i=bindings.erase(i);
  }
 }
 static void notify(int fd){
  // Readiness is level-triggered, not a count of pending changes. Avoid
  // filling the socket queue when many clients change together.
  pollfd ready{fd,POLLIN,0};if(poll(&ready,1,0)>0&&(ready.revents&POLLIN))return;
  sockaddr_un a{};socklen_t n=sizeof a;
  if(!getsockname(fd,reinterpret_cast<sockaddr*>(&a),&n)){
   char marker=1;sendto(fd,&marker,1,MSG_DONTWAIT|MSG_NOSIGNAL,reinterpret_cast<sockaddr*>(&a),n);
  }
 }
 static void clear_notice(int fd,Session& s){
  for(const auto& c:s.clients)if(unread(c))return;
  char ch;for(unsigned i=0;i<256;++i)if(recv(fd,&ch,1,MSG_DONTWAIT)<0)break;
 }
 static void append_flow(Bytes& out,const Binding& b){
  int fd=pin(b.socket,b.hint);if(fd<0)return;
  sockaddr_storage l{},r{};socklen_t ln=sizeof l,rn=sizeof r;
  int type=0;socklen_t tn=sizeof type;
  bool connected=!getsockname(fd,reinterpret_cast<sockaddr*>(&l),&ln)&&
                 !getpeername(fd,reinterpret_cast<sockaddr*>(&r),&rn)&&
                 !getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&tn);
  if(connected&&type==SOCK_STREAM){
   tcp_info info{};socklen_t n=sizeof info;
   connected=!getsockopt(fd,IPPROTO_TCP,TCP_INFO,&info,&n)&&
       (info.tcpi_state==TCP_ESTABLISHED||info.tcpi_state==TCP_CLOSE_WAIT||
        info.tcpi_state==TCP_FIN_WAIT1||info.tcpi_state==TCP_FIN_WAIT2);
   // A half-closed TCP flow still owns its assigned endpoints. A FIN
   // cannot revoke route viability while its opposite direction is open.
  }
  close(fd);
  uint8_t local[28]{},remote[28]{};
  if(!connected||!endpoint(l,ln,local)||!endpoint(r,rn,remote))return;
  // Actual assigned socket endpoints, not a fictional Nexus or migration.
  bool loop=false;
  if(r.ss_family==AF_INET)loop=(ntohl(reinterpret_cast<const sockaddr_in&>(r).sin_addr.s_addr)>>24)==127;
  else {
    const auto& ip=reinterpret_cast<const sockaddr_in6&>(r).sin6_addr;
    loop=IN6_IS_ADDR_LOOPBACK(&ip)||(IN6_IS_ADDR_V4MAPPED(&ip)&&ip.s6_addr[12]==127);
  }
  uint8_t route[28]{};memcpy(route,remote,sizeof route);
  // A connected socket has an assigned endpoint. Route viability is
  // separate: recheck the selected source, never assume Internet access.
  bool viable=!network_source::select(loop?1:4,route,rn);
  if(viable){
   const size_t offset=r.ss_family==AF_INET?4:8;
   const size_t bytes=r.ss_family==AF_INET?4:16;
   viable=!memcmp(route+offset,local+offset,bytes);
  }
  Bytes flow;tlv(flow,16,b.id.data(),16);word(flow,7,0x40|(viable?0x80:0));
  uint32_t iface[2]={0,loop?1u:4u};tlv(flow,8,iface,8);
  tlv(flow,200,local,28);tlv(flow,201,remote,28);
  tlv(out,11,flow.data(),static_cast<uint32_t>(flow.size()));
 }
 void changed_id(const Id& id){
  for(auto& owner:sessions)if(auto* c=client(owner,id)){
    c->unread=true;if(auto* f=flow(*c,id))f->unread=true;
    int fd=pin(owner.key,owner.hint);if(fd>=0){notify(fd);close(fd);}
  }
 }
 Bytes compose(const Client& c,const Id& id,Bytes base){
  auto params=c.parameters;
  for(const auto& f:c.flows)if(f.id==id&&f.request.override_remote){tlv(params,201,f.request.remote.data(),28);break;}
  select_path(base,params);
  tlv(base,1,c.id.data(),16);
  for(const auto& b:bindings)
   if(b.id==id||(id==c.id&&std::any_of(c.flows.begin(),c.flows.end(),[&](const Flow& f){return f.id==b.id;})))append_flow(base,b);
  return base;
 }
public:
 // The autobound datagram socket is NOT connected to itself (so it does
 // not collide with iDroid PF_ROUTE classification). No hidden peer fd.
 int open(unsigned flags){
  if(flags&~2u){errno=ENOTSUP;return -1;}
  int fd=socket(AF_UNIX,SOCK_DGRAM|SOCK_NONBLOCK|SOCK_CLOEXEC,0);if(fd<0)return -1;
  sockaddr_un addr{};addr.sun_family=AF_UNIX;
  if(bind(fd,reinterpret_cast<sockaddr*>(&addr),offsetof(sockaddr_un,sun_path))){int e=errno;close(fd);errno=e;return -1;}
  uint64_t key=cookie(fd);
  std::lock_guard<std::mutex> guard(lock);prune();
  if(!key||sessions.size()>=max_sessions){close(fd);errno=key?ENOSPC:ENOTSUP;return -1;}
  if(sessions.empty()){paths_known=false;binding_cursor=0;}
  sessions.push_back({key,fd,{}});active.store(true,std::memory_order_release);return fd;
 }
 // Called with the process fork lock held, so no child inherits a half-
 // mutated vector. Darwin observers/claim and cross-process sharing are
 // deliberately unsupported in this candidate.
 void before_fork(){lock.lock();}
 void after_fork(bool child){if(child){sessions.clear();bindings.clear();paths_known=false;binding_cursor=0;active.store(false,std::memory_order_release);}lock.unlock();}
 void reset(){std::lock_guard<std::mutex> guard(lock);sessions.clear();bindings.clear();paths_known=false;binding_cursor=0;active.store(false,std::memory_order_release);}
 bool is_session(int fd){if(!active.load(std::memory_order_acquire))return false;std::lock_guard<std::mutex> guard(lock);return session(cookie(fd))!=nullptr;}
 uint64_t close_key(int fd){
  if(!active.load(std::memory_order_acquire))return 0;
  uint64_t key=cookie(fd);if(!key)return 0;
  std::lock_guard<std::mutex> guard(lock);
  if(session(key))return key;
  for(const auto& b:bindings)if(b.socket==key)return key;
  return 0;
 }
 void closed(uint64_t key){
  if(!key)return;
  std::lock_guard<std::mutex> guard(lock);
  if(auto* s=session(key)){
   int p=pin(key,s->hint);if(p>=0){close(p);return;}
   for(auto& c:s->clients)erase_client(c);
   sessions.erase(std::remove_if(sessions.begin(),sessions.end(),[&](const Session& x){return x.key==key;}),sessions.end());
   active.store(!sessions.empty(),std::memory_order_release);
   return;
  }
  for(auto b=bindings.begin();b!=bindings.end();++b){
   if(b->socket!=key)continue;
   int p=pin(key,b->hint);if(p>=0){close(p);return;}
   changed_id(b->id);
   bindings.erase(b);return;
  }
 }
 int add(int fd,const Id& id,const uint8_t* p,size_t n){
  if(zero(id)||!parameters_valid(p,n))return EINVAL;
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  size_t count=0;for(auto& item:sessions)count+=item.clients.size();
  if(count>=max_clients)return ENOSPC;
  if(known(id))return EEXIST;
  s->clients.push_back({id,Bytes(p,p+n),{},{},true});notify(fd);return 0;
 }
 int remove(int fd,const Id& id,bool flow){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,id);if(!c)return ENOENT;
  if(flow){
   auto i=std::find_if(c->flows.begin(),c->flows.end(),[&](const Flow& f){return f.id==id;});if(i==c->flows.end())return ENOENT;
   drop(id);c->flows.erase(i);c->unread=true;notify(fd);
  }else{
   if(c->id!=id)return ENOENT;
   erase_client(*c);
   s->clients.erase(std::remove_if(s->clients.begin(),s->clients.end(),[&](const Client& x){return x.id==id;}),s->clients.end());
   clear_notice(fd,*s);
  }
  return 0;
 }
 int add_flow(int fd,const Id& parent,const Id& flow,const FlowRequest& request={}){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,parent);if(!c||c->id!=parent)return ENOENT;
  if(zero(flow)||known(flow))return EEXIST;
  if(c->flows.size()>=max_flows)return ENOSPC;
  c->flows.push_back({flow,{},true,request});c->unread=true;notify(fd);return 0;
 }
 int copy_parameters(int fd,const Id& id,uint8_t* out,size_t cap,size_t& n){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,id);if(!c)return ENOENT;if(cap<c->parameters.size())return EINVAL;
  n=c->parameters.size();memcpy(out,c->parameters.data(),n);return 0;
 }
 int associate(int fd,const Id& id){
  uint64_t key=cookie(fd);if(!key)return EBADF;
  std::lock_guard<std::mutex> guard(lock);
  if(!zero(id)&&!known(id))return ENOENT;
  for(auto& owner:sessions)if(auto* c=client(owner,id))if(auto* f=flow(*c,id))if(f->request.protocol){
   int protocol=0;socklen_t n=sizeof protocol;
   if(getsockopt(fd,SOL_SOCKET,SO_PROTOCOL,&protocol,&n)<0)return errno;
   if(protocol!=f->request.protocol)return EPROTOTYPE;
  }
  auto old=std::find_if(bindings.begin(),bindings.end(),[&](const Binding& b){return b.socket==key;});
  if(old!=bindings.end()){
   if(old->id==id)return 0;
   Id retired=old->id;bindings.erase(old);changed_id(retired);
  }
  if(zero(id))return 0;
  if(bindings.size()>=max_bindings){prune();if(bindings.size()>=max_bindings)return ENOSPC;}
  Binding b{id,key,fd,{}};append_flow(b.observed,b);
  bindings.push_back(std::move(b));changed_id(id);return 0;
 }
 Id association(int fd){
  std::lock_guard<std::mutex> guard(lock);uint64_t key=cookie(fd);
  for(auto& b:bindings)if(b.socket==key)return b.id;
  return {};
 }
 // Called only on real connect/completion events. No synthetic viability
 // or network reachability. Duplicate notifications for the same endpoint
 // state are suppressed.
 void socket_changed(int fd){
  if(!active.load(std::memory_order_acquire))return;
  uint64_t key=cookie(fd);if(!key)return;
  std::lock_guard<std::mutex> guard(lock);
  for(auto& b:bindings)if(b.socket==key){
   Bytes current;append_flow(current,b);
   if(current!=b.observed){b.observed=std::move(current);changed_id(b.id);}
   return;
  }
 }
 // Check default source changes and a bounded round-robin subset of
 // real bound sockets, including changes without a guest syscall hook.
 // This is a BSD path change notification, not Skywalk migration.
 void tick(){
  if(!active.load(std::memory_order_acquire))return;
  auto current=default_paths();
  std::lock_guard<std::mutex> guard(lock);
  if(sessions.empty())return;
  if(paths_known&&current!=paths){
   for(auto& owner:sessions){
    bool any=false;
    for(auto& c:owner.clients){
     c.unread=true;for(auto& f:c.flows)f.unread=true;any=true;
    }
    if(any){int fd=pin(owner.key,owner.hint);if(fd>=0){notify(fd);close(fd);}}
   }
  }
  paths=current;paths_known=true;
  const size_t count=std::min<size_t>(16,bindings.size());
  for(size_t i=0;i<count;++i){
   if(binding_cursor>=bindings.size())binding_cursor=0;
   auto& b=bindings[binding_cursor++];
   Bytes observed;append_flow(observed,b);
   if(observed!=b.observed){b.observed=std::move(observed);changed_id(b.id);}
  }
 }
 int result(int fd,const Id& requested,Bytes base,uint8_t* out,size_t cap,size_t& n,bool updated,bool final=false){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  Id id=requested;Client* c=nullptr;
  if(zero(id)){
   for(auto& candidate:s->clients)if(unread(candidate)){c=&candidate;break;}
   if(!c){clear_notice(fd,*s);return ENOENT;}
   id=c->id;
  }else c=client(*s,id);
  if(!c)return ENOENT;
  auto* f=flow(*c,id);
  Bytes bytes=compose(*c,id,base);
  if(updated&&!(f?(f->unread||c->unread):unread(*c))&&bytes==(f?f->last:c->last)){
    n=0;clear_notice(fd,*s);return 0;
  }
  if(bytes.size()>cap&&!final)return EINVAL;
  // Match Darwin's FINAL behavior: discard an unread result on a short
  // buffer, rather than waking the caller forever for the same result.
  if(bytes.size()<=cap){n=bytes.size();memcpy(out,bytes.data(),n);}
  else n=0;
  c->unread=false;
  if(f){f->last=std::move(bytes);f->unread=false;}
  else {
    c->last=std::move(bytes);
    for(auto& item:c->flows){item.last=compose(*c,item.id,base);item.unread=false;}
  }
  clear_notice(fd,*s);return n?0:EINVAL;
 }
};
}
