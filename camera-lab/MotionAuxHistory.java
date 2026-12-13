// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

/** Handler-confined, allocation-free history of auxiliary IMU samples.
 * No wait, extrapolation or future values. The previous freshness limit
 * remains 100 ms; missing data are handled as in the original protocol. */
final class MotionAuxHistory {
    private static final int CAPACITY=32;
    private static final long MAX_AGE=100_000_000L;
    private final long[] times=new long[CAPACITY];
    private final float[] values=new float[3*CAPACITY];
    private int next;
    void clear() { java.util.Arrays.fill(times,0); next=0; }
    void add(long timestamp,float x,float y,float z) {
        if(timestamp<=0 || !Float.isFinite(x) || !Float.isFinite(y) || !Float.isFinite(z))return;
        times[next]=timestamp;
        int i=next*3;values[i]=x;values[i+1]=y;values[i+2]=z;
        next=(next+1)%CAPACITY;
    }
    boolean copyAt(long timestamp,float[] dst,int offset) {
        int best=-1; long latest=0;
        for(int j=0;j<CAPACITY;j++) {
            int i=(next+CAPACITY-1-j)%CAPACITY;
            long time=times[i];
            if(time>latest && time<=timestamp && timestamp-time<MAX_AGE) {
                best=i;latest=time;
                // The exact timestamp cannot be improved.
                if(time==timestamp)break;
            }
        }
        if(best<0)return false;
        System.arraycopy(values,best*3,dst,offset,3);
        return true;
    }
}
