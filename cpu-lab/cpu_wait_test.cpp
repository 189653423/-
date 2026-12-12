// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/private_lock.h"
#include "../../kernel/remote_wait.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <thread>
#include <vector>
#include <signal.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <new>
using namespace std::chrono;
static double clock_seconds(clockid_t id) { timespec ts{}; assert(clock_gettime(id,&ts)==0); return ts.tv_sec + ts.tv_nsec/1e9; }
struct OldSpin { std::atomic_flag f=ATOMIC_FLAG_INIT; void lock(){while(f.test_and_set(std::memory_order_acquire)) {}} void unlock(){f.clear(std::memory_order_release);} };
template<class L> static double measure() {
  L lock; lock.lock(); std::atomic<int> ready{0}; std::vector<std::thread> v;
  std::vector<double> cpu(4);
  for(int i=0;i<4;i++) v.emplace_back([&,i]{ready.fetch_add(1);double start=clock_seconds(CLOCK_THREAD_CPUTIME_ID);lock.lock();cpu[i]=clock_seconds(CLOCK_THREAD_CPUTIME_ID)-start;lock.unlock();});
  while(ready.load()!=4) std::this_thread::sleep_for(milliseconds(1));
  std::this_thread::sleep_for(milliseconds(200));lock.unlock();for(auto& t:v)t.join();
  double sum=0;for(double c:cpu)sum+=c;return sum;
}
static void noop(int) {}
int main(){
  double old=measure<OldSpin>(), now=measure<idroid::PrivateLock>();
  printf("200 ms lock contention, four waiters: spin=%.6f CPU s futex=%.6f CPU s\n",old,now);
  assert(now<0.05);
  struct Shared { std::atomic<uint32_t> state{2}; std::atomic<int> ready{0}; int payload=0; };
  void* mem=mmap(nullptr,sizeof(Shared),PROT_READ|PROT_WRITE,MAP_SHARED|MAP_ANONYMOUS,-1,0);assert(mem!=MAP_FAILED);auto* p=new(mem) Shared;
  std::vector<pid_t> kids;
  for(int i=0;i<4;i++) { pid_t k=fork();assert(k>=0); if(!k){p->ready.fetch_add(1);bool ok=idroid::wait_remote_busy(p->state,2000000000);_exit(ok && p->payload==42 ? 0:1);} kids.push_back(k); }
  while(p->ready.load()!=4)std::this_thread::sleep_for(milliseconds(1));
  std::this_thread::sleep_for(milliseconds(10));p->payload=42;idroid::publish_remote_state(p->state,1);
  for(pid_t k:kids){int status=0;assert(waitpid(k,&status,0)==k);assert(WIFEXITED(status)&&WEXITSTATUS(status)==0);}
  puts("PASS four cross-process waiters and release/acquire publication");
  std::atomic<uint32_t> state{2};
  struct sigaction sa{}; sa.sa_handler=noop;sigemptyset(&sa.sa_mask);assert(sigaction(SIGUSR1,&sa,nullptr)==0);
  std::atomic<bool> start{false}; bool done=false; double elapsed=0;
  std::thread waiter([&]{start=true;auto t=steady_clock::now();errno=EDOM;done=idroid::wait_remote_busy(state,100000000);assert(errno==EDOM);elapsed=duration<double>(steady_clock::now()-t).count();});
  while(!start.load())std::this_thread::yield();
  for(int i=0;i<20;i++){pthread_kill(waiter.native_handle(),SIGUSR1);std::this_thread::sleep_for(milliseconds(3));}
  waiter.join();assert(!done && elapsed>=0.095 && elapsed<0.5);printf("PASS interrupted timeout %.3f s\n",elapsed);
  for(int i=0;i<2000;i++){state.store(2);std::thread t([&]{idroid::publish_remote_state(state,0);});assert(idroid::wait_remote_busy(state,500000000));t.join();}
  puts("PASS 2000 release-before/during-wait races");munmap(p,sizeof(Shared));
}
