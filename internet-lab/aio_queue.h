// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <fcntl.h>
#include <linux/futex.h>
#include <mutex>
#include <pthread.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

namespace idroid::guest_aio {
// Darwin LP64 aiocb and sigevent. Keep the guest layout independent of libc.
struct Control {
 int32_t fd; uint32_t pad0; int64_t offset; uint64_t buffer, bytes;
 int32_t priority; uint32_t pad1; int32_t notify, signo;
 uint64_t value, function, attributes; int32_t opcode; uint32_t pad2;
};
static_assert(sizeof(Control)==80 && offsetof(Control,notify)==40 && offsetof(Control,opcode)==72);
enum class Op { read, write, sync, datasync };
struct Hooks {
 uint64_t (*reserve)(int,uint64_t,uint64_t)=nullptr;
 void (*complete)(uint64_t,int,int64_t)=nullptr;
 bool (*pending)(uint64_t)=nullptr;
 void (*discard)(uint64_t)=nullptr;
};
// One lazy worker per participating process, no busy polling or per-I/O threads.
// A request pins its original open file description, not a reusable guest fd.
class Queue {
 enum class State { free, queued, running, done };
 struct Request {
  State state=State::free; Op op=Op::read; int fd=-1,pin=-1;
  uint64_t key=0,token=0,serial=0,buffer=0,bytes=0;
  int64_t offset=0,result=0; int error=0;
 };
 static constexpr size_t capacity=128;
 std::array<Request,capacity> requests{};
 std::mutex lock;
 std::atomic<uint32_t> seq{0};
 Hooks hooks;
 pthread_t worker{};
 std::atomic<bool> started{false};
 bool stopping=false;
 uint64_t serial=0;
 void wake(){seq.fetch_add(1,std::memory_order_release);syscall(SYS_futex,&seq,FUTEX_WAKE_PRIVATE,INT_MAX,nullptr,nullptr,0);}
 static void* entry(void* p){static_cast<Queue*>(p)->run();return nullptr;}
 Request* find(uint64_t key){for(auto& r:requests)if(r.state!=State::free&&r.key==key)return &r;return nullptr;}
 void forget(Request& r){if(r.token&&hooks.discard)hooks.discard(r.token);r=Request{};}
 void reap(){for(auto& r:requests)if(r.state==State::done&&r.token&&hooks.pending&&!hooks.pending(r.token))r=Request{};}
 void finish(Request& r,int error,int64_t result){
  if(r.pin>=0){close(r.pin);r.pin=-1;}
  r.error=error;r.result=result;r.state=State::done;
  if(r.token&&hooks.complete&&!stopping)hooks.complete(r.token,error,result);
  wake();
 }
 void run(){
  for(;;){
   std::unique_lock<std::mutex> h(lock);
   if(stopping)return;
   Request* next=nullptr;
   for(auto& r:requests)if(r.state==State::queued&&(!next||r.serial<next->serial))next=&r;
   if(!next){uint32_t v=seq.load(std::memory_order_acquire);h.unlock();syscall(SYS_futex,&seq,FUTEX_WAIT_PRIVATE,v,nullptr,nullptr,0);continue;}
   next->state=State::running;Request copy=*next;h.unlock();
   ssize_t result=-1;
   do{
    switch(copy.op){
     case Op::read:result=pread(copy.pin,reinterpret_cast<void*>(copy.buffer),copy.bytes,copy.offset);break;
     case Op::write:result=pwrite(copy.pin,reinterpret_cast<const void*>(copy.buffer),copy.bytes,copy.offset);break;
     case Op::sync:result=fsync(copy.pin);break;
     case Op::datasync:result=fdatasync(copy.pin);break;
    }
   }while(result<0&&errno==EINTR);
   int error=result<0?errno:0;
   h.lock();finish(*next,error,result);
  }
 }
public:
 explicit Queue(Hooks h={}):hooks(h){}
 ~Queue(){shutdown();}
 Queue(const Queue&)=delete;Queue& operator=(const Queue&)=delete;
 int submit(uint64_t key,const Control& c,Op op){
  if(!key||c.priority!=0||(c.notify!=0&&c.notify!=4))return EINVAL;
  if((op==Op::read||op==Op::write)&&(c.offset<0||c.bytes>uint64_t(SSIZE_MAX)||c.bytes>uint64_t(INT64_MAX-c.offset)))return EINVAL;
  std::unique_lock<std::mutex> h(lock);reap();
  if(stopping||find(key))return EAGAIN;
  Request* slot=nullptr;for(auto& r:requests)if(r.state==State::free){slot=&r;break;}
  if(!slot)return EAGAIN;
  int pin=fcntl(c.fd,F_DUPFD_CLOEXEC,1025);if(pin<0)return errno;
  struct stat st{};int flags=fcntl(pin,F_GETFL);
  int error=0;
  if(flags<0||fstat(pin,&st)<0)error=errno;
  else if(!S_ISREG(st.st_mode))error=ESPIPE;
  else if((op==Op::read&&(flags&O_ACCMODE)==O_WRONLY)||(op!=Op::read&&(flags&O_ACCMODE)==O_RDONLY))error=EBADF;
  if(error){close(pin);return error;}
  uint64_t token=0;
  if(c.notify==4){if(!hooks.reserve||!(token=hooks.reserve(c.signo,key,c.value))){error=hooks.reserve?errno:ENOTSUP;close(pin);return error?error:EINVAL;}}
  if(!started){
   pthread_attr_t attr;error=pthread_attr_init(&attr);
   if(!error){error=pthread_attr_setstacksize(&attr,64*1024);if(!error)error=pthread_create(&worker,&attr,entry,this);pthread_attr_destroy(&attr);}
   if(error){if(token&&hooks.discard)hooks.discard(token);close(pin);return error;}
   started=true;
  }
  *slot={State::queued,op,c.fd,pin,key,token,++serial,c.buffer,c.bytes,c.offset,0,0};wake();return 0;
 }
 int error(uint64_t key,int& status){std::lock_guard<std::mutex> h(lock);reap();auto* r=find(key);if(!r)return EINVAL;status=r->state==State::done?r->error:EINPROGRESS;return 0;}
 int take(uint64_t key,int64_t& result){std::lock_guard<std::mutex> h(lock);reap();auto* r=find(key);if(!r||r->state!=State::done)return EINVAL;result=r->result;forget(*r);return 0;}
 int cancel(int fd,uint64_t key,int& result){
  std::lock_guard<std::mutex> h(lock);reap();bool canceled=false,running=false,matched=false;
  for(auto& r:requests)if(r.state!=State::free&&r.fd==fd&&(!key||r.key==key)){
   matched=true;if(r.state==State::queued){finish(r,ECANCELED,-1);canceled=true;}else if(r.state==State::running)running=true;
  }
  if(key&&!matched)return EINVAL;
  result=running?4:canceled?2:1;return 0;
 }
 int suspend(const uint64_t* keys,size_t count,const timespec* timeout){
  if(!count||count>capacity)return EINVAL;
  using Clock=std::chrono::steady_clock;
  auto until=Clock::time_point::max();
  if(timeout){if(timeout->tv_sec<0||timeout->tv_nsec<0||timeout->tv_nsec>=1000000000||timeout->tv_sec>INT_MAX)return EINVAL;until=Clock::now()+std::chrono::seconds(timeout->tv_sec)+std::chrono::nanoseconds(timeout->tv_nsec);}
  for(;;){
   std::unique_lock<std::mutex> h(lock);reap();bool any=false;
   for(size_t i=0;i<count;++i)if(keys[i])if(auto* r=find(keys[i])){any=true;if(r->state==State::done)return 0;}
   if(!any)return EINVAL;
   uint32_t v=seq.load(std::memory_order_acquire);h.unlock();timespec ts{},*p=nullptr;
   if(timeout){auto left=std::chrono::duration_cast<std::chrono::nanoseconds>(until-Clock::now()).count();if(left<=0)return EAGAIN;ts={left/1000000000,left%1000000000};p=&ts;}
   if(syscall(SYS_futex,&seq,FUTEX_WAIT_PRIVATE,v,p,nullptr,0)<0&&errno==EINTR)return EINTR;
  }
 }
 // XNU close cancels queued work and waits for running requests before reuse.
 void close_file(int fd){
  if(!started.load(std::memory_order_acquire))return;
  for(;;){std::unique_lock<std::mutex> h(lock);bool running=false;
   for(auto& r:requests)if(r.fd==fd){if(r.state==State::queued)finish(r,ECANCELED,-1);else if(r.state==State::running)running=true;}
   if(!running)return;
   uint32_t v=seq.load(std::memory_order_acquire);h.unlock();syscall(SYS_futex,&seq,FUTEX_WAIT_PRIVATE,v,nullptr,nullptr,0);
  }
 }
 bool internal(int fd){if(fd<1025||!started.load(std::memory_order_acquire))return false;std::lock_guard<std::mutex> h(lock);for(const auto& r:requests)if(r.pin==fd&&fd>=0)return true;return false;}
 void before_fork(){lock.lock();}
 void after_fork(bool child){if(child){for(auto& r:requests){if(r.pin>=0)close(r.pin);r=Request{};}started=false;stopping=false;serial=0;seq.store(0,std::memory_order_relaxed);}lock.unlock();}
 void shutdown(){
  if(!started.load(std::memory_order_acquire))return;
  pthread_t t{};bool join=false;
  {std::lock_guard<std::mutex> h(lock);stopping=true;join=started;t=worker;for(auto& r:requests)if(r.state==State::queued){if(r.pin>=0)close(r.pin);r.pin=-1;r.error=ECANCELED;r.result=-1;r.state=State::done;}wake();}
  if(join)pthread_join(t,nullptr);
  {std::lock_guard<std::mutex> h(lock);for(auto& r:requests)forget(r);started=false;stopping=false;}
 }
};
}
