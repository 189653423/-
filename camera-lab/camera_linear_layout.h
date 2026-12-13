// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
namespace idroid::iosurface {
// Last resort for known linear element sizes: infer a pitch only when
// the supplied span ends exactly after the final row's visible pixels.
// Never replace an explicitly supplied pitch or normal aligned layout.
static inline bool infer_camera_linear_stride(uint64_t width,uint64_t height,
        uint64_t bpe,uint64_t size,uint64_t& stride) {
    constexpr uint64_t limit=1ull<<31;
    if(stride||!width||height<2||!bpe||!size||size>limit||width>limit/bpe)return false;
    const uint64_t row=width*bpe;
    if(size<row||(size-row)%(height-1))return false;
    const uint64_t pitch=(size-row)/(height-1);
    if(pitch<row||pitch%bpe||pitch>limit||height>limit/pitch)return false;
    stride=pitch;
    return true;
}
}
