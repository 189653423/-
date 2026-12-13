// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
namespace idroid::iokit {
inline bool motion_timestamp_current(uint64_t sample, uint64_t now) {
    // Zero is the documented legacy "arrival time" convention.
    return sample == 0 || (sample <= now && now - sample < 250000000ULL);
}
}
