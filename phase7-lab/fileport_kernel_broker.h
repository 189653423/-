// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
// Offline kernel integration candidate. The existing shared Mach arena is
// NOT a hostile-native-code security boundary. Do not enable credential use.
#include "fileport_broker.h"
#include "ipc.h"
#include "proc.h"
#include "log.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <dirent.h>
#include <poll.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/un.h>
#include <sys/wait.h>

namespace idroid::fileport_kernel {
using namespace security::broker_wire;
inline sockaddr_un address{};
inline socklen_t address_len = 0;
inline pid_t broker_pid = -1;
inline bool timeouts(int fd) {
  timeval tv{2,0};
  return setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv)==0 &&
      setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv)==0;
}
inline bool peer(int fd,ucred& who) {
  socklen_t n=sizeof who;
  return getsockopt(fd,SOL_SOCKET,SO_PEERCRED,&who,&n)==0 &&
      n==sizeof who && who.uid==getuid() && who.pid>0;
}
inline bool clean_fds(int owner,int ready) {
  DIR* dir=opendir("/proc/self/fd");
  if(!dir) return false;
  int listing=dirfd(dir);
  for(;;) {
    errno=0;
    dirent* ent=readdir(dir);
    if(!ent) { int err=errno; closedir(dir); return err==0; }
    char* end=nullptr;
    long n=strtol(ent->d_name,&end,10);
    if(*end || n<0 || n>INT32_MAX || n==listing || n==owner || n==ready || n==kLogFd) continue;
    close(static_cast<int>(n));
  }
}
class Owner {
  security::FileportLeaseTable<> leases_;
  struct Record { uint64_t token=0,key=0; };
  std::array<Record,4096> records_{};
  using Clock=std::chrono::steady_clock;
  Clock::time_point last_=Clock::now();
 public:
  void reap(bool force=false) {
    auto now=Clock::now();
    if(!force && now-last_<std::chrono::milliseconds(100)) return;
    last_=now;
    // The port generation is checked in addition to the lease generation.
    // Queued or transferred send rights keep the port alive.
    for(auto& r:records_) if(r.token && !ipc::fileport_live(r.key,r.token)) {
      leases_.release(r.token);
      r={};
    }
  }
  void request(int conn) {
    if(!timeouts(conn)) return;
    ucred who{};
    if(!peer(conn,who)) return;
    int32_t pid=0;
    int task=-1;
    // Do not wait for a packet from a same-UID host process which is not a
    // registered live guest. Recheck task identity after the bounded read.
    if(!proc::fileport_peer(who.pid,&pid,&task)) return;
    Received in;
    if(!receive_packet(conn,in)) return;
    int32_t checked_pid=0;
    int checked_task=-1;
    if(!proc::fileport_peer(who.pid,&checked_pid,&checked_task) ||
       checked_pid!=pid || checked_task!=task) return;
    auto p=in.packet;
    Packet out{p.token,p.op,0};
    if(p.error) return;
    if(p.op==Create && !p.token && in.count==1) {
      uint64_t token=leases_.create(in.fd);
      if(!token && errno==ENOSPC) { reap(true); token=leases_.create(in.fd); }
      if(!token) { out.error=errno; send_packet(conn,out); return; }
      uint64_t key=0;
      uint32_t name=ipc::fileport_bind(task,pid,token,&key);
      if(!name) {
        leases_.release(token);
        out.error=ESRCH; send_packet(conn,out); return;
      }
      records_[token&4095]={token,key};
      out.token=name;
      if(!send_packet(conn,out)) ipc::fileport_cancel(task,pid,name,key);
      return;
    }
    if(p.op==Duplicate && p.token && p.token<=UINT32_MAX && !in.count) {
      uint64_t key=0;
      uint64_t token=ipc::fileport_resolve(task,pid,static_cast<uint32_t>(p.token),&key);
      int fd=-1;
      if(token && records_[token&4095].token==token && records_[token&4095].key==key)
        fd=leases_.duplicate(token);
      else errno=EINVAL;
      if(fd<0) out.error=errno;
      send_packet(conn,out,fd);
      if(fd>=0) close(fd);
    }
  }
};
inline void run(int owner,int ready) {
  if(!clean_fds(owner,ready) || prctl(PR_SET_DUMPABLE,0,0,0,0)) _exit(1);
  int listener=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
  if(listener<0 || bind(listener,reinterpret_cast<sockaddr*>(&address),address_len) ||
     listen(listener,64)) _exit(1);
  pid_t self=getpid();
  if(write(ready,&self,sizeof self)!=sizeof self) _exit(1);
  close(ready);
  Owner store;
  for(;;) {
    pollfd fds[2]={{owner,POLLIN,0},{listener,POLLIN,0}};
    int r=poll(fds,2,100);
    if(r<0 && errno==EINTR) continue;
    if(r<0 || fds[0].revents || (fds[1].revents&(POLLERR|POLLHUP|POLLNVAL))) break;
    store.reap();
    if(fds[1].revents&POLLIN) {
      int conn=accept4(listener,nullptr,nullptr,SOCK_CLOEXEC);
      if(conn>=0) { store.request(conn); close(conn); }
    }
  }
  close(listener); close(owner);
  // _exit closes even remaining leased descriptors; no inherited guest resources.
  _exit(0);
}
// Invoke after IPC and process tables exist, before hardware/guest threads.
// Double fork avoids adding a host-only child to guest wait4 semantics.
// pidfd tracks the exact first process, without numeric PID reuse.
inline bool start() {
  uint64_t nonce=0;
  if(syscall(SYS_getrandom,&nonce,sizeof nonce,0)!=sizeof nonce) return false;
  address.sun_family=AF_UNIX;
  int len=snprintf(address.sun_path+1,sizeof address.sun_path-1,
                   "idroid-fp-%d-%016llx",getpid(),static_cast<unsigned long long>(nonce));
  if(len<=0 || static_cast<size_t>(len)>=sizeof address.sun_path-1) return false;
  address_len=static_cast<socklen_t>(offsetof(sockaddr_un,sun_path)+1+len);
  int owner=static_cast<int>(syscall(SYS_pidfd_open,getpid(),0));
  if(owner<0) return false;
  int ready[2];
  if(pipe2(ready,O_CLOEXEC)) { close(owner); return false; }
  pid_t child=fork();
  if(child==0) {
    close(ready[0]);
    pid_t daemon=fork();
    if(daemon<0) _exit(1);
    if(daemon>0) _exit(0);
    run(owner,ready[1]);
  }
  close(ready[1]); close(owner);
  if(child<0) { close(ready[0]); return false; }
  int st=0; pid_t reaped;
  do { reaped=waitpid(child,&st,0); } while(reaped<0 && errno==EINTR);
  pollfd p{ready[0],POLLIN,0};
  bool ok=reaped==child && WIFEXITED(st) && WEXITSTATUS(st)==0 &&
      poll(&p,1,3000)>0 && read(ready[0],&broker_pid,sizeof broker_pid)==sizeof broker_pid &&
      broker_pid>0;
  close(ready[0]);
  return ok;
}
inline bool exchange(uint32_t op,uint32_t name,int fd,Received& out) {
  if(broker_pid<=0) { errno=ENOTCONN; return false; }
  int conn=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0);
  if(conn<0) return false;
  if(!timeouts(conn)) { int saved=errno; close(conn); errno=saved; return false; }
  ucred who{};
  bool ok=false;
  if(!connect(conn,reinterpret_cast<sockaddr*>(&address),address_len)) {
    if(!peer(conn,who) || who.pid!=broker_pid) errno=EACCES;
    else ok=send_packet(conn,{name,op,0},fd) && receive_packet(conn,out);
  }
  int saved=errno;
  close(conn);
  if(!ok) { errno=saved?saved:EPROTO; return false; }
  if(out.packet.op!=op || out.packet.error>4095 ||
     (op==Create ? (out.packet.error ? out.packet.token!=0 :
         !out.packet.token || out.packet.token>UINT32_MAX) : out.packet.token!=name) ||
     out.count!=(op==Duplicate && !out.packet.error ? 1u : 0u)) {
    errno=EPROTO; return false;
  }
  if(out.packet.error) { errno=static_cast<int>(out.packet.error); return false; }
  return true;
}
inline uint32_t create(int fd) {
  Received out;
  return exchange(Create,0,fd,out)?static_cast<uint32_t>(out.packet.token):0;
}
inline int duplicate(uint32_t name) {
  Received out;
  return exchange(Duplicate,name,-1,out)?out.take():-1;
}
} // namespace idroid::fileport_kernel
