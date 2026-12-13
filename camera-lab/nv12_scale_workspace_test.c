// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../guest/camera/nv12_scale_workspace.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static void compare(struct NV12ScaleWorkspace *w,size_t sw,size_t sh,size_t dw,size_t dh,bool uv) {
    size_t pixel=uv?2:1, sr=sw*pixel+32, dr=dw*pixel+64;
    uint8_t *src=malloc(sr*sh),*a=malloc(dr*dh),*b=malloc(dr*dh);
    assert(src&&a&&b);
    for(size_t i=0;i<sr*sh;i++)src[i]=(uint8_t)(i*127u+i/17u);
    vImage_Buffer s={src,sh,sw,sr},base={a,dh,dw,dr},candidate={b,dh,dw,dr};
    unsigned q=w->queries;
    for(int pass=0;pass<8;pass++){
        memset(a,0x55,dr*dh);memset(b,0x55,dr*dh);
        vImage_Error err=uv?vImageScale_CbCr8(&s,&base,NULL,kvImageNoFlags):
                             vImageScale_Planar8(&s,&base,NULL,kvImageNoFlags);
        assert(err==kvImageNoError);
        assert(nv12_scale(w,&s,&candidate,uv)==kvImageNoError);
        assert(memcmp(a,b,dr*dh)==0);
        if(w->valid)assert(w->queries==q+1);
        src[pass]^=0xff;
    }
    assert(w->capacity<=4*1024*1024);
    free(src);free(a);free(b);
}
int main(void){
    struct NV12ScaleWorkspace w[2]={0};
    // Vivo preview and still sizes, guest crop/scale destinations, and stride changes.
    size_t shapes[][4]={{1440,1080,640,480},{1440,1080,1280,960},{4096,3072,1920,1440},
                       {4080,3060,1920,1440},{640,480,1440,1080},{1280,720,640,360}};
    for(size_t i=0;i<sizeof(shapes)/sizeof(shapes[0]);i++){
        size_t *s=shapes[i];
        compare(&w[0],s[0],s[1],s[2],s[3],false);
        compare(&w[1],s[0]/2,s[1]/2,s[2]/2,s[3]/2,true);
    }
    printf("PASS: 96 bit-identical Accelerate scale comparisons; bounded reusable workspace; %u luma / %u chroma queries\n",w[0].queries,w[1].queries);
    nv12_workspace_clear(&w[0]);nv12_workspace_clear(&w[1]);
    assert(!w[0].data&&!w[1].data);
}
