// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <cstring>

namespace idroid::trap {

// One directory enumeration only. The caller owns parent_path for the
// whole enumeration. Only a successful lookup of that exact path is reused.
// A failed or other-parent lookup is always retried. No shared or persistent
// state, no allocation, no cache surviving a syscall.
class BulkParentLookup {
 public:
  explicit BulkParentLookup(const char* parent_path) : parent_path_(parent_path) {}
  template <typename Lookup>
  bool get(const char* path, uint64_t& inode, Lookup lookup) {
    if (std::strcmp(path, parent_path_) != 0) return lookup(inode);
    if (!valid_) {
      if (!lookup(inode_)) return false;
      valid_ = true;
    }
    inode = inode_;
    return true;
  }
 private:
  const char* parent_path_;
  uint64_t inode_ = 0;
  bool valid_ = false;
};

}  // namespace idroid::trap
