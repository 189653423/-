// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/motion_timestamp.h"
#include <cassert>
#include <cstdio>
#include <cstdint>
int main() {
 using idroid::iokit::motion_timestamp_current;
 const uint64_t now=10000000000ULL;
 assert(motion_timestamp_current(0,now));
 assert(motion_timestamp_current(now,now));
 assert(!motion_timestamp_current(now+1,now));
 assert(!motion_timestamp_current(now-250000000,now));
 assert(motion_timestamp_current(now-249999999,now));
 for(uint64_t i=0;i<100000;++i) {
   uint64_t age=i*5000;
   assert(motion_timestamp_current(now-age,now)==(age<250000000));
 }
 std::puts("PASS: 100005 timestamp freshness checks; legacy zero retained");
}
