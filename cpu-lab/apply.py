#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply CPU-only lock and shared-wait changes to the reviewed source."""
import re
import sys
from pathlib import Path
src=Path(sys.argv[1])
here=Path(__file__).resolve().parent
def replace(s,a,b):
    if a not in s: raise RuntimeError("CPU source anchor missing: "+a)
    return s.replace(a,b)
for f,pairs in [
    ('kernel/signals.cpp',[
        ('std::atomic<int> g_retired_lock{0};','PrivateLock g_retired_lock;'),
        ('while (g_retired_lock.exchange(1, std::memory_order_acquire)) sched_yield();','g_retired_lock.lock();'),
        ('g_retired_lock.store(0, std::memory_order_release);','g_retired_lock.unlock();'),
        ('g_retired_lock.store(0);','g_retired_lock.reset_after_fork();')]),
    ('kernel/vm.cpp',[
        ('std::atomic_flag g_lock = ATOMIC_FLAG_INIT;','PrivateLock g_lock;'),
        ('while (g_lock.test_and_set(std::memory_order_acquire)) {}','g_lock.lock();'),
        ('g_lock.clear(std::memory_order_release);','g_lock.unlock();'),
        ('g_lock.clear();','g_lock.reset_after_fork();')]),
    ('kernel/memobj.cpp',[(f'std::atomic_flag g_{n}_lock = ATOMIC_FLAG_INIT;',f'PrivateLock g_{n}_lock;') for n in ('local','completed')]
        +[(f'while (g_{n}_lock.test_and_set(std::memory_order_acquire)) {{}}',f'g_{n}_lock.lock();') for n in ('local','completed')]
        +[(f'g_{n}_lock.clear(std::memory_order_release);',f'g_{n}_lock.unlock();') for n in ('local','completed')]
        +[(f'g_{n}_lock.clear(std::memory_order_relaxed);',f'g_{n}_lock.reset_after_fork();') for n in ('local','completed')])
]:
    p=src/f
    s=replace(p.read_text(),'#include "log.h"','#include "log.h"\n#include "private_lock.h"')
    for a,b in pairs: s=replace(s,a,b)
    if f.endswith('memobj.cpp'):
        s=replace(s,'#include "private_lock.h"','#include "private_lock.h"\n#include "remote_wait.h"')
        a=s.index('// Async-signal-safe bounded wait')
        b=s.index('\ninline void erase_slot_locked',a)
        s=s[:a]+'''// The shared slot may be owned by another guest process. Sleep until its owner
// publishes a result, using a bounded wait instead of polling.
bool wait_remote_slot(RemoteMap& rm) {
  return wait_remote_busy(rm.state, 200000000);
}
'''+s[b:]
        s=replace(s,'rm.state.store(0, std::memory_order_release);','publish_remote_state(rm.state, 0);')
        s=re.sub(r'(?<!n)rm\.state\.store\(1, std::memory_order_release\);','publish_remote_state(rm.state, 1);',s)
        s=replace(s,'rm.immutable = imm;\n    publish_remote_state(rm.state, 1);','rm.immutable = imm;\n    rm.state.store(1, std::memory_order_release);')
        s=replace(s,'rm.state.load(std::memory_order_acquire)','remote_state(rm.state)')
        s=replace(s,'g->remote[cand].state.load(std::memory_order_acquire)','remote_state(g->remote[cand].state)')
        s=replace(s,'rm.state.compare_exchange_strong(exp, 2, std::memory_order_acq_rel)','claim_remote_busy(rm.state, exp)')
        s=replace(s,'// 3 = initializing under g->lock.','// 3 = initializing under g->lock. Bit 2 marks a busy slot with futex waiters.')
        s=replace(s,'Protected by an async-signal-safe spinlock','Protected by an async-signal-safe private futex lock')
        s=replace(s,'clear the spinlocks directly','reset the private locks directly')
        assert s.count('claim_remote_busy(rm.state, exp)')==4
        assert s.count('publish_remote_state(rm.state,')==12
    p.write_text(s)
for name, dest in [('remote_wait.h','kernel/remote_wait.h'),('cpu_wait_test.cpp','tests/host/cpu_wait_test.cpp'),('cpu_vm_test.cpp','tests/host/cpu_vm_test.cpp')]:
    p=src/dest
    if p.exists(): raise RuntimeError("CPU change already applied: "+str(p))
    p.write_bytes((here/name).read_bytes())
