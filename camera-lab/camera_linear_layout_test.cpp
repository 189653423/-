// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/camera_linear_layout.h"
#include <cassert>
#include <cstdio>
#include <limits>
using idroid::iosurface::camera_linear_layout;
static void check(uint64_t w,uint64_t h,uint64_t b,uint64_t pitch,uint64_t size,
                  uint64_t expectedPitch,uint64_t expectedSize) {
  assert(camera_linear_layout(w,h,b,pitch,size));
  assert(pitch==expectedPitch && size==expectedSize);
}
int main() {
  // Both exact refused dimensions and allocation sizes from Vivo.
  check(514,514,4,2080,0x105028,2080,2080*514);
  check(514,514,4,0,0x105028,2080,2080*514);
  check(360,1,1,384,0x168,384,384);
  check(360,1,1,0,0x168,384,384);
  check(360,1,1,360,0x168,360,360);
  check(1170,2532,4,0,4736ull*2532,4736,4736ull*2532);
  uint64_t pitch=2080,size=0x105027;
  assert(!camera_linear_layout(514,514,4,pitch,size));
  pitch=2052;size=0x105028;assert(!camera_linear_layout(514,514,4,pitch,size));
  pitch=0;size=0x105027;assert(!camera_linear_layout(514,514,4,pitch,size));
  pitch=0;size=360;assert(!camera_linear_layout(361,1,1,pitch,size));
  pitch=0;size=1;assert(!camera_linear_layout(UINT64_MAX,2,4,pitch,size));
  pitch=1ull<<31;size=1ull<<31;assert(!camera_linear_layout(1,2,1,pitch,size));
  for(uint64_t i=1;i<=100000;i++) {
    uint64_t w=1+i%1024,h=1+(i/3)%512,b=(i&1)?1:4;
    uint64_t p=(w*b+63)&~uint64_t(63),n=(h-1)*p+w*b;
    check(w,h,b,p,n,p,p*h);
    check(w,h,b,0,n,p,p*h);
  }
  puts("PASS: actual 514x514 RGBA and 360x1 A008 requests; 200000 valid last-row layouts; invalid/overflow rejected");
}
