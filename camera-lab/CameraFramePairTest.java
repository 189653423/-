// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.util.ArrayList;
public final class CameraFramePairTest {
    static void check(boolean b){if(!b)throw new AssertionError();}
    public static void main(String[] args) {
        ArrayList<Long> matches=new ArrayList<>();
        CameraFramePair<Long,Long> pair=new CameraFramePair<>(16,(t,f,r)->{
            check(t==f && t==r); matches.add(t);
        });
        for(long i=1;i<=100000;i++) {
            if((i&1)==0){pair.frame(i,i);pair.result(i,i);}
            else {pair.result(i,i);pair.frame(i,i);}
            check(pair.pending()==0);
        }
        check(matches.size()==100000);
        pair.frame(100001,100001L);
        pair.result(100002,100002L);
        check(matches.size()==100000);
        for(long i=100003;i<101003;i++){pair.frame(i,i);check(pair.pending()<=32);}
        pair.result(100001,100001L);
        check(matches.size()==100000);
        pair.result(101002,101002L);
        check(matches.size()==100001);
        CameraFramePair<Long,Long> replacement=new CameraFramePair<>(16,(t,f,r)->{throw new AssertionError("cross-session match");});
        replacement.result(100002,100002L);
        check(replacement.pending()==1);
        System.out.println("PASS: 100000 exact frame/result matches in both orders; bounded unmatched metadata; session isolation");
    }
}
