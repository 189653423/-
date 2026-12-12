#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Don't publish stale IOSurface contents when a GPU wait/download fails."""
from pathlib import Path
import sys
src=Path(sys.argv[1])
def edit(file, pairs):
    p=src/file
    s=p.read_text()
    for before,after in pairs:
        if s.count(before)!=1: raise RuntimeError(f"{file}: missing/ambiguous {before[:120]}")
        s=s.replace(before,after)
    p.write_text(s)

edit("gpu/host/gpu-host.cpp",[
    ('''            say("surface %u: a CPU lock goes on with a command buffer that writes it not complete after 5 s",
                surface);
          break;''','''            say("surface %u: CPU lock timed out waiting for a GPU writer after 5 s", surface);
          result = kIOReturnTimeout;
          break;'''),
    ('''      if (result == kIOReturnSuccess && status_of(reply) != RGFX_STATUS_OK && ++surface_downloads_refused_ <= 8)
        say("surface %u: the device's copy was not written to its pages (status %u)", surface, status_of(reply));''','''      if (result == kIOReturnSuccess && status_of(reply) != RGFX_STATUS_OK) {
        if (++surface_downloads_refused_ <= 8)
          say("surface %u: the device's copy was not written to its pages (status %u)", surface, status_of(reply));
        result = kIOReturnNotReady;
      }'''),
    ('''      if (result == kIOReturnSuccess) {
        if (written) ++surface_downloads_;
        // The writes waited for are done with.
        idroid_graphics::retire_snapshot(now.writes, writes);
        if (!read_only) store64(region_ + now.offset + kSurfaceGenAt, ++now.cpu_gen);
      } else if (written) {
        now.written = true;
      }''','''      if (idroid_graphics::finish_surface_sync(now.writes, writes, now.written, written,
                                                result == kIOReturnSuccess)) {
        if (written) ++surface_downloads_;
        if (!read_only) store64(region_ + now.offset + kSurfaceGenAt, ++now.cpu_gen);
      }'''),
    ("uint32_t surfaces_refused_ = 0, surface_downloads_refused_ = 0, surface_waits_out_ = 0;",
     "uint32_t surfaces_refused_ = 0;\n  std::atomic<uint32_t> surface_downloads_refused_{0}, surface_waits_out_{0};")
])
edit("gpu/host/frame_state.hpp",[
    ("} // namespace idroid_graphics",'''// On failure keep both the outstanding writes and the dirty bit for a retry.
// On success retire only the snapshot, never writes arriving during the transfer.
inline bool finish_surface_sync(SurfaceWrites& current, const SurfaceWrites& snapshot,
                                bool& dirty, bool was_dirty, bool success) {
  if (!success) {
    dirty = dirty || was_dirty;
    return false;
  }
  retire_snapshot(current, snapshot);
  return true;
}
} // namespace idroid_graphics''')
])
edit("kernel/gpu.h",[("void surface_lock(uint32_t id, bool read_only);","int32_t surface_lock(uint32_t id, bool read_only);")])
edit("kernel/gpu.cpp",[
    ("void surface_lock(uint32_t id, bool read_only) { any_call(gpulink::kSurfaceLock, {id, read_only ? 1u : 0u}); }",
     "int32_t surface_lock(uint32_t id, bool read_only) { return any_call(gpulink::kSurfaceLock, {id, read_only ? 1u : 0u}); }")
])
edit("kernel/iosurface.cpp",[
    ("if (index == 2 && word(l, kStOnGpu)->load(std::memory_order_relaxed)) gpu::surface_lock(id, read_only);",
     '''if (index == 2 && word(l, kStOnGpu)->load(std::memory_order_relaxed)) {
        const int32_t result = gpu::surface_lock(id, read_only);
        if (result != 0) return static_cast<uint32_t>(result);
      }'''),
    ('''void cpu_reads(uint32_t id) {
  Local l;
  if (local(id, &l) && word(l, kStOnGpu)->load(std::memory_order_relaxed)) gpu::surface_lock(id, true);
}''','''bool cpu_reads(uint32_t id) {
  Local l;
  if (!local(id, &l)) return false;
  return !word(l, kStOnGpu)->load(std::memory_order_relaxed) || gpu::surface_lock(id, true) == 0;
}''')
])
edit("kernel/iosurface.h",[("void cpu_reads(uint32_t id);","bool cpu_reads(uint32_t id);")])
edit("kernel/iokit.cpp",[
    ("  iosurface::cpu_reads(id);\n  return true;",
     '''  if (!iosurface::cpu_reads(id)) {
    iosurface::unhold(id);
    t_front_read = 0;
    return false;  // don't send a partially rendered fallback frame
  }
  return true;''')
])
edit("tests/host/iokittest.cpp",[("void cpu_reads(uint32_t) {}","bool cpu_reads(uint32_t) { return true; }")])
edit("tests/host/iosurfacetest.cpp",[("void surface_lock(uint32_t, bool) {}","int32_t surface_lock(uint32_t, bool) { return 0; }")])
edit("tests/host/frame_state_test.cpp",[
    ('  puts("PASS 200000 randomized queue/write/retirement operations match reference model");',
     '''  puts("PASS 200000 randomized queue/write/retirement operations match reference model");
  SurfaceWrites pending{{3,10},{4,20}};
  auto before = pending;
  bool dirty = false;
  assert(!finish_surface_sync(pending,before,dirty,true,false));
  assert(dirty && pending == before);
  note_write(pending,3,11);
  note_write(pending,5,1);
  assert(finish_surface_sync(pending,before,dirty,true,true));
  assert(dirty && pending.size()==2 && pending[0]==std::make_pair(uint64_t(3),uint64_t(11)));
  assert(pending[1]==std::make_pair(uint64_t(5),uint64_t(1)));
  before = pending;
  dirty=false;
  assert(!finish_surface_sync(pending,before,dirty,false,false));
  assert(!dirty && pending==before);
  puts("PASS failed surface sync preserves dirty data; successful sync retains newer writes");''')
])

# Exercise the real guest-facing IOSurface trap, not just the host helper.
# A mapped backing file and controlled GPU responses let the real kernel
# code run the create / map / read / lock / retry / release path on ARM64.
edit("tests/host/iosurfacetest.cpp",[
    ("#include <limits>", """#include <limits>
#include <cstring>
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>"""),
    ("void* alloc(size_t) { abort(); }", """void* alloc(size_t n) {
  void* p = calloc(1, n);
  if (!p) abort();
  return p;
}"""),
    ("uint64_t allocate(uint64_t, uint64_t, uint64_t) { return 0; }\nvoid release(uint64_t, uint64_t) {}",
     """uint64_t allocate(uint64_t len, uint64_t, uint64_t align) {
  const size_t total = len + align;
  void* mapping = mmap(nullptr, total, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (mapping == MAP_FAILED) return 0;
  const uint64_t start = reinterpret_cast<uint64_t>(mapping);
  const uint64_t addr = (start + align - 1) & ~(align - 1);
  if (addr > start) munmap(mapping, addr - start);
  const uint64_t tail = start + total - addr - len;
  if (tail) munmap(reinterpret_cast<void*>(addr + len), tail);
  return addr;
}
void release(uint64_t addr, uint64_t len) { munmap(reinterpret_cast<void*>(addr), len); }"""),
    ("bool surface_ram(int*, uint64_t*) { return false; }",
     """int g_ram_fd = -1;
uint64_t g_ram_size = 0;
int32_t g_lock_result = 0;
uint32_t g_locks = 0;
bool g_read_only = false;
bool surface_ram(int* fd, uint64_t* size) {
  if (g_ram_fd < 0) return false;
  *fd = g_ram_fd;
  *size = g_ram_size;
  return true;
}"""),
    ("int32_t surface_lock(uint32_t, bool) { return 0; }",
     """int32_t surface_lock(uint32_t, bool read_only) {
  ++g_locks;
  g_read_only = read_only;
  return g_lock_result;
}"""),
    ("int main() {", """static void test_gpu_lock_errors() {
  char name[] = "/tmp/idroid-surface-test-XXXXXX";
  gpu::g_ram_fd = mkstemp(name);
  if (gpu::g_ram_fd < 0) { check(false, "temporary surface RAM"); return; }
  unlink(name);
  gpu::g_ram_size = 4 * vm::kPage;
  if (ftruncate(gpu::g_ram_fd, gpu::g_ram_size)) {
    check(false, "size surface RAM");
    close(gpu::g_ram_fd); gpu::g_ram_fd = -1; return;
  }
  iosurface::init();
  iosurface::Props p{};
  p.width = 16; p.height = 16; p.pixel_format = 0x42475241;
  std::vector<uint64_t> out;
  std::vector<uint8_t> reply;
  const int32_t created = iosurface::method(0, {}, "", &p, out, reply);
  check(created == 0 && reply.size() >= 0x28, "create real GPU-backed IOSurface");
  if (created == 0 && reply.size() >= 0x28) {
    uint32_t id = 0;
    uint64_t base = 0, len = 0, at = 0, pages = 0;
    memcpy(&base, reply.data(), sizeof base);
    memcpy(&id, reply.data() + 0x18, sizeof id);
    memcpy(&len, reply.data() + 0x20, sizeof len);
    const bool registered = iosurface::pages_for_gpu(id, base, len, &at, &pages);
    check(registered && pages >= len, "register surface pages with GPU");
    if (registered) {
      constexpr uint32_t timeout = 0xe00002d6u;
      gpu::g_lock_result = static_cast<int32_t>(timeout);
      uint32_t seed = 0xdeadbeefu;
      uint64_t args[] = {id, 1, reinterpret_cast<uint64_t>(&seed)};
      check(iosurface::trap(2, args) == timeout && seed == 0xdeadbeefu &&
                gpu::g_locks == 1 && gpu::g_read_only,
            "read lock forwards GPU failure without publishing a seed");
      check(!iosurface::cpu_reads(id) && gpu::g_locks == 2,
            "framebuffer read rejects stale GPU contents");
      args[1] = 0;
      check(iosurface::trap(2, args) == timeout && seed == 0xdeadbeefu &&
                gpu::g_locks == 3 && !gpu::g_read_only,
            "write lock forwards GPU failure without publishing a seed");
      gpu::g_lock_result = 0;
      check(iosurface::trap(2, args) == 0 && seed == 1 && gpu::g_locks == 4,
            "retry of failed write lock succeeds with unchanged seed");
      check(iosurface::trap(3, args) == 0 && seed == 2,
            "successful write unlock advances seed");
      check(iosurface::cpu_reads(id) && gpu::g_locks == 5 && gpu::g_read_only,
            "framebuffer read recovers once GPU synchronization succeeds");
    }
    const uint64_t release[] = {id};
    check(iosurface::trap(5, release) == 0, "release real GPU-backed IOSurface");
  }
  close(gpu::g_ram_fd); gpu::g_ram_fd = -1;
}

int main() {"""),
    ("  if (failures) {", "  test_gpu_lock_errors();\n  if (failures) {")
])

print("Surface synchronization errors propagate without retiring pending writes")
