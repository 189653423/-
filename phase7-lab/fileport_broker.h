// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "fileport_lease.h"
#include <cstring>
#include <sys/socket.h>

namespace idroid::security {
// Private SOCK_SEQPACKET channel between a trusted controller and a separate
// descriptor-owning process. Neither endpoint, nor lease tokens, may enter a
// guest fd table. The controller must authorize Mach rights before calling.
// One broker instance per channel; tokens are not valid across restarts.
namespace broker_wire {
enum : uint32_t { Create = 1, Retain, Duplicate, Release };
struct Packet { uint64_t token; uint32_t op; uint32_t error; };
static_assert(sizeof(Packet) == 16, "wire size");
struct Received {
  Packet packet{};
  int fd = -1;
  unsigned count = 0;
  ~Received() { if (fd >= 0) ::close(fd); }
  Received() = default;
  Received(const Received&) = delete;
  Received& operator=(const Received&) = delete;
  int take() { int out = fd; fd = -1; return out; }
};
inline bool send_packet(int sock, Packet packet, int fd = -1) {
  iovec io{&packet, sizeof packet};
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
  msghdr m{};
  m.msg_iov = &io; m.msg_iovlen = 1;
  if (fd >= 0) {
    m.msg_control = control; m.msg_controllen = sizeof control;
    auto* c = CMSG_FIRSTHDR(&m);
    c->cmsg_level = SOL_SOCKET; c->cmsg_type = SCM_RIGHTS;
    c->cmsg_len = CMSG_LEN(sizeof fd);
    std::memcpy(CMSG_DATA(c), &fd, sizeof fd);
  }
  ssize_t n;
  do { n = ::sendmsg(sock, &m, MSG_NOSIGNAL); } while (n < 0 && errno == EINTR);
  if (n == sizeof packet) return true;
  if (n >= 0) errno = EPROTO;
  return false;
}
// Returns false on EOF, malformed frames or socket failure. Every received
// descriptor is closed on rejection, including surplus SCM_RIGHTS entries.
inline bool receive_packet(int sock, Received& r) {
  iovec io{&r.packet, sizeof r.packet};
  alignas(cmsghdr) char control[CMSG_SPACE(8 * sizeof(int))]{};
  msghdr m{};
  m.msg_iov = &io; m.msg_iovlen = 1;
  m.msg_control = control; m.msg_controllen = sizeof control;
  ssize_t n;
  do { n = ::recvmsg(sock, &m, MSG_CMSG_CLOEXEC); } while (n < 0 && errno == EINTR);
  if (n < 0) return false;
  bool valid = true;
  for (auto* c = CMSG_FIRSTHDR(&m); c; c = CMSG_NXTHDR(&m, c)) {
    if (c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS ||
        c->cmsg_len < CMSG_LEN(0)) { valid = false; continue; }
    size_t bytes = c->cmsg_len - CMSG_LEN(0);
    if (bytes % sizeof(int)) valid = false;
    for (size_t i = 0; i < bytes / sizeof(int); ++i) {
      int fd;
      std::memcpy(&fd, CMSG_DATA(c) + i * sizeof fd, sizeof fd);
      if (r.count++ == 0) r.fd = fd;
      else ::close(fd);
    }
  }
  if (valid && n == sizeof r.packet && r.count <= 1 &&
      !(m.msg_flags & (MSG_TRUNC | MSG_CTRUNC))) return true;
  errno = n == 0 && !r.count ? ECONNRESET : EPROTO;
  return false;
}
} // namespace broker_wire

// Run in a dedicated process with a clean fd table. Ownership of the channel
// remains with the launcher. Disconnect releases all remaining leases.
template <std::size_t Capacity = 4096>
void serve_fileport_broker(int channel) {
  using namespace broker_wire;
  FileportLeaseTable<Capacity> leases;
  for (;;) {
    Received in;
    if (!receive_packet(channel, in)) break;
    auto p = in.packet;
    if (p.error || p.op < Create || p.op > Release ||
        (p.op == Create ? (p.token != 0 || in.count != 1) : (!p.token || in.count))) break;
    Packet out{p.token, p.op, 0};
    int fd = -1;
    switch (p.op) {
      case Create: out.token = leases.create(in.fd); if (!out.token) out.error = errno; break;
      case Retain: if (!leases.retain(p.token)) out.error = errno; break;
      case Duplicate: fd = leases.duplicate(p.token); if (fd < 0) out.error = errno; break;
      case Release: if (!leases.release(p.token)) out.error = errno; break;
    }
    bool sent = send_packet(channel, out, fd);
    if (fd >= 0) ::close(fd);
    if (!sent) break;
  }
  // A failed exchange invalidates the entire connection and its token space.
  ::shutdown(channel, SHUT_RDWR);
}

class FileportBrokerClient {
  int channel_;
  std::mutex lock_;
  bool exchange(uint32_t op, uint64_t token, int fd, broker_wire::Received& out) {
    using namespace broker_wire;
    std::lock_guard<std::mutex> h(lock_);
    if (channel_ < 0) { errno = ENOTCONN; return false; }
    if (!send_packet(channel_, {token, op, 0}, fd) || !receive_packet(channel_, out) ||
        out.packet.op != op || out.packet.error > 4095 ||
        (op == Create ? (out.packet.error ? out.packet.token != 0 : out.packet.token == 0)
                      : out.packet.token != token) ||
        out.count != (op == Duplicate && !out.packet.error ? 1u : 0u)) {
      ::shutdown(channel_, SHUT_RDWR);
      ::close(channel_); channel_ = -1; errno = EPROTO; return false;
    }
    if (out.packet.error) { errno = static_cast<int>(out.packet.error); return false; }
    return true;
  }
 public:
  explicit FileportBrokerClient(int channel) : channel_(channel) {}
  ~FileportBrokerClient() { if (channel_ >= 0) { ::shutdown(channel_, SHUT_RDWR); ::close(channel_); } }
  FileportBrokerClient(const FileportBrokerClient&) = delete;
  FileportBrokerClient& operator=(const FileportBrokerClient&) = delete;
  uint64_t create(int fd) {
    if (fd < 0) { errno = EBADF; return 0; }
    broker_wire::Received r;
    return exchange(broker_wire::Create, 0, fd, r) ? r.packet.token : 0;
  }
  bool retain(uint64_t token) {
    if (!token) { errno = EBADF; return false; }
    broker_wire::Received r;
    return exchange(broker_wire::Retain, token, -1, r);
  }
  int duplicate(uint64_t token) {
    if (!token) { errno = EBADF; return -1; }
    broker_wire::Received r;
    return exchange(broker_wire::Duplicate, token, -1, r) ? r.take() : -1;
  }
  bool release(uint64_t token) {
    if (!token) { errno = EBADF; return false; }
    broker_wire::Received r;
    return exchange(broker_wire::Release, token, -1, r);
  }
};
} // namespace idroid::security
