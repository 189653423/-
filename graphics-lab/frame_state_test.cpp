// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../gpu/host/frame_state.hpp"
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <map>
#include <mutex>
#include <random>
#include <thread>
using namespace idroid_graphics;
using namespace std::chrono;
int main() {
  auto state=FrameState::pending;
  assert(!frame_finished(state));
  assert(copy_refused(state) && frame_finished(state));
  assert(!copy_finished(state) && state==FrameState::refused);
  state=FrameState::pending;
  assert(copy_finished(state));
  assert(!copy_refused(state) && state==FrameState::copied);
  std::mutex m; std::condition_variable cv; bool ready=false;
  state=FrameState::pending;
  std::thread reply([&] { std::unique_lock<std::mutex> l(m); cv.wait(l,[&]{return ready;}); copy_refused(state); cv.notify_one(); });
  { std::unique_lock<std::mutex> l(m); ready=true; cv.notify_one();
    assert(cv.wait_for(l,seconds(2),[&]{return frame_finished(state);}));
    assert(state==FrameState::refused);
  }
  reply.join();
  puts("PASS present refusal wakes the waiting frame; copy/refusal terminal states never overwrite each other");
  PresentRefusal refusal;
  refusal.answer(20, 7, false); assert(refusal.refused(7));
  refusal.answer(10, 7, true); assert(refusal.refused(7));
  refusal.answer(30, 7, true); assert(!refusal.refused(7));
  refusal.answer(25, 7, false); assert(!refusal.refused(7));
  refusal.answer(40, 8, false); assert(refusal.refused(8));
  refusal.answer(40, 8, true); assert(refusal.refused(8));
  refusal.answer(50, 0, true); assert(!refusal.refused(8) && !refusal.refused(0));
  // Random arrival order: the largest sequence always determines the cache.
  std::mt19937 order_rng(6789);
  std::vector<uint64_t> order(10000);
  for (size_t i=0;i<order.size();++i) order[i]=i+100;
  std::shuffle(order.begin(),order.end(),order_rng);
  uint64_t max_answer=0;
  for(auto seq:order){refusal.answer(seq,uint32_t(seq%13+1),seq%2==0);max_answer=std::max(max_answer,seq);assert(refusal.answered==max_answer);assert(refusal.surface==(max_answer%2?max_answer%13+1:0));}
  puts("PASS 10000 shuffled present answers cannot poison the latest refusal state");
  SurfaceWrites writes;
  for (uint64_t i=1;i<=100000;++i) note_write(writes,10,i);
  assert(writes.size()==1 && writes[0].second==100000);
  auto snapshot=writes;note_write(writes,10,100001); note_write(writes,20,1);
  retire_snapshot(writes,snapshot);assert(writes.size()==2);
  retire_write(writes,10,100001);assert(writes.size()==1 && writes[0].first==20);
  puts("PASS 100000 writes coalesced to one watermark; concurrent newer writes preserved");
  std::mt19937 rng(12345); std::map<uint64_t,uint64_t> reference;
  writes.clear();
  for(int i=0;i<200000;++i){
    uint64_t queue=rng()%16,seq=rng()%10000;
    if(rng()%3){note_write(writes,queue,seq);reference[queue]=std::max(reference[queue],seq);}
    else{retire_write(writes,queue,seq);auto it=reference.find(queue);if(it!=reference.end()&&it->second<=seq)reference.erase(it);}
    assert(writes.size()==reference.size());for(auto w:writes)assert(reference.at(w.first)==w.second);
  }
  puts("PASS 200000 randomized queue/write/retirement operations match reference model");
}
