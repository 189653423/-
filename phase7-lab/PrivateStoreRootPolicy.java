// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;

/** Permission and layout policy for a host-owned Android credential store root. */
final class PrivateStoreRootPolicy {
    static boolean privateMode(int mode) { return (mode & 07777) == 0700; }
    static boolean platformParent(int mode, int owner, int group, int appUid) {
        // AOSP no_backup is normally 0771. The group may write only when it
        // is the application's own UID; the actual store root must be 0700.
        return owner == appUid && (privateMode(mode) ||
            ((mode & 07777) == 0771 && group == appUid));
    }
    static boolean useLegacy(boolean legacyExists, boolean childExists, int parentMode)
            throws IOException {
        if (!legacyExists) return false;
        if (childExists || !privateMode(parentMode))
            throw new IOException("existing store requires explicit migration; refusing ambiguous or unsafe layout");
        return true;
    }
    private PrivateStoreRootPolicy() {}
}
