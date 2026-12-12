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
print("Surface synchronization errors propagate without retiring pending writes")
