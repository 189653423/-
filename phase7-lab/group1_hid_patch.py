#!/usr/bin/env python3
"""Preserve original HID payload/notification ABI; repair queue publication."""
from pathlib import Path
import sys

BEFORE = "void hid_enqueue(HidService& d, const void* data, uint32_t size) {\n  if (!d.queue || !d.notify_port) return;\n  uint32_t head = __atomic_load_n(&d.queue[1], __ATOMIC_ACQUIRE);\n  uint32_t tail = __atomic_load_n(&d.queue[2], __ATOMIC_ACQUIRE);\n  uint8_t* entries = reinterpret_cast<uint8_t*>(d.queue + 3);\n  uint32_t entry = size + 4, new_tail;\n  if (tail >= head) {\n    if (tail + entry <= kHidQueueSize) {\n      memcpy(entries + tail, &size, 4);\n      memcpy(entries + tail + 4, data, size);\n      new_tail = tail + entry;\n    } else if (head > entry) {  // wraps: the size at the old tail tells the reader so\n      memcpy(entries, &size, 4);\n      if (kHidQueueSize - tail >= 4) memcpy(entries + tail, &size, 4);\n      memcpy(entries + 4, data, size);\n      new_tail = entry;\n    } else {\n      return;  // full: the event is lost\n    }\n  } else if (head - tail > entry) {\n    memcpy(entries + tail, &size, 4);\n    memcpy(entries + tail + 4, data, size);\n    new_tail = tail + entry;\n  } else {\n    return;\n  }\n  __atomic_store_n(&d.queue[2], new_tail, __ATOMIC_RELEASE);\n  if (tail == __atomic_load_n(&d.queue[1], __ATOMIC_ACQUIRE)) {\n    // Data available: an empty message to the notification port.\n    uint32_t msg[6] = {20 /*MAKE_SEND*/, 24, d.notify_port, 0, 0, 0};\n    ipc::kernel_send(d.notify_port, 20, reinterpret_cast<const uint8_t*>(msg), sizeof msg);\n  }\n}\n"
AFTER = """void hid_enqueue(HidService& d, const void* data, uint32_t size) {
  if (!d.queue || !d.notify_port) return;
  const auto result = hid_queue::enqueue(d.queue, kHidQueueSize, data, size);
  if (result == hid_queue::Result::Notify) {
    // Original notification port and message ABI.
    uint32_t msg[6] = {20 /*MAKE_SEND*/, 24, d.notify_port, 0, 0, 0};
    ipc::kernel_send(d.notify_port, 20, reinterpret_cast<const uint8_t*>(msg), sizeof msg);
  }
}

"""
def apply(root):
    path = root / "kernel/iokit.cpp"
    source = path.read_text()
    include = '#include "ipc.h"'
    if source.count(BEFORE) != 1 or source.count(include) != 1:
        raise ValueError("unexpected pinned HID source")
    header = Path(__file__).with_name("hid_queue.h").read_bytes()
    source = source.replace(BEFORE, AFTER, 1).replace(include, include+'\n#include "hid_queue.h"', 1)
    # Validate all inputs before changing materialized source.
    (root / "kernel/hid_queue.h").write_bytes(header)
    path.write_text(source)

if __name__ == "__main__":
    apply(Path(sys.argv[1]))
