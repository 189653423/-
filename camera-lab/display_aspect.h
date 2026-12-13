// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdint.h>
#include <limits.h>
struct IDroidAspectRect { int left,top,right,bottom; };
static inline struct IDroidAspectRect idroid_display_aspect(
    int left,int top,int width,int height,uint32_t source_width,uint32_t source_height,int enabled) {
    struct IDroidAspectRect empty={left,top,left,top};
    if(width<=0 || height<=0 || (int64_t)left+width>INT_MAX || (int64_t)top+height>INT_MAX)
        return empty;
    if(enabled) {
        if(!source_width||!source_height||source_width>INT_MAX||source_height>INT_MAX)return empty;
        uint64_t a=(uint64_t)width*source_height,b=(uint64_t)height*source_width;
        // Don't resize normal rectangles merely because Java rounded to whole pixels.
        if(a>b+source_height) {
            int fit=(int)(b/source_height);
            if(fit<=0)return empty;
            left+=(width-fit)/2;width=fit;
        }else if(b>a+source_width) {
            int fit=(int)(a/source_width);
            if(fit<=0)return empty;
            top+=(height-fit)/2;height=fit;
        }
    }
    return (struct IDroidAspectRect){left,top,left+width,top+height};
}
