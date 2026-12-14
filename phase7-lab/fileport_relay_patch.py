#!/usr/bin/env python3
"""Isolated CI candidate: explicitly transfer launchd's exported socket via SCM_RIGHTS.

No ptrace permission changes. The relay accepts only a live Mach send right
for the exact fileport, checked against the peer's actual guest task.
This deliberately does not implement general fileport reclamation or
sender-independent lifetime; it is not a production security boundary.
"""
from pathlib import Path
import sys


def edit(root, rel, before, after):
    p = root / rel
    s = p.read_text()
    if s.count(before) != 1:
        raise ValueError(f"{rel}: missing/ambiguous anchor {before[:80]}")
    p.write_text(s.replace(before, after, 1))


def apply(root):
    anchor = "mig::Kobj kobject_of(uint32_t name, uint64_t* data = nullptr);"
    edit(root, "kernel/ipc.h", anchor, anchor + "\nbool fileport_send_right(int task, int32_t pid, uint32_t name, uint64_t data);")
    anchor = "// WebKit passes semaphore send rights between WebContent and the GPU process."
    edit(root, "kernel/ipc.cpp", anchor, r'''// Called only by the host fileport relay after authenticating the peer process.
bool fileport_send_right(int task, int32_t pid, uint32_t name, uint64_t data) {
  IpcHold h;
  if (task < 0 || task >= kMaxTasks || !g->tasks[task].used ||
      g->tasks[task].pid != pid) return false;
  Entry* e = entry_in(task, name);
  if (!e || !e->send_urefs || e->dead_urefs || !port_alive(e->port, e->port_gen))
    return false;
  const Port& p = g->ports[e->port];
  return p.kind == Kind::kKobj && p.kobj == mig::Kobj::kFileport &&
         p.kobj_data == data;
}

''' + anchor)
    edit(root, "kernel/bsd_misc.cpp", '#include "shm.h"', '''#include "shm.h"
#include "signals.h"
#include "vm.h"
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/time.h>
#include <cstddef>''')
    edit(root, "kernel/bsd_misc.cpp",
         "struct Fileport { int32_t host_pid; int32_t fd; };",
         "struct Fileport { int32_t host_pid; int32_t fd; uint32_t relay; };")
    anchor = "Sys fileport_makeport(int fd, uint64_t name_out) {"
    edit(root, "kernel/bsd_misc.cpp", anchor, r'''// Only sockets voluntarily exported by guest launchd are eligible. No request
// can name a host fd; the index is resolved in our existing fileport table.
struct RelayRequest { uint32_t index; uint32_t name; };
static int relay_listener = -1;

socklen_t relay_address(sockaddr_un& a, int32_t pid) {
  a = {};
  a.sun_family = AF_UNIX;
  int n = snprintf(a.sun_path + 1, sizeof a.sun_path - 1, "idroid-fileport-%d", pid);
  return static_cast<socklen_t>(offsetof(sockaddr_un, sun_path) + 1 + n);
}

void relay_timeouts(int fd) {
  timeval tv{2, 0};
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
}

bool relay_peer(int fd, ucred& peer) {
  socklen_t len = sizeof peer;
  return getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &len) == 0 &&
         len == sizeof peer && peer.uid == getuid() && peer.pid > 0;
}

bool relay_send(int sock, int fd) {
  char tag = 'F';
  iovec io{&tag, 1};
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
  msghdr m{};
  m.msg_iov = &io; m.msg_iovlen = 1;
  m.msg_control = control; m.msg_controllen = sizeof control;
  cmsghdr* c = CMSG_FIRSTHDR(&m);
  c->cmsg_level = SOL_SOCKET; c->cmsg_type = SCM_RIGHTS;
  c->cmsg_len = CMSG_LEN(sizeof(int));
  memcpy(CMSG_DATA(c), &fd, sizeof fd);
  return sendmsg(sock, &m, MSG_NOSIGNAL) == 1;
}

int relay_receive(int sock) {
  char tag = 0;
  iovec io{&tag, 1};
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int) * 4)]{};
  msghdr m{};
  m.msg_iov = &io; m.msg_iovlen = 1;
  m.msg_control = control; m.msg_controllen = sizeof control;
  ssize_t n = recvmsg(sock, &m, MSG_CMSG_CLOEXEC);
  if (n < 0) return -1;
  int out = -1, count = 0;
  for (cmsghdr* c = CMSG_FIRSTHDR(&m); c; c = CMSG_NXTHDR(&m, c)) {
    if (c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS ||
        c->cmsg_len < CMSG_LEN(0)) continue;
    size_t size = (c->cmsg_len - CMSG_LEN(0)) / sizeof(int);
    for (size_t i = 0; i < size; ++i) {
      int fd;
      memcpy(&fd, CMSG_DATA(c) + i * sizeof fd, sizeof fd);
      if (count++ == 0) out = fd;
      else close(fd);
    }
  }
  if (n == 1 && tag == 'F' && count == 1 && !(m.msg_flags & (MSG_TRUNC | MSG_CTRUNC)))
    return out;
  if (out >= 0) close(out);
  errno = EPROTO;
  return -1;
}

void* relay_main(void* opaque) {
  int listener = static_cast<int>(reinterpret_cast<intptr_t>(opaque));
  for (;;) {
    int conn = accept4(listener, nullptr, nullptr, SOCK_CLOEXEC);
    if (conn < 0) { if (errno == EINTR) continue; break; }
    relay_timeouts(conn);
    ucred peer{};
    RelayRequest req{};
    if (relay_peer(conn, peer) &&
        recv(conn, &req, sizeof req, MSG_TRUNC) == sizeof req) {
      int32_t pid = proc::guest_pid_of(peer.pid);
      int task = pid > 0 ? proc::task_of_pid(pid) : -1;
      if (task >= 0 && ipc::fileport_send_right(task, pid, req.name, req.index)) {
        auto* t = fileports();
        Fileport fp{};
        {
          shm::Hold h(t->lock);
          if (req.index < t->n && req.index < 4096) fp = t->f[req.index];
        }
        // Check the capability again immediately before sending. All exported
        // slots remain unique for this boot and their descriptors stay retained.
        if (fp.relay && fp.host_pid == getpid() &&
            ipc::fileport_send_right(task, pid, req.name, req.index)) {
          int type = 0;
          socklen_t len = sizeof type;
          if (!getsockopt(fp.fd, SOL_SOCKET, SO_TYPE, &type, &len))
            relay_send(conn, fp.fd);
        }
      }
    }
    close(conn);
  }
  return nullptr;
}

// Called with the table lock held, only in launchd. Retain the listener high
// like the existing retained fileport descriptors; never pass it to a guest.
bool start_relay() {
  if (relay_listener >= 0) return true;
  int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
  if (fd < 0) return false;
  sockaddr_un a{};
  socklen_t len = relay_address(a, getpid());
  if (bind(fd, reinterpret_cast<sockaddr*>(&a), len) || listen(fd, 16)) {
    int saved = errno; close(fd); errno = saved; return false;
  }
  int keep = fcntl(fd, F_DUPFD_CLOEXEC, 2000);
  int saved = errno; close(fd); errno = saved;
  if (keep < 0) return false;
  pthread_t thread;
  int rc = create_host_thread(&thread, nullptr, relay_main,
                              reinterpret_cast<void*>(static_cast<intptr_t>(keep)));
  if (rc) { close(keep); errno = rc; return false; }
  pthread_detach(thread);
  relay_listener = keep;
  return true;
}

int request_relay(const Fileport& fp, uint32_t index, uint32_t name) {
  int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (fd < 0) return -1;
  sockaddr_un a{};
  socklen_t len = relay_address(a, fp.host_pid);
  int out = -1;
  if (!connect(fd, reinterpret_cast<sockaddr*>(&a), len)) {
    ucred peer{};
    if (relay_peer(fd, peer) && peer.pid == fp.host_pid &&
        fcntl(fd, F_SETFL, 0) == 0) {
      relay_timeouts(fd);
      RelayRequest req{index, name};
      if (send(fd, &req, sizeof req, MSG_NOSIGNAL) == sizeof req)
        out = relay_receive(fd);
    } else errno = EACCES;
  }
  int saved = errno; close(fd); errno = saved;
  return out;
}

''' + anchor + '''
  if (!vm::range_in_guest(name_out, 4)) return Sys::fail(d::EFAULT_);''')
    edit(root, "kernel/bsd_misc.cpp",
         '''    idx = t->n++ % 4096;
    t->f[idx] = {static_cast<int32_t>(getpid()), keep};''',
         '''    if (t->n >= 4096) { close(keep); return Sys::fail(d::ENOMEM_); }
    int type = 0;
    socklen_t len = sizeof type;
    bool relay = proc::self_pid() == 1 &&
                 getsockopt(keep, SOL_SOCKET, SO_TYPE, &type, &len) == 0;
    if (relay && !start_relay()) {
      int saved = errno; close(keep); return Sys::fail(d::err(saved));
    }
    idx = t->n++;
    t->f[idx] = {static_cast<int32_t>(getpid()), keep, relay ? 1u : 0u};''')
    edit(root, "kernel/bsd_misc.cpp", "    fp = t->f[idx % 4096];",
         "    if (idx >= t->n || idx >= 4096) return Sys::fail(d::EINVAL_);\n    fp = t->f[idx];")
    edit(root, "kernel/bsd_misc.cpp",
         '''  } else {
    int pfd = static_cast<int>(syscall(SYS_pidfd_open, fp.host_pid, 0));''',
         '''  } else if (fp.relay) {
    fd = request_relay(fp, static_cast<uint32_t>(idx), name);
    if (fd >= 0) ILOG(kLoad, "fileport: explicit SCM_RIGHTS transfer from pid %d", fp.host_pid);
  } else {
    int pfd = static_cast<int>(syscall(SYS_pidfd_open, fp.host_pid, 0));''')
    edit(root, "kernel/bsd_misc.cpp",
         '''      fd = static_cast<int>(syscall(SYS_pidfd_getfd, pfd, fp.fd, 0));
      close(pfd);''',
         '''      fd = static_cast<int>(syscall(SYS_pidfd_getfd, pfd, fp.fd, 0));
      int saved = errno;
      close(pfd);
      errno = saved;
      if (fd < 0) ILOG(kMissing, "fileport pidfd_getfd: %s", strerror(saved));''')


if __name__ == "__main__":
    apply(Path(sys.argv[1]))
