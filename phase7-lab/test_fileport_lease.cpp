// SPDX-License-Identifier: GPL-3.0-or-later
#include "fileport_lease.h"
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dirent.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <thread>
#include <vector>

using idroid::security::FileportLeaseTable;

static void require(bool ok, const char* message) {
  if (!ok) { std::fprintf(stderr, "FAIL: %s (errno=%d)\n", message, errno); std::exit(1); }
}
static int fd_count() {
  DIR* d = opendir("/proc/self/fd");
  require(d != nullptr, "enumerate own descriptors");
  int count = 0;
  while (dirent* e = readdir(d)) if (std::strcmp(e->d_name, ".") && std::strcmp(e->d_name, "..")) ++count;
  closedir(d);
  return count;
}
static bool byte_read(int fd, char expected) {
  pollfd p{fd, POLLIN, 0};
  char got = 0;
  return poll(&p, 1, 2000) == 1 && read(fd, &got, 1) == 1 && got == expected;
}

static void lifetime() {
  FileportLeaseTable<1> table;
  int p[2];
  require(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, p) == 0, "socketpair");
  uint64_t token = table.create(p[0]);
  require(token && table.retain(token), "create and retain");
  close(p[0]);
  int acquired = table.duplicate(token);
  require(acquired >= 0 && (fcntl(acquired, F_GETFD) & FD_CLOEXEC), "actual duplicate");
  require(table.release(token), "partial release");
  int still = table.duplicate(token);
  require(still >= 0, "partial reference retains descriptor");
  close(still);
  require(table.release(token), "last reference releases");
  require(table.duplicate(token) < 0 && errno == EBADF, "revoked token");
  require(!table.release(token) && !table.retain(token), "revoked reference changes rejected");
  require(write(acquired, "A", 1) == 1 && byte_read(p[1], 'A'), "acquired descriptor remains live");
  close(acquired);
  pollfd wait{p[1], POLLIN, 0};
  char ignored = 0;
  require(poll(&wait, 1, 2000) == 1 && read(p[1], &ignored, 1) == 0, "peer EOF proves retained socket closed");
  close(p[1]);
  std::puts("PASS: actual socket lifetime, partial/final release and acquired descriptor survival");
}
static void reuse() {
  FileportLeaseTable<64> table;
  int base = fd_count();
  int source = open("/dev/null", O_RDONLY | O_CLOEXEC);
  require(source >= 0, "own source");
  std::vector<uint64_t> old;
  for (int i = 0; i < 8192; ++i) {
    uint64_t token = table.create(source);
    require(token != 0, "bounded slot reuse");
    if (i >= 64) require(table.duplicate(old[static_cast<std::size_t>(i - 64)]) < 0, "stale generation cannot name reused slot");
    old.push_back(token);
    require(table.release(token), "reclaim slot");
    if (i % 512 == 0) require(fd_count() == base + 1, "no retained fd growth");
  }
  std::array<uint64_t, 64> full{};
  for (auto& token : full) { token = table.create(source); require(token != 0, "fill bounded table"); }
  require(table.create(source) == 0 && errno == ENOSPC, "capacity fail closed");
  for (auto token : full) require(table.release(token), "drain capacity");
  require(table.create(-1) == 0 && errno == EBADF, "invalid source");
  close(source);
  require(fd_count() == base, "no leaked descriptors after capacity test");
  std::puts("PASS: 8192 slot generations, stale tokens, capacity exhaustion, no descriptor growth");
}
static void access_mode() {
  FileportLeaseTable<4> table;
  char path[] = "/tmp/idroid-lease-XXXXXX";
  int create = mkstemp(path);
  require(create >= 0, "temporary synthetic file");
  require(write(create, "ABC", 3) == 3, "write fixture");
  close(create);
  int source = open(path, O_RDONLY | O_CLOEXEC);
  unlink(path);
  require(source >= 0, "read-only original");
  auto token = table.create(source);
  int a = table.duplicate(token), b = table.duplicate(token);
  require(a >= 0 && b >= 0, "read-only duplicates");
  require((fcntl(a, F_GETFL) & O_ACCMODE) == O_RDONLY, "original access mode retained");
  require(write(a, "X", 1) < 0 && errno == EBADF, "write not granted by transfer");
  require(byte_read(source, 'A') && byte_read(a, 'B') && byte_read(b, 'C'), "shared original file offset");
  require(table.release(token), "release file");
  close(source); close(a); close(b);
  std::puts("PASS: original access mode and open-file-description offset preserved");
}
static void concurrent() {
  FileportLeaseTable<1> table;
  int source = open("/dev/null", O_RDONLY | O_CLOEXEC);
  require(source >= 0, "concurrent source");
  auto token = table.create(source);
  require(token != 0, "concurrent create");
  close(source);
  std::atomic<bool> go{false};
  std::atomic<unsigned> done{0};
  std::vector<std::thread> threads;
  for (int i = 0; i < 4; ++i) {
    require(table.retain(token), "worker reference");
    threads.emplace_back([&]{
      while (!go.load(std::memory_order_acquire)) std::this_thread::yield();
      for (int j = 0; j < 256; ++j) {
        int fd = table.duplicate(token);
        require(fd >= 0, "worker duplicate");
        close(fd);
        done.fetch_add(1, std::memory_order_relaxed);
      }
      require(table.release(token), "worker release");
    });
  }
  require(table.release(token), "owner release before workers");
  go.store(true, std::memory_order_release);
  for (auto& t : threads) t.join();
  require(done.load() == 1024 && table.duplicate(token) < 0, "final worker reference reclaimed");
  std::puts("PASS: 1024 concurrent descriptor acquisitions and final reference release");
}
static bool send_fd(int channel, int fd) {
  char tag = 'F';
  iovec io{&tag, 1};
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
  msghdr m{}; m.msg_iov = &io; m.msg_iovlen = 1;
  m.msg_control = control; m.msg_controllen = sizeof control;
  cmsghdr* h = CMSG_FIRSTHDR(&m);
  h->cmsg_level = SOL_SOCKET; h->cmsg_type = SCM_RIGHTS; h->cmsg_len = CMSG_LEN(sizeof(int));
  std::memcpy(CMSG_DATA(h), &fd, sizeof fd);
  return sendmsg(channel, &m, MSG_NOSIGNAL) == 1;
}
static int recv_fd(int channel) {
  char tag = 0;
  iovec io{&tag, 1};
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
  msghdr m{}; m.msg_iov = &io; m.msg_iovlen = 1;
  m.msg_control = control; m.msg_controllen = sizeof control;
  if (recvmsg(channel, &m, MSG_CMSG_CLOEXEC) != 1 || tag != 'F' ||
      (m.msg_flags & (MSG_TRUNC | MSG_CTRUNC))) return -1;
  cmsghdr* h = CMSG_FIRSTHDR(&m);
  if (!h || h->cmsg_level != SOL_SOCKET || h->cmsg_type != SCM_RIGHTS ||
      h->cmsg_len != CMSG_LEN(sizeof(int))) return -1;
  int fd;
  std::memcpy(&fd, CMSG_DATA(h), sizeof fd);
  return fd;
}
static void cross_process() {
  int control[2];
  require(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, control) == 0, "control socket");
  pid_t child = fork(); // Before the lease table and exported socket exist.
  require(child >= 0, "fork receiver");
  if (child == 0) {
    close(control[0]);
    int fd = recv_fd(control[1]);
    if (fd < 0 || !byte_read(fd, 'Q') || write(fd, "R", 1) != 1) _exit(1);
    close(fd); close(control[1]); _exit(0);
  }
  close(control[1]);
  FileportLeaseTable<1> table;
  int p[2];
  require(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, p) == 0, "new exported socket");
  uint64_t token = table.create(p[0]);
  close(p[0]);
  int copy = table.duplicate(token);
  require(copy >= 0 && send_fd(control[0], copy), "send one actual fd");
  close(copy); close(control[0]);
  require(table.release(token), "release broker reference before receiver exchange");
  require(write(p[1], "Q", 1) == 1 && byte_read(p[1], 'R'), "cross-process payload after release");
  close(p[1]);
  int status = 0;
  require(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0, "receiver success");
  std::puts("PASS: actual SCM_RIGHTS transfer survives broker final release");
}
int main() {
  int baseline = fd_count();
  lifetime(); reuse(); access_mode(); concurrent(); cross_process();
  require(fd_count() == baseline, "all test descriptors reclaimed");
  std::puts("PASS: trusted-host lease primitive only; not integrated guest FD isolation");
}
