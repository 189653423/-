// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;

public final class PrivateStoreRootPolicyTest {
    private static void check(boolean value) { if (!value) throw new AssertionError(); }
    private static void reject(boolean legacy, boolean child, int mode) throws Exception {
        try { PrivateStoreRootPolicy.useLegacy(legacy, child, mode); }
        catch (IOException expected) { return; }
        throw new AssertionError("unsafe legacy layout accepted");
    }
    public static void main(String[] args) throws Exception {
        int uid=10234;
        check(PrivateStoreRootPolicy.platformParent(0040700,uid,0,uid));
        check(PrivateStoreRootPolicy.platformParent(0040771,uid,uid,uid));
        check(!PrivateStoreRootPolicy.platformParent(0040771,uid,0,uid));
        check(!PrivateStoreRootPolicy.platformParent(0040771,0,uid,uid));
        for (int mode : new int[]{0777,0775,0773,0770,0755,0751,02771,04700,01700,0000})
            check(!PrivateStoreRootPolicy.platformParent(mode,uid,uid,uid));
        check(!PrivateStoreRootPolicy.privateMode(0771));
        check(PrivateStoreRootPolicy.privateMode(0040700));
        check(PrivateStoreRootPolicy.useLegacy(true,false,0700));
        check(!PrivateStoreRootPolicy.useLegacy(false,false,0771));
        check(!PrivateStoreRootPolicy.useLegacy(false,true,0771));
        reject(true,true,0700); reject(true,false,0771); reject(true,true,0771);
        System.out.println("PASS AOSP parent ownership/mode, strict private root, and fail-closed legacy layout");
    }
    private PrivateStoreRootPolicyTest() {}
}
