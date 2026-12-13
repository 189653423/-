// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

public final class TouchSlotsTest {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }
    public static void main(String[] args) {
        TouchSlots s = new TouchSlots(3);
        int back = s.find(TouchSlots.SYNTHETIC, true);
        long old = s.lifetime(back);
        check(back == 0);
        check(s.find(12,true)==1 && s.find(23,true)==2);
        check(s.find(34,true)==-1 && s.find(12,false)==1);
        check(s.holds(back, TouchSlots.SYNTHETIC, old));
        s.release(1);
        check(s.find(34,true)==1);
        s.release(back);
        check(!s.holds(back, TouchSlots.SYNTHETIC, old));
        check(s.find(TouchSlots.SYNTHETIC,true)==back);
        check(!s.holds(back, TouchSlots.SYNTHETIC, old));
        long last = s.lifetime(back);
        s.reset();
        for (int i=0;i<3;i++) check(s.isFree(i));
        check(s.find(TouchSlots.SYNTHETIC,true)==back);
        check(!s.holds(back, TouchSlots.SYNTHETIC,last));
        for (int i=0;i<100000;i++) {
            long token=s.lifetime(back);
            s.reset();
            check(s.find(TouchSlots.SYNTHETIC,true)==back);
            check(!s.holds(back,TouchSlots.SYNTHETIC,token));
            check(s.find(i,true)==1);
            check(s.isOwner(back,TouchSlots.SYNTHETIC));
        }
        System.out.println("PASS: synthetic slot ownership, capacity, cancellation, 100000 reconnect/reuse cycles");
    }
}
