#!/usr/bin/env python3
"""Offline candidate: replace raw fileport fd slots with a separate owner.

Apply to materialized source after socket_identity_patch, INSTEAD of the
legacy relay/capability patches. Existing shared IPC is not a protected
authority against malicious native code; no real Apple credentials.
"""
from pathlib import Path
import sys

def replace_once(s, before, after):
    if s.count(before) != 1:
        raise ValueError(f"missing/ambiguous anchor: {before[:120]}")
    return s.replace(before, after, 1)

IPC_DECL = """// Offline fileport owner: names are scoped to a verified peer task.
uint32_t fileport_bind(int task, int32_t pid, uint64_t token, uint64_t* key);
uint64_t fileport_resolve(int task, int32_t pid, uint32_t name, uint64_t* key);
bool fileport_live(uint64_t key, uint64_t token);
void fileport_cancel(int task, int32_t pid, uint32_t name, uint64_t key);
"""
IPC_IMPL = r'''
// The broker holds exactly one lease per live Mach port (not per user ref).
// An in-flight message retains srights, including when its exporter exits.
static bool fileport_task(int task, int32_t pid) {
  return task >= 0 && task < kMaxTasks && g->tasks[task].used &&
         g->tasks[task].pid == pid;
}

uint32_t fileport_bind(int task, int32_t pid, uint64_t token, uint64_t* key) {
  IpcHold h;
  if (!token || !fileport_task(task, pid)) return 0;
  uint32_t id = alloc_port(Kind::kKobj);
  Port& p = g->ports[id];
  p.kobj = mig::Kobj::kFileport;
  p.kobj_data = token;
  p.srights = 1;
  *key = port_key(id);
  return insert_in(task, id, R_SEND);
}

static Entry* fileport_entry(int task, int32_t pid, uint32_t name) {
  if (!fileport_task(task, pid)) return nullptr;
  Entry* e = entry_in(task, name);
  if (!e || !e->send_urefs || e->dead_urefs || e->port >= kMaxPorts ||
      !port_alive(e->port, e->port_gen)) return nullptr;
  const Port& p = g->ports[e->port];
  return p.kind == Kind::kKobj && p.kobj == mig::Kobj::kFileport && p.srights > 0
      ? e : nullptr;
}

uint64_t fileport_resolve(int task, int32_t pid, uint32_t name, uint64_t* key) {
  IpcHold h;
  Entry* e = fileport_entry(task, pid, name);
  if (!e) return 0;
  *key = port_key(e->port);
  return g->ports[e->port].kobj_data;
}

bool fileport_live(uint64_t key, uint64_t token) {
  IpcHold h;
  uint32_t id = static_cast<uint32_t>(key);
  if (!id || id >= kMaxPorts || !port_for_key(key)) return false;
  const Port& p = g->ports[id];
  return p.kind == Kind::kKobj && p.kobj == mig::Kobj::kFileport &&
         p.kobj_data == token && p.srights > 0;
}

void fileport_cancel(int task, int32_t pid, uint32_t name, uint64_t key) {
  IpcHold h;
  Entry* e = fileport_entry(task, pid, name);
  if (!e || port_key(e->port) != key) return;
  uint32_t id = e->port;
  --e->send_urefs;
  drop_send(id);
  if (!e->send_urefs && !e->recv && !e->sonce) free_name_in(task, name);
}

'''
BSD_IMPL = r'''// All retained descriptors live in the separate fileport owner process.
// No raw high fd table and no pidfd_getfd or /proc reopen fallback.
Sys fileport_makeport(int fd, uint64_t name_out) {
  if (fd < 0 || fd == kLogFd) return Sys::fail(d::EBADF_);
  if (torch::is_writable_fd(fd)) return Sys::fail(d::EPERM_);
  if (!vm::range_in_guest(name_out, sizeof(uint32_t))) return Sys::fail(d::EFAULT_);
  uint32_t name = fileport_kernel::create(fd);
  if (!name) return Sys::fail(d::err(errno));
  if (!copy_out(name_out, &name, sizeof name)) {
    ipc::port_deallocate(name);
    return Sys::fail(d::EFAULT_);
  }
  return Sys::ok();
}

Sys fileport_makefd(uint32_t name) {
  if (!name || name == UINT32_MAX) return Sys::fail(d::EINVAL_);
  int fd = fileport_kernel::duplicate(name);
  if (fd < 0) return Sys::fail(d::err(errno));
  return Sys::ok(static_cast<uint64_t>(fd));
}

'''
def apply(root):
    root = Path(root)
    lab = Path(__file__).resolve().parent
    paths = ["kernel/main.cpp", "kernel/ipc.cpp", "kernel/ipc.h",
             "kernel/proc.cpp", "kernel/proc.h", "kernel/bsd_misc.cpp"]
    data = {rel: (root / rel).read_text() for rel in paths}
    s = data["kernel/ipc.cpp"]
    s = replace_once(s,
        "k == mig::Kobj::kVoucher || k == mig::Kobj::kEventlink || k == mig::Kobj::kTaskIdentityToken;",
        "k == mig::Kobj::kVoucher || k == mig::Kobj::kEventlink || k == mig::Kobj::kTaskIdentityToken ||\n         k == mig::Kobj::kFileport;")
    # A fileport has no receive right. It can move/copy an existing send
    # right but must not synthesize a fresh send or send-once capability.
    s = replace_once(s,
        """  uint32_t id = e->port;
  Port& p = g->ports[id];
  switch (disposition) {""",
        """  uint32_t id = e->port;
  if (!id || id >= kMaxPorts) return false;
  Port& p = g->ports[id];
  if (p.kind == Kind::kKobj && p.kobj == mig::Kobj::kFileport &&
      (!e->send_urefs || !port_alive(id, e->port_gen) ||
       (disposition != 17 /*MOVE_SEND*/ && disposition != 19 /*COPY_SEND*/)))
    return false;
  switch (disposition) {""")
    # A rejected body never enqueues the message, so a temporary destination
    # COPY_SEND reference must not survive it. Scope this to COPY_SEND only:
    # full MOVE/right rollback and malformed-body validation are separate work.
    s = replace_once(s,
        """          Msg* m;
          send_err = copyin_msg(buf, a.send_size, a.bits, a.local, a.id, &m, &deallocs);
          if (!send_err) {
            m->dest_right = right == R_RECEIVE ? R_SEND : right;
            enqueue(dest_id, m);
          }""",
        """          const uint32_t dest_gen = g->ports[dest_id].gen;
          Msg* m;
          send_err = copyin_msg(buf, a.send_size, a.bits, a.local, a.id, &m, &deallocs);
          if (!send_err) {
            m->dest_right = right == R_RECEIVE ? R_SEND : right;
            enqueue(dest_id, m);
          } else if (remote_disp == 19 /*COPY_SEND*/ && right == R_SEND &&
                     port_alive(dest_id, dest_gen) && g->ports[dest_id].srights > 0) {
            drop_send(dest_id);
          }""")
    # Trace just the synthetic transfer message ID, never ordinary XPC
    # contents or credentials. Distinguish enqueue, copyout and rights loss.
    s = replace_once(s,
        """  m->next = nullptr;
  if (p.tail) p.tail->next = m;""",
        """  if (m->id == 0x4650 && m->ndesc == 1 && m->descs[0].type == 0) {
    const uint32_t fp = m->descs[0].port;
    if (fp && fp < kMaxPorts && g->ports[fp].kobj == mig::Kobj::kFileport)
      logf("fileport-probe enqueue sender=%d dest=%u receiver=%d fp=%u gen=%u refs=%d",
           m->sender_pid, id, p.recv_task >= 0 ? g->tasks[p.recv_task].pid : -1,
           fp, g->ports[fp].gen, g->ports[fp].srights);
  }
  m->next = nullptr;
  if (p.tail) p.tail->next = m;""")
    s = replace_once(s,
        """        d.port = insert(id, d.right);
      } else if (d.type == 2) {""",
        """        d.port = insert(id, d.right);
        if (m->id == 0x4650 && id && id < kMaxPorts &&
            g->ports[id].kobj == mig::Kobj::kFileport)
          logf("fileport-probe copyout receiver=%d fp=%u gen=%u refs=%d name=%#x",
               g->tasks[g_task].pid, id, g->ports[id].gen, g->ports[id].srights, d.port);
      } else if (d.type == 2) {""")
    anchor = "// WebKit passes semaphore send rights between WebContent and the GPU process."
    data["kernel/ipc.cpp"] = replace_once(s, anchor, IPC_IMPL + anchor)
    anchor = "mig::Kobj kobject_of(uint32_t name, uint64_t* data = nullptr);"
    data["kernel/ipc.h"] = replace_once(data["kernel/ipc.h"], anchor, anchor + "\n" + IPC_DECL)

    s = data["kernel/proc.cpp"]
    anchor = "int32_t guest_pid_of(int32_t host_pid) {"
    impl = r'''// Bind the actual peer host PID to a single live guest process/task.
bool fileport_peer(int32_t host_pid, int32_t* pid, int* task) {
  shm::Hold h(g->lock);
  Proc* p = by_host_pid(host_pid);
  if (!p || p->exited || p->task_gone || p->task < 0) return false;
  *pid = p->pid;
  *task = p->task;
  return true;
}

'''
    data["kernel/proc.cpp"] = replace_once(s, anchor, impl + anchor)
    anchor = "int32_t guest_pid_of(int32_t host_pid);"
    # Preserve the existing trailing comment.
    data["kernel/proc.h"] = replace_once(data["kernel/proc.h"], anchor,
        "bool fileport_peer(int32_t host_pid, int32_t* pid, int* task);\n" + anchor)
    s = data["kernel/bsd_misc.cpp"]
    s = replace_once(s, '#include "shm.h"', '#include "shm.h"\n#include "fileport_kernel_broker.h"\n#include "torch.h"\n#include "vm.h"')
    begin = "// Fileports: a descriptor sent in a Mach message (xpc_fd_create)."
    end = "Sys persona_call(const uint64_t* a) {"
    if s.count(begin)!=1 or s.count(end)!=1 or s.index(begin)>=s.index(end):
        raise ValueError("unexpected fileport block")
    old=s[s.index(begin):s.index(end)]
    for required in ("struct FileportTable", "SYS_pidfd_getfd", "t->n++ % 4096"):
        if required not in old: raise ValueError("unexpected baseline or legacy patch applied")
    data["kernel/bsd_misc.cpp"] = s.replace(old, BSD_IMPL, 1)

    s = data["kernel/main.cpp"]
    s = replace_once(s, '#include "ipc.h"', '#include "ipc.h"\n#include "fileport_kernel_broker.h"')
    old = """  // launchd is pid 1; other first programs (tests) get an ordinary pid, since pid 1
  // makes dyld point stdin/stdout/stderr at /dev/null.
  if (first_pid < 0) first_pid = strcmp(program, "/sbin/launchd") == 0 ? 1 : 100;
  ipc::init(first_pid);
  proc::init_first(first_pid);
"""
    s = replace_once(s, old, "")
    data["kernel/main.cpp"] = replace_once(s, "  shm::init();\n",
        "  shm::init();\n"+old+
        '  if (!fileport_kernel::start()) fatal("offline fileport owner failed to start");\n')
    headers = ("fileport_lease.h", "fileport_broker.h", "fileport_kernel_broker.h")
    header_data = {name:(lab / name).read_bytes() for name in headers}
    # All anchors and source headers validated before any file is changed.
    for rel, source in data.items(): (root / rel).write_text(source)
    for name, source in header_data.items(): (root / "kernel" / name).write_bytes(source)

if __name__ == "__main__":
    apply(Path(sys.argv[1]))
