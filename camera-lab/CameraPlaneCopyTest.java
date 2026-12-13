// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.Random;

public final class CameraPlaneCopyTest {
    private static void check(boolean ok,String msg) { if(!ok) throw new AssertionError(msg); }
    // Reference coordinates, independent of the production strip algorithm.
    static void reference(ByteBuffer src,int row,int stride,byte[] dst,int offset,int w,int h,int step,int rot) {
        int first=src.position();
        for(int y=0;y<h;y++) for(int x=0;x<w;x++) {
            int at;
            switch(rot) {
                case 90: at=x*h+h-1-y;break;
                case 180:at=(h-1-y)*w+w-1-x;break;
                case 270:at=(w-1-x)*h+y;break;
                default:at=y*w+x;
            }
            dst[offset+at*step]=src.get(first+y*row+x*stride);
        }
    }
    // Original row-wise implementation for an isolated benchmark.
    static void old(ByteBuffer src,int rowStride,int stride,byte[] dst,int offset,int width,int height,int step,int rotation,byte[] row) {
        int first=src.position(), rs=width*step, cs=step;
        switch(rotation) {
            case 90: offset+=(height-1)*step;rs=-step;cs=height*step;break;
            case 180:offset+=(width*height-1)*step;rs=-width*step;cs=-step;break;
            case 270:offset+=(width-1)*height*step;rs=step;cs=-height*step;break;
        }
        for(int y=0;y<height;y++) {
            int base=first+y*rowStride;src.position(base);
            if(rotation==0 && step==1 && stride==1) src.get(dst,offset,width);
            else if((width-1)*stride<row.length) {
                src.get(row,0,(width-1)*stride+1);
                for(int x=0;x<width;x++) dst[offset+cs*x]=row[stride*x];
            } else for(int x=0;x<width;x++) dst[offset+cs*x]=src.get(base+stride*x);
            offset+=rs;
        }
    }
    public static void main(String[] args) {
        Random random=new Random(750);
        CameraPlaneCopy copy=new CameraPlaneCopy();
        for(int i=0;i<1200;i++) {
            int w=1+random.nextInt(130),h=1+random.nextInt(130),stride=1+random.nextInt(4);
            int row=(w-1)*stride+1+random.nextInt(19),pos=random.nextInt(11);
            int len=pos+(h-1)*row+(w-1)*stride+1;
            byte[] data=new byte[len];random.nextBytes(data);
            ByteBuffer src=i%2==0?ByteBuffer.allocateDirect(len):ByteBuffer.allocate(len);
            src.put(data);
            int step=1+random.nextInt(2),off=1+random.nextInt(9);
            byte[] expected=new byte[off+w*h*step+7],actual=expected.clone();
            Arrays.fill(expected,(byte)0x55);Arrays.fill(actual,(byte)0x55);
            int rot=(i%4)*90;
            src.position(pos);reference(src,row,stride,expected,off,w,h,step,rot);
            src.position(pos);copy.copy(src,row,stride,actual,off,w,h,step,rot);
            check(Arrays.equals(expected,actual),"plane mismatch "+i);
        }
        int w=1920,h=1080;
        ByteBuffer src=ByteBuffer.allocateDirect(w*h);
        byte[] pattern=new byte[w*h];random.nextBytes(pattern);src.put(pattern);
        byte[] a=new byte[w*h],b=a.clone(),row=new byte[w];
        for(int i=0;i<20;i++) {
            src.position(0);old(src,w,1,a,0,w,h,1,90,row);
            src.position(0);copy.copy(src,w,1,b,0,w,h,1,90);
        }
        check(Arrays.equals(a,b),"1080p rotated luma");
        int loops=40;
        long start=System.nanoTime();
        for(int i=0;i<loops;i++){src.position(0);old(src,w,1,a,0,w,h,1,90,row);}
        long baseline=System.nanoTime()-start;
        start=System.nanoTime();
        for(int i=0;i<loops;i++){src.position(0);copy.copy(src,w,1,b,0,w,h,1,90);}
        long candidate=System.nanoTime()-start;
        check(Arrays.equals(a,b),"benchmark output");
        boolean rejected=false;
        try {copy.copy(ByteBuffer.allocate(4),4,1,new byte[16],0,4,4,1,90);}
        catch(IllegalArgumentException ex){rejected=true;}
        check(rejected,"truncated plane");
        System.out.printf("PASS: 1200 exact plane cases, 1080p rotated output, truncated input rejected%n");
        System.out.printf("1080p luma rotation only: old %.3f ms/frame; new %.3f ms/frame%n",baseline/1e6/loops,candidate/1e6/loops);
    }
}
