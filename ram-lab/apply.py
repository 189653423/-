#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path
src=Path(sys.argv[1])
here=Path(__file__).resolve().parent
def edit(path, pairs):
    p=src/path
    s=p.read_text()
    for a,b in pairs:
        if s.count(a)!=1: raise RuntimeError(f"{path}: nonunique/missing anchor {a[:90]}")
        s=s.replace(a,b)
    p.write_text(s)
edit("kernel/shm.cpp",[
("// (large blocks are kept on their own free list by exact page count).","// (large blocks are kept in address order, coalesced and split on reuse)."),
("constexpr int kClasses = 16;                 // 32 << 0 .. 32 << 15 (1 MiB)","constexpr int kClasses = 16;                 // 32 << 0 .. 32 << 15 (1 MiB)\nconstexpr uint64_t kMaxClass = 32ull << (kClasses - 1);\nconstexpr uint64_t kReclaimClass = 64ull << 10;"),
("Block* free_large;","Block* free_large;  // sorted by arena address"),
("""      Block** prev = &g_hdr->free_large;
      for (b = g_hdr->free_large; b; prev = &b->next, b = b->next)
        if (b->size == size) { *prev = b->next; break; }
      if (!b) {""","""      // Best fit, with an exact match as the fast path. Reuse a larger free run
      // rather than extending the arena for every slightly different size.
      Block** best = nullptr;
      for (Block** prev = &g_hdr->free_large; *prev; prev = &(*prev)->next) {
        if ((*prev)->size < size) continue;
        if (!best || (*prev)->size < (*best)->size) best = prev;
        if ((*prev)->size == size) break;
      }
      b = best ? *best : nullptr;
      if (b) {
        const uint64_t rest = b->size - size;
        if (rest > kMaxClass) {
          auto* tail = reinterpret_cast<Block*>(reinterpret_cast<uint8_t*>(b) + size);
          tail->size = rest;
          tail->next = b->next;
          *best = tail;
          b->size = size;
        } else {
          // Keep the entire run if the remainder would be confused with a size class.
          *best = b->next;
          size = b->size;
        }
      } else {"""),
("if (c < 0) zero(r, b->size - sizeof(Block));","if (b->size >= kReclaimClass) zero(r, b->size - sizeof(Block));"),
("// just to fill it with zeros: clear complete pages through MADV_REMOVE and keep\n    // the boundary bytes correct. Small blocks still use the fast memset path.","// just to fill it with zeros. The same applies to medium size-class blocks.\n    // Keep boundary bytes correct; smaller blocks use the fast memset path."),
("if (!small) {\n    const auto span","if (b->size >= kReclaimClass) {\n    const auto span"),
("""    b->next = g_hdr->free_large;
    g_hdr->free_large = b;""","""    // Only merge physically adjacent large runs; alignment gaps and small live
    // allocations must never be treated as free. Preserve the first header.
    Block** link = &g_hdr->free_large;
    Block* previous = nullptr;
    const auto at = reinterpret_cast<uintptr_t>(b);
    while (*link && reinterpret_cast<uintptr_t>(*link) < at) {
      previous = *link;
      link = &previous->next;
    }
    b->next = *link;
    *link = b;
    if (previous && reinterpret_cast<uintptr_t>(previous) + previous->size == at) {
      previous->size += b->size;
      previous->next = b->next;
      b = previous;
    }
    if (b->next && reinterpret_cast<uintptr_t>(b) + b->size == reinterpret_cast<uintptr_t>(b->next)) {
      b->size += b->next->size;
      b->next = b->next->next;
    }""")
])
edit("app/src/dev/idroid/panel/ResourceMonitor.java",[
("private static final long INTERVAL = 5000, LIMIT = 1024 * 1024;","private static final long INTERVAL = 5000, MEMORY_INTERVAL = 30000, LIMIT = 1024 * 1024;"),
("long last = 0, lastFrames = 0;","long last = 0, lastFrames = 0, lastMemory = -MEMORY_INTERVAL;"),
("StringBuilder rows = new StringBuilder();","StringBuilder rows = new StringBuilder();\n                boolean sampleMemory = now - lastMemory >= MEMORY_INTERVAL;\n                StringBuilder memory = new StringBuilder();"),
("current.put(pid, sample);",'''current.put(pid, sample);
                        if (sampleMemory) {
                            long pss = MemorySample.read(new File(dir, "smaps_rollup"));
                            // Recheck identity after reading a potentially expensive proc file.
                            if (pss >= 0 && ProcSample.parse(readStat(new File(dir, "stat"))).start == sample.start)
                                memory.append(wall).append(',').append(pid).append(',').append(sample.start)
                                    .append(',').append(ProcSample.csv(sample.name)).append(',').append(pss).append('\\n');
                        }'''),
("if (rows.length() > 0) append(home, rows.toString());",'''if (rows.length() > 0) append(home, "resource-profile", HEADER, rows.toString());
                if (sampleMemory) {
                    lastMemory = now;
                    if (memory.length() > 0) append(home, "memory-profile", "unix_ms,pid,start_ticks,comm,pss_kib\\n", memory.toString());
                }'''),
("append(File home, String rows)","append(File home, String stem, String header, String rows)"),
('new File(home, "resource-profile.csv"), old = new File(home, "resource-profile.previous.csv")','new File(home, stem + ".csv"), old = new File(home, stem + ".previous.csv")'),
("out.write(HEADER.getBytes(StandardCharsets.UTF_8))","out.write(header.getBytes(StandardCharsets.UTF_8))")
])
edit("app/src/dev/idroid/panel/LogShare.java",[
('"resource-profile.previous.csv"};','"resource-profile.previous.csv", "memory-profile.csv", "memory-profile.previous.csv"};')])
for name,dest in [("ram_reclaim_test.cpp","tests/host/ram_reclaim_test.cpp"),("MemorySample.java","app/src/dev/idroid/panel/MemorySample.java"),("MemorySampleTest.java","tests/host/MemorySampleTest.java")]:
    p=src/dest
    if p.exists(): raise RuntimeError("already applied: "+str(p))
    p.write_bytes((here/name).read_bytes())
