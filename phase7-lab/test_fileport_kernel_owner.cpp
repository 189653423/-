// SPDX-License-Identifier: GPL-3.0-or-later
// Linux transport test ONLY; a shared test authority is not real Mach IPC.
#include "fileport_kernel_broker.h"
#include <cassert>
#include <atomic>
#include <new>
#include <sys/mman.h>
#include <thread>
#include <vector>
namespace {
struct Entry { std::atomic<uint64_t> token{0}; std::atomic<bool> live{false}; };
struct Authority { pid_t controller=0; std::atomic<unsigned> next{0}; Entry entries[16384]; };
Authority* auth=nullptr;
void init_authority() {
  void* p=mmap(nullptr,sizeof(Authority),PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0);
  assert(p!=MAP_FAILED); auth=new(p) Authority; auth->controller=getpid();
}
void release(uint32_t name) { assert(name && name<=16384); auth->entries[name-1].live=false; }
void eof(int fd) { pollfd p{fd,POLLIN,0}; assert(poll(&p,1,4000)==1); char c; assert(read(fd,&c,1)==0); }
void no_eof(int fd) { pollfd p{fd,POLLIN,0}; assert(poll(&p,1,0)==0); }
}
namespace idroid::proc {
bool fileport_peer(int32_t host,int32_t* pid,int* task) {
  if(host!=auth->controller) return false;
  *pid=7; *task=1; return true;
}
}
namespace idroid::ipc {
uint32_t fileport_bind(int task,int32_t pid,uint64_t token,uint64_t* key) {
  assert(task==1 && pid==7);
  unsigned n=auth->next.fetch_add(1); assert(n<16384);
  auth->entries[n].token=token; auth->entries[n].live=true; *key=n+1; return n+1;
}
uint64_t fileport_resolve(int task,int32_t pid,uint32_t name,uint64_t* key) {
  if(task!=1 || pid!=7 || !name || name>16384 || !auth->entries[name-1].live) return 0;
  *key=name; return auth->entries[name-1].token;
}
bool fileport_live(uint64_t key,uint64_t token) {
  return key && key<=16384 && auth->entries[key-1].live && auth->entries[key-1].token==token;
}
void fileport_cancel(int task,int32_t pid,uint32_t name,uint64_t key) {
  assert(task==1 && pid==7 && name==key); release(name);
}
}
int main() {
  using namespace idroid::fileport_kernel;
  init_authority();
  assert(start());
  int status=0; assert(waitpid(-1,&status,WNOHANG)==-1 && errno==ECHILD);
  int pair[2]; assert(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,pair)==0);
  uint32_t name=create(pair[0]); assert(name); close(pair[0]); no_eof(pair[1]);
  pid_t foreign=fork(); assert(foreign>=0);
  if(!foreign) { int fd=duplicate(name); if(fd>=0)close(fd); _exit(fd<0?0:1); }
  assert(waitpid(foreign,&status,0)==foreign && WIFEXITED(status) && WEXITSTATUS(status)==0);
  // A non-guest peer that sends nothing must be closed before the 2s read
  // deadline; the owner must not wait for unauthenticated wire data.
  foreign=fork(); assert(foreign>=0);
  if(!foreign) {
    int conn=socket(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0);
    if(conn<0 || connect(conn,reinterpret_cast<sockaddr*>(&address),address_len)) _exit(2);
    pollfd poller{conn,POLLIN,0};
    char byte=0;
    int result=poll(&poller,1,1500);
    bool rejected=result==1 && read(conn,&byte,1)==0;
    close(conn); _exit(rejected?0:3);
  }
  assert(waitpid(foreign,&status,0)==foreign && WIFEXITED(status) && WEXITSTATUS(status)==0);
  puts("PASS silent non-guest rejected before read timeout (fixture authority)");
  int copy=duplicate(name); assert(copy>=0 && (fcntl(copy,F_GETFD)&FD_CLOEXEC));
  std::vector<std::thread> threads;
  for(int i=0;i<8;++i)threads.emplace_back([&]{for(int j=0;j<128;++j){int fd=duplicate(name);assert(fd>=0);close(fd);}});
  for(auto& th:threads)th.join();
  release(name); assert(duplicate(name)<0); no_eof(pair[1]);
  assert(write(copy,"x",1)==1); char c; assert(read(pair[1],&c,1)==1 && c=='x');
  close(copy); eof(pair[1]); close(pair[1]);
  puts("PASS real owner daemon, peer rejection, 1024 concurrent acquisitions, retained copy and reclamation (fixture authority)");
  assert(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,pair)==0);
  for(int i=0;i<8192;++i){name=create(pair[0]);assert(name);release(name);}
  close(pair[0]); eof(pair[1]); close(pair[1]);
  puts("PASS 8192 owner transport lifecycle exchanges and actual EOF (fixture authority)");
  // In a fresh controller process, broker must release its retained fd on
  // exact owner pidfd death; it must not inherit the parent's peer fd.
  assert(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,pair)==0);
  int ready[2]; assert(pipe(ready)==0);
  pid_t controller=fork(); assert(controller>=0);
  if(!controller) {
    close(pair[1]);close(ready[0]); init_authority(); assert(start());
    assert(create(pair[0])); close(pair[0]); assert(write(ready[1],"r",1)==1);
    close(ready[1]); _exit(0);
  }
  close(pair[0]);close(ready[1]);assert(read(ready[0],&c,1)==1 && c=='r');close(ready[0]);
  assert(waitpid(controller,&status,0)==controller && WIFEXITED(status) && WEXITSTATUS(status)==0);
  eof(pair[1]);close(pair[1]);
  puts("PASS exact controller pidfd death closes broker-owned fd; no inherited guest wait child");
}
