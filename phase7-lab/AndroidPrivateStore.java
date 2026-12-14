// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.os.UserManager;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import java.io.File;
import java.io.IOException;
import java.security.GeneralSecurityException;

/**
 * Host-only Android storage adapter. Never pass a guest-supplied Context,
 * path or key to it. Not connected to AppleKeyStore or guest login yet.
 */
public final class AndroidPrivateStore {
    private static PrivateStoreLifecycle lifecycle(Context context) throws Exception {
        if(context==null || Build.VERSION.SDK_INT<26)
            throw new GeneralSecurityException("Android API 26+ required");
        Context app=context.getApplicationContext();
        if(app==null || app.getApplicationInfo().uid!=Process.myUid() ||
            app.isDeviceProtectedStorage())
            throw new GeneralSecurityException("own credential-encrypted application context required");
        UserManager users=app.getSystemService(UserManager.class);
        if(users==null || !users.isUserUnlocked())
            throw new GeneralSecurityException("Android user storage locked");
        File raw=app.getNoBackupFilesDir();
        if(raw==null)throw new IOException("private no-backup directory unavailable");
        // Resolve Android's platform-managed path, not a path chosen by a guest.
        File parent=raw.getCanonicalFile();
        StructStat stat=Os.lstat(parent.getPath());
        if(!OsConstants.S_ISDIR(stat.st_mode) || stat.st_uid!=Process.myUid() ||
            (stat.st_mode&0777)!=0700)
            throw new IOException("private no-backup directory ownership or mode mismatch");
        return new PrivateStoreLifecycle(parent.toPath(),new PrivateStoreLifecycle.Keys() {
            @Override public KeyEnvelope createNew() throws Exception { return AndroidKeyProvider.createNew(); }
            @Override public KeyEnvelope openExisting() throws Exception { return AndroidKeyProvider.openExisting(); }
        });
    }
    public static SecureRecordStore initialize(Context context) throws Exception {
        return lifecycle(context).initialize();
    }
    public static SecureRecordStore openExisting(Context context) throws Exception {
        return lifecycle(context).openExisting();
    }
    private AndroidPrivateStore() {}
}
