// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

public final class CameraPreviewCreditTest {
    private static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) {
        CameraPreviewCredit old=new CameraPreviewCredit(false);
        for(int i=0;i<10000;i++){check(old.ready());old.sent();}
        CameraPreviewCredit credit=new CameraPreviewCredit(true);
        check(credit.enabled() && credit.ready());
        for(int i=0;i<100000;i++){
            check(credit.ready());
            credit.sent();
            for(int j=0;j<20;j++) check(!credit.ready());
            boolean rejected=false;
            try { credit.sent(); } catch(IllegalStateException ex) { rejected=true; }
            check(rejected);
            credit.received();
            check(credit.ready());
        }
        credit.sent();
        CameraPreviewCredit replacement=new CameraPreviewCredit(true);
        credit.received();
        check(replacement.ready());
        replacement.sent();
        credit.received();
        check(!replacement.ready());
        replacement.received();
        check(replacement.ready());
        System.out.println("PASS: 100000 preview receipt cycles; one outstanding preview; independent reconnect; legacy mode");
    }
}
