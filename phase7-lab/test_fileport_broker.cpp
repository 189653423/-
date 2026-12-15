// SPDX-License-Identifier: GPL-3.0-or-later
#include "fileport_broker.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <poll.h>
#include <sys/wait.h>
#include <thread>
#include <vector>
using namespace idroid::security;
static pid_t start(int& channel) {
  int pair[2]; assert(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair) == 0);
  pid_t pid = fork(); assert(pid >= 0);
  if (pid == 0) {
    close(pair[0]);
    // Created before any tested resource: no inherited tested descriptors.
    serve_fileport_broker<32>(pair[1]);
    close(pair[1]); _exit(0);
  }
  close(pair[1]); channel = pair[0]; return pid;
}
static void join(pid_t pid) {
  int status; assert(waitpid(pid, &status, 0) == pid && WIFEXITED(status) && WEXITSTATUS(status) == 0);
}
static void no_eof(int fd) {
  pollfd p{fd, POLLIN, 0}; assert(poll(&p, 1, 0) == 0);
}
static void eof(int fd) {
  pollfd p{fd, POLLIN, 0}; assert(poll(&p, 1, 1000) == 1);
  char c; assert(read(fd, &c, 1) == 0);
}
int main() {
  int channel; pid_t pid = start(channel);
  int pending[2];
  {
    FileportBrokerClient broker(channel);
    uint64_t old = 0;
    for (int i = 0; i < 8192; ++i) {
      int p[2]; assert(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, p) == 0);
      auto t = broker.create(p[0]); assert(t && t != old); close(p[0]);
      if (old) { assert(broker.duplicate(old) == -1 && errno == EBADF); }
      assert(broker.retain(t)); assert(broker.release(t)); no_eof(p[1]);
      int d = broker.duplicate(t); assert(d >= 0 && (fcntl(d, F_GETFD) & FD_CLOEXEC));
      assert(broker.release(t)); no_eof(p[1]);
      assert(write(d, "x", 1) == 1); char c; assert(read(p[1], &c, 1) == 1 && c == 'x');
      close(d); eof(p[1]); close(p[1]); old = t;
    }
    char path[] = "/tmp/idroid-broker-XXXXXX";
    int w = mkstemp(path); assert(w >= 0 && write(w, "abc", 3) == 3); close(w);
    int r = open(path, O_RDONLY | O_CLOEXEC); assert(r >= 0); unlink(path);
    auto t = broker.create(r); assert(t); close(r);
    int a = broker.duplicate(t), b = broker.duplicate(t); assert(a >= 0 && b >= 0);
    char c; assert(read(a, &c, 1) == 1 && c == 'a'); assert(read(b, &c, 1) == 1 && c == 'b');
    assert(write(a, "z", 1) == -1 && errno == EBADF); close(a); close(b);
    std::vector<std::thread> threads;
    for (int i = 0; i < 8; ++i) threads.emplace_back([&] {
      for (int j = 0; j < 128; ++j) { int d = broker.duplicate(t); assert(d >= 0); close(d); }
    });
    for (auto& th : threads) th.join();
    assert(broker.release(t));
    assert(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, pending) == 0);
    for (int i = 0; i < 32; ++i) assert(broker.create(pending[0]));
    assert(!broker.create(pending[0]) && errno == ENOSPC); close(pending[0]); no_eof(pending[1]);
  }
  join(pid); eof(pending[1]); close(pending[1]);
  puts("PASS separate process: 8192 generations, 1024 concurrent acquisitions, true OFD, capacity and disconnect cleanup");
  pid = start(channel);
  int p[2]; assert(socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, p) == 0);
  assert(broker_wire::send_packet(channel, {0, broker_wire::Create, 0}, p[0]));
  broker_wire::Received reply; assert(broker_wire::receive_packet(channel, reply) && reply.packet.token);
  close(p[0]); no_eof(p[1]);
  // Release must not carry a descriptor. Invalid framing tears down the whole
  // private session, rather than processing a potentially ambiguous command.
  assert(broker_wire::send_packet(channel, {reply.packet.token, broker_wire::Release, 0}, p[1]));
  broker_wire::Received bad; assert(!broker_wire::receive_packet(channel, bad));
  close(channel); join(pid); eof(p[1]); close(p[1]);
  puts("PASS malformed SCM_RIGHTS command rejects and cleans entire session");
}
