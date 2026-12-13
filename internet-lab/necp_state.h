// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <sys/socket.h>
#include <sys/un.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <dirent.h>
#include <fcntl.h>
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
struct Binding{Id id;uint64_t socket;int hint;};
struct Client{Id id;Bytes parameters;std::vector<Id> flows;Bytes last;bool unread=true;};
struct Session{uint64_t key;int hint;std::vector<Client> clients;};
class Registry{
 std::mutex lock;
 std::atomic<bool> active{false};
 std::vector<Session> sessions;
 std::vector<Binding> bindings;
 static constexpr size_t max_sessions=64,max_clients=512,max_flows=64,max_bindings=2048;
 Session* session(uint64_t k){
  for(auto& s:sessions)if(s.key==k)return &s;
  return nullptr;
 }
 Client* client(Session& s,const Id& id){
  for(auto& c:s.clients)if(c.id==id||std::find(c.flows.begin(),c.flows.end(),id)!=c.flows.end())return &c;
  return nullptr;
 }
 bool known(const Id& id){for(auto& s:sessions)if(client(s,id))return true;return false;}
 void drop(const Id& id){
  bindings.erase(std::remove_if(bindings.begin(),bindings.end(),[&](const Binding& b){return b.id==id;}),bindings.end());
 }
 void erase_client(Client& c){drop(c.id);for(auto& f:c.flows)drop(f);}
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
  sockaddr_un a{};socklen_t n=sizeof a;
  if(!getsockname(fd,reinterpret_cast<sockaddr*>(&a),&n)){
   char marker=1;sendto(fd,&marker,1,MSG_DONTWAIT|MSG_NOSIGNAL,reinterpret_cast<sockaddr*>(&a),n);
  }
 }
 static void clear_notice(int fd,Session& s){
  for(const auto& c:s.clients)if(c.unread)return;
  char ch;while(recv(fd,&ch,1,MSG_DONTWAIT)>0){}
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
   connected=!getsockopt(fd,IPPROTO_TCP,TCP_INFO,&info,&n)&&info.tcpi_state==TCP_ESTABLISHED;
  }
  close(fd);
  uint8_t local[28]{},remote[28]{};
  if(!connected||!endpoint(l,ln,local)||!endpoint(r,rn,remote))return;
  // Actual assigned socket endpoints, not a fictional Nexus or migration.
  bool loop=(r.ss_family==AF_INET?
     (reinterpret_cast<const uint8_t*>(&reinterpret_cast<const sockaddr_in&>(r).sin_addr)[0]==127):
     IN6_IS_ADDR_LOOPBACK(&reinterpret_cast<const sockaddr_in6&>(r).sin6_addr));
  Bytes flow;tlv(flow,16,b.id.data(),16);word(flow,7,0x40);
  uint32_t iface[2]={0,loop?1u:4u};tlv(flow,8,iface,8);
  tlv(flow,200,local,28);tlv(flow,201,remote,28);
  tlv(out,11,flow.data(),static_cast<uint32_t>(flow.size()));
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
  sessions.push_back({key,fd,{}});active.store(true,std::memory_order_release);return fd;
 }
 // Called with the process fork lock held, so no child inherits a half-
 // mutated vector. Darwin observers/claim and cross-process sharing are
 // deliberately unsupported in this candidate.
 void before_fork(){lock.lock();}
 void after_fork(bool child){if(child){sessions.clear();bindings.clear();active.store(false,std::memory_order_release);}lock.unlock();}
 void reset(){std::lock_guard<std::mutex> guard(lock);sessions.clear();bindings.clear();active.store(false,std::memory_order_release);}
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
   for(auto& owner:sessions)if(auto* c=client(owner,b->id)){
    c->unread=true;int session_fd=pin(owner.key,owner.hint);
    if(session_fd>=0){notify(session_fd);close(session_fd);}
   }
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
   auto i=std::find(c->flows.begin(),c->flows.end(),id);if(i==c->flows.end())return ENOENT;
   drop(id);c->flows.erase(i);c->unread=true;notify(fd);
  }else{
   if(c->id!=id)return ENOENT;
   erase_client(*c);
   s->clients.erase(std::remove_if(s->clients.begin(),s->clients.end(),[&](const Client& x){return x.id==id;}),s->clients.end());
   clear_notice(fd,*s);
  }
  return 0;
 }
 int add_flow(int fd,const Id& parent,const Id& flow){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,parent);if(!c||c->id!=parent)return ENOENT;
  if(zero(flow)||known(flow))return EEXIST;
  if(c->flows.size()>=max_flows)return ENOSPC;
  c->flows.push_back(flow);c->unread=true;notify(fd);return 0;
 }
 int copy_parameters(int fd,const Id& id,uint8_t* out,size_t cap,size_t& n){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,id);if(!c)return ENOENT;if(cap<c->parameters.size())return ERANGE;
  n=c->parameters.size();memcpy(out,c->parameters.data(),n);return 0;
 }
 int associate(int fd,const Id& id){
  uint64_t key=cookie(fd);if(!key)return EBADF;
  std::lock_guard<std::mutex> guard(lock);
  if(!zero(id)&&!known(id))return ENOENT;
  bindings.erase(std::remove_if(bindings.begin(),bindings.end(),[&](const Binding& b){return b.socket==key;}),bindings.end());
  if(zero(id))return 0;
  if(bindings.size()>=max_bindings){prune();if(bindings.size()>=max_bindings)return ENOSPC;}
  bindings.push_back({id,key,fd});return 0;
 }
 Id association(int fd){
  std::lock_guard<std::mutex> guard(lock);uint64_t key=cookie(fd);
  for(auto& b:bindings)if(b.socket==key)return b.id;
  return {};
 }
 int result(int fd,const Id& id,Bytes base,uint8_t* out,size_t cap,size_t& n,bool updated){
  std::lock_guard<std::mutex> guard(lock);auto* s=session(cookie(fd));if(!s)return EBADF;
  auto* c=client(*s,id);if(!c)return ENOENT;
  for(const auto& b:bindings)
   if(b.id==id||(id==c->id&&std::find(c->flows.begin(),c->flows.end(),b.id)!=c->flows.end()))append_flow(base,b);
  if(updated&&c->id==id&&!c->unread&&base==c->last){n=0;clear_notice(fd,*s);return 0;}
  if(base.size()>cap)return ERANGE;
  n=base.size();if(n)memcpy(out,base.data(),n);
  if(c->id==id){c->last=std::move(base);c->unread=false;clear_notice(fd,*s);}
  return 0;
 }
};
}
