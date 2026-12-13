// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
public final class DefaultNetworkStateTest{
    static void check(boolean b){if(!b)throw new AssertionError();}
    public static void main(String[] args){
        DefaultNetworkState<Integer> s=new DefaultNetworkState<>();
        for(int i=1;i<=100000;i++){
            int old=i*2,next=old+1;
            check(s.available(old));check(s.matches(old));
            check(s.available(next));check(!s.matches(old));check(!s.lost(old));
            check(s.matches(next));check(!s.available(next));check(s.lost(next));
            check(!s.matches(next));check(!s.lost(next));
        }
        System.out.println("PASS: 100000 default network handovers with late callbacks, duplicate availability and loss");
    }
}
