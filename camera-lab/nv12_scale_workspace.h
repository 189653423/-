// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <Accelerate/Accelerate.h>
#include <stdbool.h>
#include <stdlib.h>

// A separate workspace for each plane; the pump is single-threaded.
// Cache the exact shape and row strides. No persistent pixel data exposed.
// At most 4 MiB per plane, fall back to vImage's own allocation above cap.
struct NV12ScaleWorkspace {
    void *data;
    size_t capacity;
    size_t sw,sh,srow,dw,dh,drow;
    bool chroma,valid;
    unsigned queries;
};
static inline void nv12_workspace_clear(struct NV12ScaleWorkspace *w) {
    free(w->data);
    *w=(struct NV12ScaleWorkspace){0};
}
static inline vImage_Error nv12_scale(struct NV12ScaleWorkspace *w,
        const vImage_Buffer *src,const vImage_Buffer *dst,bool chroma) {
    vImage_Error (*scale)(const vImage_Buffer*,const vImage_Buffer*,void*,vImage_Flags) =
        chroma?vImageScale_CbCr8:vImageScale_Planar8;
    if(!w->valid || w->sw!=src->width || w->sh!=src->height || w->srow!=src->rowBytes ||
         w->dw!=dst->width || w->dh!=dst->height || w->drow!=dst->rowBytes || w->chroma!=chroma) {
        w->valid=false;
        ++w->queries;
        vImage_Error required=scale(src,dst,NULL,kvImageGetTempBufferSize);
        if(required<=0 || required>4*1024*1024) return scale(src,dst,NULL,kvImageNoFlags);
        if((size_t)required>w->capacity) {
            void *next=realloc(w->data,(size_t)required);
            if(!next)return scale(src,dst,NULL,kvImageNoFlags);
            w->data=next;w->capacity=(size_t)required;
        }
        w->sw=src->width;w->sh=src->height;w->srow=src->rowBytes;
        w->dw=dst->width;w->dh=dst->height;w->drow=dst->rowBytes;w->chroma=chroma;w->valid=true;
    }
    return scale(src,dst,w->data,kvImageNoFlags);
}
