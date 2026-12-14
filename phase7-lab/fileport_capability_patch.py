#!/usr/bin/env python3
"""CI-only additional fileport capability check, applied after fileport_relay_patch.

Require a live Mach send right for every descriptor retrieval, including
same-process and legacy non-relay paths. Does not solve fd reclamation,
host-internal fd isolation, fork lifetime, or production sandbox enforcement.
"""
from pathlib import Path
import sys
from fileport_relay_patch import edit

def apply(root):
    # A fileport is a dynamically owned send-right handle, not a task's
    # permanent special port. Last-right deallocation must release its Mach
    # name. The retained host fd/table slot still needs separate reclamation.
    edit(root,"kernel/ipc.cpp",
         "k == mig::Kobj::kVoucher || k == mig::Kobj::kEventlink || k == mig::Kobj::kTaskIdentityToken;",
         "k == mig::Kobj::kVoucher || k == mig::Kobj::kEventlink || k == mig::Kobj::kTaskIdentityToken ||\n         k == mig::Kobj::kFileport;")
    edit(root,"kernel/bsd_misc.cpp",
         """  if (ipc::kobject_of(name, &idx) != mig::Kobj::kFileport) return Sys::fail(d::EINVAL_);
  FileportTable* t = fileports();
  Fileport fp;""",
         """  if (ipc::kobject_of(name, &idx) != mig::Kobj::kFileport) return Sys::fail(d::EINVAL_);
  const int32_t caller = proc::self_pid();
  const int task = proc::task_of_pid(caller);
  if (!ipc::fileport_send_right(task, caller, name, idx)) return Sys::fail(d::EINVAL_);
  FileportTable* t = fileports();
  if (!t) return Sys::fail(d::ENOMEM_);
  Fileport fp;""")
    edit(root,"kernel/bsd_misc.cpp",
         """    fp = t->f[idx];
  }
  int fd = -1;
  if (fp.host_pid == getpid()) {""",
         """    fp = t->f[idx];
  }
  // Recheck the caller's right immediately before retrieving the descriptor.
  // Already acquired descriptors remain valid after the port is deallocated.
  if (!ipc::fileport_send_right(task, caller, name, idx)) return Sys::fail(d::EINVAL_);
  int fd = -1;
  if (fp.host_pid == getpid()) {""")

if __name__=="__main__":
    apply(Path(sys.argv[1]))
