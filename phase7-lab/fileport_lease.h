// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <array>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <mutex>
#include <fcntl.h>
#include <unistd.h>

namespace idroid::security {
// Trusted-host broker primitive. Never expose these operations or token
// numbers directly to a guest. Mach right authorization must occur outside
// this class. All retained descriptors must live in a host-only fd table.
// No fork sharing; no IPC transport, guest integration or credential access.
template <std::size_t Capacity = 4096>
class FileportLeaseTable {
  static_assert(Capacity > 0 && Capacity <= 4096, "bounded lease capacity");
  static constexpr uint64_t kMaxGeneration = (uint64_t{1} << 52) - 1;
  struct Entry { int fd = -1; uint32_t refs = 0; uint64_t generation = 0; };
  std::array<Entry, Capacity> entries_{};
  std::size_t cursor_ = 0;
  std::mutex lock_;

  Entry* lookup(uint64_t token) {
    std::size_t slot = static_cast<std::size_t>(token & 4095);
    uint64_t generation = token >> 12;
    if (!generation || slot >= Capacity) return nullptr;
    Entry& e = entries_[slot];
    return e.fd >= 0 && e.refs && e.generation == generation ? &e : nullptr;
  }

 public:
  FileportLeaseTable() = default;
  FileportLeaseTable(const FileportLeaseTable&) = delete;
  FileportLeaseTable& operator=(const FileportLeaseTable&) = delete;
  // Destruction requires all users to have joined, like any mutex owner.
  ~FileportLeaseTable() {
    for (auto& e : entries_) if (e.fd >= 0) ::close(e.fd);
  }

  // fd must remain valid and controlled by the trusted caller until return.
  // A true duplicate preserves the open file description, access and offset.
  uint64_t create(int fd) {
    std::lock_guard<std::mutex> h(lock_);
    for (std::size_t n = 0; n < Capacity; ++n) {
      std::size_t i = (cursor_ + n) % Capacity;
      Entry& e = entries_[i];
      if (e.fd >= 0 || e.generation == kMaxGeneration) continue;
      int keep = ::fcntl(fd, F_DUPFD_CLOEXEC, 0);
      if (keep < 0) return 0;
      e.fd = keep;
      e.refs = 1;
      ++e.generation;
      cursor_ = (i + 1) % Capacity;
      return (e.generation << 12) | i;
    }
    errno = ENOSPC;
    return 0;
  }

  bool retain(uint64_t token) {
    std::lock_guard<std::mutex> h(lock_);
    Entry* e = lookup(token);
    if (!e) { errno = EBADF; return false; }
    if (e->refs == std::numeric_limits<uint32_t>::max()) {
      errno = EOVERFLOW;
      return false;
    }
    ++e->refs;
    return true;
  }

  // The returned fd belongs to the caller. It survives later release of
  // the token and is never closed by the table. No /proc reopen fallback.
  int duplicate(uint64_t token) {
    std::lock_guard<std::mutex> h(lock_);
    Entry* e = lookup(token);
    if (!e) { errno = EBADF; return -1; }
    return ::fcntl(e->fd, F_DUPFD_CLOEXEC, 0);
  }

  bool release(uint64_t token) {
    std::lock_guard<std::mutex> h(lock_);
    Entry* e = lookup(token);
    if (!e) { errno = EBADF; return false; }
    if (--e->refs == 0) {
      int fd = e->fd;
      e->fd = -1;
      // Linux releases the descriptor even on EINTR; never retry close
      // on its integer value. The generation stays, so stale tokens fail.
      (void)::close(fd);
    }
    return true;
  }
};
}  // namespace idroid::security
