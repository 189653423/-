// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
public final class MotionAuxHistoryTest {
    static void check(boolean b){if(!b)throw new AssertionError();}
    public static void main(String[] args) {
        MotionAuxHistory h=new MotionAuxHistory();
        float[] out=new float[10];
        long base=1_000_000_000L;
        check(!h.copyAt(base,out,4));
        for(int i=1;i<=100000;i++) {
            long t=base+i*10_000_000L;
            h.add(t-4_000_000,i,2,3);
            h.add(t+6_000_000,-i,4,5);
            check(h.copyAt(t,out,4));
            check(out[4]==i && out[5]==2 && out[6]==3);
            check(h.copyAt(t+6_000_000,out,7) && out[7]==-i);
        }
        h.clear();check(!h.copyAt(base,out,4));
        h.add(base+10,1,2,3);h.add(base,4,5,6);
        check(h.copyAt(base+10,out,4) && out[4]==1);
        check(!h.copyAt(base-1,out,4));
        check(!h.copyAt(base+100_000_010L,out,4));
        h.add(base+20,Float.NaN,1,2);
        check(h.copyAt(base+20,out,4) && out[4]==1);
        System.out.println("PASS: 100000 causal IMU pairing cycles, exact timestamps, wrap, reset, invalid and stale samples");
    }
}
