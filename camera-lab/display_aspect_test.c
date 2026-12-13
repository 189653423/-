// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../app/jni/display_aspect.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    struct IDroidAspectRect r=idroid_display_aspect(0,457,691,621,1170,2532,1);
    assert(r.right-r.left==286 && r.bottom-r.top==621);
    r=idroid_display_aspect(0,0,691,1495,1170,2532,1);
    assert(r.right-r.left==691 && r.bottom-r.top==1495);
    r=idroid_display_aspect(0,457,691,621,1170,2532,0);
    assert(r.left==0&&r.top==457&&r.right==691&&r.bottom==1078);
    r=idroid_display_aspect(0,0,100,100,0,100,1);assert(r.left==r.right);
    r=idroid_display_aspect(INT_MAX,0,100,100,1,1,1);assert(r.left==r.right);
    uint32_t s=750;
    for(int i=0;i<100000;i++){
        s=s*1664525u+1013904223u;int w=1+s%4000;
        s=s*1664525u+1013904223u;int h=1+s%4000;
        s=s*1664525u+1013904223u;uint32_t sw=1+s%4000;
        s=s*1664525u+1013904223u;uint32_t sh=1+s%4000;
        r=idroid_display_aspect(-100,-200,w,h,sw,sh,1);
        assert(r.left>=-100&&r.top>=-200&&r.right<=w-100&&r.bottom<=h-200);
        int rw=r.right-r.left,rh=r.bottom-r.top;
        if(rw&&rh)assert(llabs((long long)rw*sh-(long long)rh*sw)<= (sw>sh?sw:sh));
    }
    puts("PASS: 100000 aspect transitions, stale destination bounds, rounded normal panel, watch unchanged");
}
