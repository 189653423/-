// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
namespace idroid::iosurface {
// This path is only for linear, single-plane RGBA/A008 with nonzero
// requested allocation. A cropped view may omit trailing row padding.
// All visible bytes must fit the supplied allocation. The backing store
// is expanded to cover whole strides, including the final padding.
static inline bool camera_linear_layout(uint64_t width,uint64_t height,uint64_t bpe,
                                        uint64_t& stride,uint64_t& size) {
  constexpr uint64_t limit=1ull<<31;
  if(!width||!height||!bpe||!size||size>limit||width>limit/bpe)return false;
  uint64_t row=width*bpe;
  if(!stride) {
    stride=(row+63)&~uint64_t(63);
    // Without an explicit pitch, keep the old alignment whenever the
    // requested size contains every visible pixel at that alignment.
    if(height>1 && (size<row || (height-1)>(size-row)/stride)) {
      // Only accept an exactly representable last-row span, rather
      // than guessing an arbitrary row stride from the allocation.
      if(size<row || (size-row)%(height-1))return false;
      stride=(size-row)/(height-1);
    }
  }
  if(stride<row||stride%bpe||stride>limit||size<row||
     (height-1)>(size-row)/stride||height>limit/stride)return false;
  uint64_t padded=stride*height;
  if(size<padded)size=padded;
  return true;
}
}
