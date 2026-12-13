// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import java.nio.ByteBuffer;

/** Exact YUV plane copy. No filtering, resampling, or colour conversion. A small
 * reusable strip turns a 90/270-degree strided write into adjacent output writes. */
final class CameraPlaneCopy {
    private static final int STRIP = 32;
    private byte[] row = new byte[0], strip = new byte[0];

    void copy(ByteBuffer src, int rowStride, int pixelStride, byte[] dst, int offset,
              int width, int height, int step, int rotation) {
        if (width <= 0 || height <= 0 || pixelStride <= 0 || step <= 0)
            throw new IllegalArgumentException("invalid plane");
        int first = src.position();
        int span = Math.addExact(Math.multiplyExact(width - 1, pixelStride), 1);
        if (rowStride < span || (long)first + (long)(height - 1)*rowStride + span > src.limit()
                || offset < 0 || (long)offset + ((long)width*height - 1)*step >= dst.length)
            throw new IllegalArgumentException("truncated plane");
        if (rotation == 90 || rotation == 270) {
            int need = Math.multiplyExact(width, Math.min(STRIP,height));
            if (strip.length < need) strip = new byte[need];
            if (pixelStride != 1 && row.length < span) row = new byte[span];
            for (int y0 = 0; y0 < height; y0 += STRIP) {
                int rows = Math.min(STRIP,height-y0);
                for (int y = 0; y < rows; ++y) {
                    src.position(first + (y0+y)*rowStride);
                    int base = y*width;
                    if (pixelStride == 1) src.get(strip,base,width);
                    else {
                        src.get(row,0,span);
                        for (int x=0;x<width;x++) strip[base+x]=row[x*pixelStride];
                    }
                }
                // Tile the transpose so the source strip remains hot, and write adjacent
                // pixels (or alternating NV12 chroma components) in the destination.
                for (int x=0;x<width;x++) {
                    int at = rotation == 90
                        ? offset + (x*height + height-1-y0)*step
                        : offset + ((width-1-x)*height + y0)*step;
                    int advance = rotation == 90 ? -step : step;
                    for (int y=0;y<rows;y++,at+=advance) dst[at]=strip[y*width+x];
                }
            }
        } else if (rotation == 0 || rotation == 180) {
            if (!(rotation == 0 && step == 1 && pixelStride == 1) && row.length < span)
                row = new byte[span];
            for (int y=0;y<height;y++) {
                src.position(first+y*rowStride);
                if (rotation == 0 && step == 1 && pixelStride == 1) {
                    src.get(dst,offset+y*width,width);
                } else {
                    src.get(row,0,span);
                    int at=rotation==0 ? offset+y*width*step : offset+(width*height-1-y*width)*step;
                    int advance=rotation==0 ? step : -step;
                    for(int x=0;x<width;x++,at+=advance) dst[at]=row[x*pixelStride];
                }
            }
        } else throw new IllegalArgumentException("invalid rotation");
    }
}
