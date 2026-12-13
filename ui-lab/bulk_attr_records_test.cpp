// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the actual production attribute encoder on ARM64. Link only the
// used sections; unrelated syscall dispatch paths are not called here.
#include "../../kernel/bsd_fs.cpp"
#include <cstdlib>
#include <filesystem>
#include <string>

namespace idroid {
uint32_t g_log_mask = 0;
void logf(const char*, ...) {}
[[noreturn]] void fatal(const char*, ...) { std::abort(); }
}

namespace idroid::trap {
static void check_record(bool ok,const char* why) {
  if (!ok) { std::fprintf(stderr,"FAIL: %s\n",why); std::exit(1); }
}
static void compare_record(const std::string& guest, BulkParentLookup& cache,
                           uint32_t common, uint32_t dir, uint32_t file) {
  char hp[path::kMax];
  check_record(path::resolve(guest.c_str(),false,hp)==0,"resolve child");
  uint32_t attrs[6]={5,common,0,dir,file,0};
  alignas(8) uint8_t before[8192]={}, after[8192]={};
  Sys a=do_getattrlist(hp,guest.c_str(),reinterpret_cast<uint64_t>(attrs),
                         reinterpret_cast<uint64_t>(before),sizeof before,1);
  Sys b=do_getattrlist(hp,guest.c_str(),reinterpret_cast<uint64_t>(attrs),
                         reinterpret_cast<uint64_t>(after),sizeof after,1,-1,&cache);
  uint32_t len=0; std::memcpy(&len,before,sizeof len);
  check_record(a.err==0 && b.err==0,"both encoders succeed");
  check_record(len>=4 && len<=sizeof before,"valid attribute length");
  check_record(std::memcmp(before,after,sizeof before)==0,"identical attribute record");
}
int test_bulk_attr_records() {
  char root[]="/tmp/ui-records.XXXXXX";
  check_record(mkdtemp(root)!=nullptr,"mkdtemp");
  std::filesystem::path p(root);
  auto folder=p/"private/var/mobile/Library/Caches/icons";
  std::filesystem::create_directories(folder);
  std::filesystem::create_directory_symlink("private/var",p/"var");
  std::filesystem::create_directory(folder/"directory");
  for(int i=0;i<128;++i) {
    auto name=folder/("icon"+std::to_string(i));
    FILE* fp=std::fopen(name.c_str(),"w");
    check_record(fp!=nullptr,"create real file");
    std::fputs("icon asset",fp);
    std::fclose(fp);
  }
  std::filesystem::create_symlink("icon1",folder/"link");
  path::set_root(root);
  const char* dir="/var/mobile/Library/Caches/icons";
  // Include name, fsid, object/parent ID, timestamps, access bits, full path,
  // returned set. Compare two requested masks (with and without parent IDs).
  constexpr uint32_t base=0x80000000u|0x1u|0x4u|0x8u|0x20u|0x400u|0x8000u|0x10000u|0x20000u|0x2000000u|0x8000000u;
  constexpr uint32_t parent=0x80u|0x4000000u;
  for(uint32_t common : {base, base|parent}) {
    BulkParentLookup cache(dir);
    for(int i=0;i<128;++i)
      compare_record(std::string(dir)+"/icon"+std::to_string(i),cache,common,0x3,0x7);
    compare_record(std::string(dir)+"/directory",cache,common,0x3,0x7);
    compare_record(std::string(dir)+"/link",cache,common,0x3,0x7);
    // A different parent and a volume root keep the original special cases.
    compare_record("/private/var",cache,common,0x3,0x7);
    compare_record("/private/var/mobile",cache,common,0x3,0x7);
  }
  std::filesystem::remove_all(p);
  std::puts("PASS: 264 byte-identical actual attribute records: files, symlinks, directories, mount roots; with and without parent IDs");
  return 0;
}
}  // namespace idroid::trap
int main() { return idroid::trap::test_bulk_attr_records(); }
