// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the real VM bitmap allocator, without mapping guest code or requiring ARM64.
#include "../../kernel/vm.h"
#include <cassert>
#include <atomic>
#include <thread>
#include <vector>
#include <set>
#include <mutex>
#include <cstdio>
#include <sys/wait.h>
#include <unistd.h>
using namespace idroid;
int main() {
  std::mutex guard;
  std::set<uint64_t> live;
  std::vector<std::thread> v;
  for (int i=0;i<8;i++) v.emplace_back([&,i]{
    for (int j=0;j<8000;j++) {
      uint64_t len=(1+(i+j)%7)*vm::kPage;
      uint64_t alignment=vm::kPage << ((i+j)%3);
      uint64_t a=vm::allocate(len, vm::kAllocHint, alignment);
      assert(a && a%alignment==0 && !vm::is_free(a,len));
      { std::lock_guard<std::mutex> l(guard); for(uint64_t p=a;p<a+len;p+=vm::kPage) assert(live.insert(p).second); }
      if(j%11==0) std::this_thread::yield();
      { std::lock_guard<std::mutex> l(guard);for(uint64_t p=a;p<a+len;p+=vm::kPage) assert(live.erase(p)==1); }
      vm::mark(a,len,false);
    }
  });
  for(auto& t:v)t.join();
  assert(live.empty());
  assert(vm::is_free(vm::kAllocHint,16*1024*1024));
  puts("PASS 64000 real VM allocation/release cycles, mixed alignment, concurrent range uniqueness");
}
