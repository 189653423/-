// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <utility>
#include <vector>

namespace idroid_graphics {
// External synchronization: GPU host owns the present and surface mutexes.
// A successful control reply alone is not a copy completion.
enum class FrameState { pending, copied, refused };
inline bool frame_finished(FrameState s) { return s != FrameState::pending; }
inline bool copy_finished(FrameState& s) {
  if (s != FrameState::pending) return false;
  s = FrameState::copied;
  return true;
}
inline bool copy_refused(FrameState& s) {
  if (s != FrameState::pending) return false;
  s = FrameState::refused;
  return true;
}
// Answers may arrive after a newer present has already been answered.
// A stale result must not poison the current refusal cache.
struct PresentRefusal {
  uint64_t answered = 0;
  uint32_t surface = 0;
  void answer(uint64_t seq, uint32_t id, bool accepted) {
    if (seq <= answered) return;
    answered = seq;
    surface = accepted ? 0 : id;
  }
  bool refused(uint32_t id) const { return id != 0 && id == surface; }
};

// Queue completion watermarks are monotonic: only the highest outstanding
// sequence per queue is needed. A snapshot must never retire a newer write.
using SurfaceWrites = std::vector<std::pair<uint64_t,uint64_t>>;
inline void note_write(SurfaceWrites& writes, uint64_t queue, uint64_t seq) {
  for (auto& w : writes) if (w.first == queue) {
    w.second = std::max(w.second, seq);
    return;
  }
  writes.emplace_back(queue, seq);
}
inline void retire_write(SurfaceWrites& writes, uint64_t queue, uint64_t through) {
  writes.erase(std::remove_if(writes.begin(), writes.end(), [&](const auto& w) {
    return w.first == queue && w.second <= through;
  }), writes.end());
}
inline void retire_snapshot(SurfaceWrites& writes, const SurfaceWrites& snapshot) {
  for (const auto& w : snapshot) retire_write(writes, w.first, w.second);
}
} // namespace idroid_graphics
