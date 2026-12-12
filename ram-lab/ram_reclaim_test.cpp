// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/shm.h"
#include "../../kernel/shm_pages.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdarg>
#include <vector>
#include <thread>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
namespace idroid {
void logf(const char* fmt, ...) { va_list ap; va_start(ap,fmt); vfprintf(stderr,fmt,ap); va_end(ap); }
[[noreturn]] void fatal(const char* fmt, ...) { va_list ap; va_start(ap,fmt); vfprintf(stderr,fmt,ap); va_end(ap); abort(); }
}
using namespace idroid;
using Byte=unsigned char;
constexpr size_t MiB=1024*1024;
static void zeroed(Byte* p,size_t n) {for(size_t i=0;i<n;++i)assert(p[i]==0);}
static size_t resident(Byte* p,size_t n) {
  const long page_value=sysconf(_SC_PAGESIZE);assert(page_value>=4096 && page_value<=65536);const size_t page=static_cast<size_t>(page_value);auto span=shm::interior_pages((uintptr_t)p,n,page);
  if(!span.length)return 0;
  assert(span.length<=64*MiB);
  std::vector<unsigned char> bits(span.length/page);
  assert(mincore((void*)span.start,span.length,bits.data())==0);
  size_t sum=0;for(auto v:bits)sum+=v&1;return sum*page;
}
int main(){
  shm::init();
  constexpr size_t n=256*1024-16;
  std::vector<Byte*> blocks;
  for(int i=0;i<64;++i){auto* p=(Byte*)shm::alloc(n);memset(p,0x71,n);blocks.push_back(p);}
  size_t before=0,after=0,reused=0;
  for(auto p:blocks)before+=resident(p,n);
  for(size_t i=0;i<blocks.size();i+=2)shm::free(blocks[i]);
  for(size_t i=0;i<blocks.size();i+=2)after+=resident(blocks[i],n);
  printf("64 medium blocks: resident before %.3f MiB; 32 freed blocks retain %.3f MiB\n",double(before)/MiB,double(after)/MiB);
  assert(before>0 && after==0);
  std::vector<Byte*> recycled;
  for(int i=0;i<32;++i){auto* p=(Byte*)shm::alloc(n);reused+=resident(p,n);recycled.push_back(p);}
  assert(reused==0);
  for(auto p:recycled){zeroed(p,n);shm::free(p);}
  for(size_t i=1;i<blocks.size();i+=2){for(size_t j=0;j<n;++j)assert(blocks[i][j]==0x71);shm::free(blocks[i]);}
  puts("PASS medium reclamation, lazy zero on reuse, adjacent live buffers preserved");
  constexpr size_t aN=2*MiB-16,bN=3*MiB-16;
  auto* a=(Byte*)shm::alloc(aN);auto* b=(Byte*)shm::alloc(bN);auto* guard=(Byte*)shm::alloc(aN);
  memset(a,1,aN);memset(b,2,bN);memset(guard,3,aN);
  assert(b==a+2*MiB);shm::free(b);shm::free(a);
  auto* merged=(Byte*)shm::alloc(5*MiB-16);assert(merged==a);zeroed(merged,5*MiB-16);shm::free(merged);
  auto* splitA=(Byte*)shm::alloc(aN);auto* splitB=(Byte*)shm::alloc(bN);
  assert(splitA==a && splitB==b);zeroed(splitA,aN);zeroed(splitB,bN);
  for(size_t i=0;i<aN;++i)assert(guard[i]==3);
  shm::free(splitA);shm::free(splitB);shm::free(guard);
  puts("PASS large-run split/coalesce and live neighbor preservation");
  auto churn=[](unsigned t){for(int i=0;i<120;++i){size_t len=(i%2)?(128*1024+(i%7)*4096):(MiB+(i%11)*4096);auto* p=(Byte*)shm::alloc(len);zeroed(p,len);memset(p,t,len);shm::free(p);}};
  auto child=fork();assert(child>=0);if(!child){churn(7);_exit(0);}
  std::vector<std::thread> v;for(unsigned i=1;i<=4;++i)v.emplace_back(churn,i);for(auto& t:v)t.join();int status;assert(waitpid(child,&status,0)==child && WIFEXITED(status) && WEXITSTATUS(status)==0);
  puts("PASS 600 mixed-size cycles with 4 threads and a separate process");
}
