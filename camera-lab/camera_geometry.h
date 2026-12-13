// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef IDROID_CAMERA_GEOMETRY_H
#define IDROID_CAMERA_GEOMETRY_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <math.h>

struct CameraCrop { size_t left,top,width,height; };
struct CameraNominalGeometry {
  uint32_t sensorWidth,sensorHeight;
  double k[5]; /* fx, fy, cx, cy, skew in sensor-space pixels */
};

static inline bool camera_even_crop(size_t w,size_t h,size_t dw,size_t dh,struct CameraCrop *out) {
  if (!out || w<2 || h<2 || dw<2 || dh<2 || ((w|h|dw|dh)&1) ||
      w>SIZE_MAX/dh || h>SIZE_MAX/dw) return false;
  size_t cw=w,ch=h;
  if (w*dh>h*dw) cw=(h*dw/dh)&~(size_t)1;
  else if(w*dh<h*dw) ch=(w*dh/dw)&~(size_t)1;
  if(cw<2 || ch<2) return false;
  *out=(struct CameraCrop){((w-cw)/2)&~(size_t)1,((h-ch)/2)&~(size_t)1,cw,ch};
  return true;
}

/* Model only the cases in which the full sensor and input buffer have the
 * same aspect ratio. Never infer the HAL crop, OIS or focus shifts. Apply
 * the exact same even crop as the pixel converter, then its resize. This
 * matrix is explicitly nominal, not measured output intrinsics. */
static inline bool camera_nominal_matrix(const struct CameraNominalGeometry *g,
    size_t w,size_t h,size_t dw,size_t dh,double out[9]) {
  if(!g || !out || !g->sensorWidth || !g->sensorHeight ||
      w>UINT32_MAX || h>UINT32_MAX ||
      (uint64_t)g->sensorWidth*h!=(uint64_t)g->sensorHeight*w) return false;
  for(int i=0;i<5;i++) if(!isfinite(g->k[i]))return false;
  if(g->k[0]<=0 || g->k[1]<=0 || g->k[2]<=0 || g->k[2]>=g->sensorWidth ||
      g->k[3]<=0 || g->k[3]>=g->sensorHeight) return false;
  struct CameraCrop c;
  if(!camera_even_crop(w,h,dw,dh,&c))return false;
  double sx=(double)w/g->sensorWidth,sy=(double)h/g->sensorHeight;
  double tx=(double)dw/c.width,ty=(double)dh/c.height;
  double fx=g->k[0]*sx*tx,fy=g->k[1]*sy*ty;
  double cx=(g->k[2]*sx-c.left)*tx,cy=(g->k[3]*sy-c.top)*ty;
  double skew=g->k[4]*sx*tx;
  if(!isfinite(fx)||!isfinite(fy)||!isfinite(cx)||!isfinite(cy)||!isfinite(skew) ||
      cx<=0||cy<=0||cx>=dw||cy>=dh)return false;
  /* Column-major K, as for Apple matrix_float3x3; separate custom key. */
  out[0]=fx;out[1]=0;out[2]=0;
  out[3]=skew;out[4]=fy;out[5]=0;
  out[6]=cx;out[7]=cy;out[8]=1;
  return true;
}
#endif
