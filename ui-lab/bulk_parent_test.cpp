// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/bsd_bulk_parent.h"
#include "../../kernel/path.h"
#include <chrono>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <sys/stat.h>
#include <unistd.h>

namespace idroid {
uint32_t g_log_mask = 0;
void logf(const char*, ...) {}
[[noreturn]] void fatal(const char*, ...) { std::abort(); }
}
using idroid::trap::BulkParentLookup;
static void check(bool ok, const char* why) {
  if (!ok) { std::fprintf(stderr,"FAIL: %s\n",why); std::exit(1); }
}
int main() {
  char root[]="/tmp/ui-parent.XXXXXX";
  check(mkdtemp(root)!=nullptr,"mkdtemp");
  std::filesystem::path p(root);
  std::filesystem::create_directories(p/"private/var/mobile/Library/Caches/icons");
  std::filesystem::create_directories(p/"other");
  std::filesystem::create_directory_symlink("private/var",p/"var");
  idroid::path::set_root(root);
  const char* dir="/var/mobile/Library/Caches/icons";
  const char* other="/other";
  uint64_t lookups=0;
  auto resolve_inode=[&](const char* parent,uint64_t& ino) {
    ++lookups;
    char host[idroid::path::kMax];
    struct stat st{};
    if (idroid::path::resolve(parent,true,host) || stat(host,&st)) return false;
    ino=st.st_ino;
    return true;
  };
  uint64_t reference=0, actual=0;
  check(resolve_inode(dir,reference),"real symlinked parent");
  const int count=100000;
  lookups=0;
  auto start=std::chrono::steady_clock::now();
  for(int i=0;i<count;++i) {
    check(resolve_inode(dir,actual) && actual==reference,"baseline identity");
  }
  auto baseline=std::chrono::steady_clock::now()-start;
  check(lookups==count,"baseline lookup count");
  lookups=0;
  start=std::chrono::steady_clock::now();
  BulkParentLookup cache(dir);
  for(int i=0;i<count;++i) {
    check(cache.get(dir,actual,[&](uint64_t& ino){return resolve_inode(dir,ino);}) && actual==reference,"candidate identity");
  }
  auto candidate=std::chrono::steady_clock::now()-start;
  check(lookups==1,"one successful parent lookup per enumeration");
  check(cache.get(other,actual,[&](uint64_t& ino){return resolve_inode(other,ino);}),"other parent lookup");
  check(cache.get(other,actual,[&](uint64_t& ino){return resolve_inode(other,ino);}),"other parent not cached");
  check(lookups==3,"different parent always looked up");
  const char* absent="/not-yet";
  BulkParentLookup retry(absent);
  check(!retry.get(absent,actual,[&](uint64_t& ino){return resolve_inode(absent,ino);}),"failure not accepted");
  std::filesystem::create_directory(p/"not-yet");
  check(retry.get(absent,actual,[&](uint64_t& ino){return resolve_inode(absent,ino);}),"failed lookup retried");
  BulkParentLookup next(dir);
  check(next.get(dir,actual,[&](uint64_t& ino){return resolve_inode(dir,ino);}) && actual==reference,"next enumeration refreshes");
  check(lookups==6,"fresh syscall and retry counts");
  std::printf("PASS: %d parent lookups -> 1; matching real path identities; failures retried; no cross-call cache\n",count);
  std::printf("parent lookup only: baseline %.3f ms, candidate %.3f ms\n",
      std::chrono::duration<double,std::milli>(baseline).count(),
      std::chrono::duration<double,std::milli>(candidate).count());
  std::filesystem::remove_all(p);
}
