// SPDX-License-Identifier: GPL-3.0-or-later
#include "aio_queue.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/wait.h>
#include <sys/eventfd.h>
#include <poll.h>
#include <vector>
using namespace idroid::guest_aio;
struct Notification {uint64_t token=0,key=0,value=0;int error=-1;int64_t result=-1;bool posted=false;};
static std::mutex event_lock;
static Notification event;
static int wakefd=-1;
static uint64_t generation=0;
static uint64_t reserve(int fd,uint64_t key,uint64_t value){std::lock_guard<std::mutex> h(event_lock);if(fd!=wakefd){errno=EBADF;return 0;}if(event.token){errno=EAGAIN;return 0;}event={++generation,key,value,-1,-1,false};return event.token;}
static void complete(uint64_t token,int error,int64_t result){std::lock_guard<std::mutex> h(event_lock);if(event.token!=token)return;event.error=error;event.result=result;event.posted=true;uint64_t one=1;assert(write(wakefd,&one,8)==8);}
static bool pending(uint64_t token){std::lock_guard<std::mutex> h(event_lock);return token==event.token;}
static void discard(uint64_t token){std::lock_guard<std::mutex> h(event_lock);if(token==event.token)event={};}
static void wait_done(Queue& q,uint64_t key,int64_t expected){timespec timeout{2,0};assert(!q.suspend(&key,1,&timeout));int status=-1;assert(!q.error(key,status)&&!status);int64_t result=-1;assert(!q.take(key,result)&&result==expected);assert(q.error(key,status)==EINVAL&&q.take(key,result)==EINVAL);}
int main(){
 char path[]="/tmp/idroid-aio-XXXXXX";int fd=mkstemp(path);assert(fd>=0);unlink(path);
 wakefd=eventfd(0,EFD_CLOEXEC|EFD_NONBLOCK);assert(wakefd>=0);
 Queue q({reserve,complete,pending,discard});
 for(uint64_t i=1;i<=1000;i++){
  char data[64]{},out[64]{};snprintf(data,sizeof data,"request-%llu",(unsigned long long)i);
  Control c{};c.fd=fd;c.buffer=reinterpret_cast<uint64_t>(data);c.bytes=sizeof data;c.offset=(i%64)*sizeof data;
  assert(!q.submit(i,c,Op::write));assert(q.submit(i,c,Op::write)==EAGAIN);wait_done(q,i,sizeof data);
  c.buffer=reinterpret_cast<uint64_t>(out);assert(!q.submit(i,c,Op::read));wait_done(q,i,sizeof out);assert(!memcmp(out,data,sizeof data));
  if(i%10==0){assert(!q.submit(i,c,Op::sync));wait_done(q,i,0);}
  c.notify=4;c.signo=wakefd;c.value=i*3;c.buffer=reinterpret_cast<uint64_t>(data);
  assert(!q.submit(i,c,Op::write));pollfd p{wakefd,POLLIN,0};assert(poll(&p,1,2000)==1);uint64_t count=0;assert(read(wakefd,&count,8)==8&&count==1);
  {std::lock_guard<std::mutex> h(event_lock);assert(event.key==i&&event.value==i*3&&event.posted&&event.error==0&&event.result==sizeof data);event={};}
  int status=0;assert(q.error(i,status)==EINVAL);
 }
 // Bad arguments and descriptors must fail rather than report success.
 Control c{};c.fd=-1;assert(q.submit(9,c,Op::write)==EBADF);c.fd=fd;c.offset=-1;assert(q.submit(9,c,Op::write)==EINVAL);c.offset=0;c.notify=1;assert(q.submit(9,c,Op::write)==EINVAL);c.notify=4;c.signo=-1;assert(q.submit(9,c,Op::write)==EBADF);c.notify=0;
 // A real host I/O error is returned on completion, not hidden.
 c.bytes=64;c.buffer=1;assert(!q.submit(99,c,Op::write));timespec to{2,0};uint64_t key=99;assert(!q.suspend(&key,1,&to));int err=0;assert(!q.error(key,err)&&err==EFAULT);int64_t result=0;assert(!q.take(key,result)&&result==-1);
 // Fork does not inherit outstanding requests or the worker; parent keeps its own.
 char data[]="parent and child";c.buffer=reinterpret_cast<uint64_t>(data);c.bytes=sizeof data;
 assert(!q.submit(123,c,Op::write));q.before_fork();pid_t child=fork();q.after_fork(child==0);assert(child>=0);
 if(!child){int status=0;assert(q.error(123,status)==EINVAL);assert(!q.submit(124,c,Op::write));wait_done(q,124,sizeof data);q.shutdown();_exit(0);}
 wait_done(q,123,sizeof data);int status=0;assert(waitpid(child,&status,0)==child&&status==0);
 // Cancellation and close: queued requests are canceled, running ones finish, and results are real.
 for(uint64_t i=2000;i<2064;i++){assert(!q.submit(i,c,Op::write));}
 int cancellation=0;assert(!q.cancel(fd,0,cancellation)&&(cancellation==1||cancellation==2||cancellation==4));q.close_file(fd);
 for(uint64_t i=2000;i<2064;i++){int e=-1;int64_t n=0;assert(!q.error(i,e)&&(e==0||e==ECANCELED));assert(!q.take(i,n)&&n==(e==0?int64_t(sizeof data):-1));}
 q.shutdown();assert(!q.submit(7,c,Op::write));wait_done(q,7,sizeof data);q.shutdown();close(fd);close(wakefd);
 puts("PASS 1000 write/read/notification cycles, 100 syncs, failure, cancellation, fork, shutdown/restart");
}
