// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <atomic>
#include <cerrno>
#include <climits>
#include <cstdint>
#include <linux/futex.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

namespace idroid {
// Remote slots live in a shared memfd, so do not use FUTEX_PRIVATE_FLAG.
// The owner must use publish_remote_state on every exit from busy (2).
// The waiter bit keeps the common uncontended completion free of wake syscalls.
// No allocation or libc mutex in the guest fault handler.
inline constexpr uint32_t kRemoteWaiters = 4;
inline uint32_t remote_state(const std::atomic<uint32_t>& state) {
  return state.load(std::memory_order_acquire) & ~kRemoteWaiters;
}
inline bool claim_remote_busy(std::atomic<uint32_t>& state, uint32_t& expected) {
  if (state.compare_exchange_strong(expected, 2, std::memory_order_acq_rel)) return true;
  expected &= ~kRemoteWaiters;
  return false;
}
inline bool wait_remote_busy(std::atomic<uint32_t>& state, int64_t timeout_ns) {
  if (remote_state(state) != 2) return true;
  if (timeout_ns <= 0) return false;
  const int saved = errno;
  timespec now{};
  if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) { errno = saved; return false; }
  const int64_t begin = int64_t(now.tv_sec) * 1000000000 + now.tv_nsec;
  // Called with a small, finite timeout. Avoid extending the budget on EINTR.
  while (remote_state(state) == 2) {
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) break;
    int64_t left = timeout_ns - (int64_t(now.tv_sec) * 1000000000 + now.tv_nsec - begin);
    if (left <= 0) break;
    uint32_t busy = 2;
    if (!state.compare_exchange_strong(busy, 2 | kRemoteWaiters, std::memory_order_acq_rel) &&
        busy != (2 | kRemoteWaiters)) continue;
    timespec rel{static_cast<time_t>(left / 1000000000), static_cast<long>(left % 1000000000)};
    long r = syscall(SYS_futex, &state, FUTEX_WAIT, 2 | kRemoteWaiters, &rel, nullptr, 0);
    if (r < 0 && errno != EAGAIN && errno != EINTR) break;
  }
  errno = saved;
  return remote_state(state) != 2;
}
inline void publish_remote_state(std::atomic<uint32_t>& state, uint32_t next) {
  if (!(state.exchange(next, std::memory_order_release) & kRemoteWaiters)) return;
  int saved = errno;
  syscall(SYS_futex, &state, FUTEX_WAKE, INT_MAX, nullptr, nullptr, 0);
  errno = saved;
}
} // namespace idroid
