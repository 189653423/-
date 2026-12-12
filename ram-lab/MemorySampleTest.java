// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;
import java.io.BufferedReader;
import java.io.StringReader;
import java.io.File;
public final class MemorySampleTest {
    private static void check(String text,long expected) throws Exception {
        long n=MemorySample.parse(new BufferedReader(new StringReader(text)));
        if(n!=expected) throw new AssertionError(n+" != "+expected);
    }
    public static void main(String[] args) throws Exception {
        check("Rss: 900 kB\nPss:  300 kB\nPss_Anon: 99 kB\n",300);
        check("Pss_Anon: 9 kB\n",-1);check("Pss: 0 kB\n",0);
        check("Pss: -2 kB\n",-1);check("Pss: 22 bytes\n",-1);
        check("Pss: 99999999999999999999999 kB\n",-1);check("Pss:\n",-1);
        if(MemorySample.read(new File("/nonexistent-idroid-pss-test"))!=-1)throw new AssertionError();
        long actual=MemorySample.read(new File("/proc/self/smaps_rollup"));
        System.out.println("PASS 8 PSS parser/unavailable cases; current process PSS="+actual+" KiB");
    }
}
