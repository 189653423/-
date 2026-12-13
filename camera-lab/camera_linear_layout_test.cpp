// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../kernel/camera_linear_layout.h"
#include <cassert>
#include <cstdio>
using idroid::iosurface::infer_camera_linear_stride;
int main() {
  uint64_t p=0;
  assert(infer_camera_linear_stride(514,514,4,0x105028,p)&&p==2080);
  p=0;assert(!infer_camera_linear_stride(514,514,4,0x105027,p));
  p=2080;assert(!infer_camera_linear_stride(514,514,4,0x105028,p)&&p==2080);
  p=0;assert(!infer_camera_linear_stride(360,1,1,360,p));
  p=0;assert(!infer_camera_linear_stride(UINT64_MAX,2,4,1,p));
  for(uint64_t i=1;i<=100000;i++) {
    uint64_t w=1+i%1024,h=2+i%512,b=(i&1)?1:4;
    uint64_t pitch=(w*b+31)&~uint64_t(31),size=(h-1)*pitch+w*b;
    p=0;assert(infer_camera_linear_stride(w,h,b,size,p)&&p==pitch);
    p=0;assert(!infer_camera_linear_stride(w,h,b,size-1,p));
  }
  puts("PASS: 100000 exact inferred pitches and 100000 invalid spans; explicit stride unchanged");
}
