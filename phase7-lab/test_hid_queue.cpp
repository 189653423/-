#include "hid_queue.h"
#include <array>
#include <cassert>
#include <cstdio>
#include <thread>
#include <atomic>
using idroid::hid_queue::enqueue;
using idroid::hid_queue::Result;
int main() {
  constexpr uint32_t cap=64;
  std::array<uint32_t,3+cap/4> q{};
  uint32_t payload=0x12345678;
  auto put=[&]{return enqueue(q.data(),cap,&payload,sizeof payload);};
  assert(put()==Result::Notify && q[2]==8 && q[3]==4 && q[4]==payload);
  assert(put()==Result::Published && q[2]==16);
  q[1]=16;
  assert(put()==Result::Notify && q[2]==24);
  q[1]=32;q[2]=60;
  assert(put()==Result::Published && q[2]==8 && q[3+60/4]==4 && q[4]==payload);
  q[1]=16;q[2]=64;
  assert(put()==Result::Published && q[2]==8);
  q[1]=16;q[2]=8;
  auto saved=q;
  assert(put()==Result::FullOrInvalid && q==saved);
  q[1]=65;saved=q;
  assert(put()==Result::FullOrInvalid && q==saved);
  q[1]=0;q[2]=65;saved=q;
  assert(put()==Result::FullOrInvalid && q==saved);
  q[2]=0;saved=q;
  assert(enqueue(q.data(),cap,&payload,UINT32_MAX)==Result::FullOrInvalid && q==saved);
  // Real concurrent single-producer/single-consumer ring, including wrap.
  q={};
  constexpr uint32_t rounds=100000;
  std::atomic<uint32_t> wakes{0};
  std::thread consumer([&]{
    auto* bytes=reinterpret_cast<uint8_t*>(q.data()+3);
    for(uint32_t expected=1;expected<=rounds;) {
      uint32_t head=__atomic_load_n(&q[1],__ATOMIC_RELAXED);
      const uint32_t tail=__atomic_load_n(&q[2],__ATOMIC_ACQUIRE);
      if(head==tail){std::this_thread::yield();continue;}
      uint32_t size=0;
      if(cap-head>=4)std::memcpy(&size,bytes+head,4);
      if(cap-head<4 || size>cap-head-4) {head=0;std::memcpy(&size,bytes,4);}
      assert(size==4);
      uint32_t actual;std::memcpy(&actual,bytes+head+4,4);
      assert(actual==expected++);
      __atomic_store_n(&q[1],head+8,__ATOMIC_RELEASE);
      __atomic_thread_fence(__ATOMIC_SEQ_CST);
    }
  });
  for(uint32_t n=1;n<=rounds;) {
    Result r=enqueue(q.data(),cap,&n,4);
    if(r==Result::FullOrInvalid){std::this_thread::yield();continue;}
    if(r==Result::Notify)++wakes;
    ++n;
  }
  consumer.join();
  assert(q[1]==q[2] && wakes>0);
  std::puts("PASS: HID queue bounds, wrap, full, empty notification and 100000 concurrent FIFO events");
}
