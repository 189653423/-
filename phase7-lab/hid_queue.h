#pragma once
#include <cstdint>
#include <cstring>

namespace idroid::hid_queue {
enum class Result { FullOrInvalid, Published, Notify };
// One producer (serialized by the existing HID lock), one consumer.
// Matches IODataQueue's inclusive-end index and wrap marker convention.
inline Result enqueue(uint32_t* queue, uint32_t capacity, const void* data, uint32_t size) {
  if (!queue || !data || !size || capacity < 4 || size > capacity - 4)
    return Result::FullOrInvalid;
  const uint32_t tail = __atomic_load_n(&queue[2], __ATOMIC_RELAXED);
  uint32_t head = __atomic_load_n(&queue[1], __ATOMIC_ACQUIRE);
  if (head > capacity || tail > capacity) return Result::FullOrInvalid;
  auto* bytes = reinterpret_cast<uint8_t*>(queue + 3);
  const uint32_t entry = size + 4;
  uint32_t offset = tail;
  if (tail >= head) {
    if (entry > capacity - tail) {
      if (head <= entry) return Result::FullOrInvalid;
      if (capacity - tail >= 4) std::memcpy(bytes + tail, &size, 4);
      offset = 0;
    }
  } else if (head - tail <= entry) {
    return Result::FullOrInvalid;
  }
  std::memcpy(bytes + offset, &size, 4);
  std::memcpy(bytes + offset + 4, data, size);
  __atomic_store_n(&queue[2], offset + entry, __ATOMIC_RELEASE);
  // Pair with the consumer's empty-queue barrier. A release followed by
  // an acquire on a different word is not a StoreLoad fence on ARM64.
  // If initially empty, notify even if the consumer has already advanced.
  if (tail != head) {
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    head = __atomic_load_n(&queue[1], __ATOMIC_RELAXED);
  }
  return tail == head ? Result::Notify : Result::Published;
}
}
