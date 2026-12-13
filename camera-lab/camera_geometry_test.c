// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../guest/camera/camera_geometry.h"
#include <assert.h>
#include <stdio.h>
static void near(double a,double b){assert(fabs(a-b)<0.000001);}
int main(void){
  struct CameraNominalGeometry g={4096,3072,{2709.375,2709.375,2048,1536,0}};
  double k[9];
  assert(camera_nominal_matrix(&g,1440,1080,1440,1080,k));
  near(k[0],952.5146484375);near(k[4],952.5146484375);near(k[6],720);near(k[7],540);
  assert(camera_nominal_matrix(&g,1440,1080,1280,720,k));
  near(k[0],846.6796875);near(k[4],846.6796875);near(k[6],640);
  // 1080 -> 810 rows: the original NV12 encoder rounds top=135 down
  // to the even chroma-aligned row 134. Preserve that one-pixel shift.
  near(k[7],(540.0-134.0)*720.0/810.0);
  assert(camera_nominal_matrix(&g,4096,3072,4096,3072,k));
  near(k[0],2709.375);near(k[6],2048);
  assert(!camera_nominal_matrix(&g,1920,1080,1280,720,k));
  g.k[2]=0;assert(!camera_nominal_matrix(&g,1440,1080,1280,720,k));
  g.k[2]=2048;g.k[0]=NAN;assert(!camera_nominal_matrix(&g,1440,1080,1280,720,k));
  struct CameraCrop c;
  assert(!camera_even_crop(0,1080,1280,720,&c));
  assert(!camera_even_crop(1440,1080,1280,721,&c));
  unsigned state=750;
  for(int i=0;i<100000;i++){
    state=state*1664525u+1013904223u;size_t w=2*(1+state%2048);
    state=state*1664525u+1013904223u;size_t h=2*(1+state%1536);
    state=state*1664525u+1013904223u;size_t dw=2*(1+state%2048);
    state=state*1664525u+1013904223u;size_t dh=2*(1+state%1536);
    size_t cw=w,ch=h;
    if(w*dh>h*dw)cw=(h*dw/dh)&~(size_t)1;
    else if(w*dh<h*dw)ch=(w*dh/dw)&~(size_t)1;
    bool ok=camera_even_crop(w,h,dw,dh,&c);
    assert(ok==(cw>=2&&ch>=2));
    if(ok){
      assert(c.width==cw && c.height==ch);
      assert(c.left==(((w-cw)/2)&~(size_t)1));
      assert(c.top==(((h-ch)/2)&~(size_t)1));
    }
  }
  puts("PASS: actual Vivo nominal calibration; 4:3 and 720p crop; 100000 exact crop comparisons; invalid geometry rejected");
}
