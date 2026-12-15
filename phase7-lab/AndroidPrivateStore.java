// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.os.UserManager;
import android.system.ErrnoException;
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
    private static boolean exists(File path) throws ErrnoException {
        try { Os.lstat(path.getPath()); return true; }
        catch (ErrnoException e) {
            if (e.errno == OsConstants.ENOENT) return false;
            throw e;
        }
    }

    private static PrivateStoreLifecycle lifecycle(Context context, boolean initialize) throws Exception {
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
        int uid=Process.myUid();
        StructStat rawStat=Os.lstat(raw.getPath());
        File parent=raw.getCanonicalFile();
        StructStat stat=Os.lstat(parent.getPath());
        if(!OsConstants.S_ISDIR(rawStat.st_mode) || !OsConstants.S_ISDIR(stat.st_mode) ||
            rawStat.st_dev!=stat.st_dev || rawStat.st_ino!=stat.st_ino ||
            !PrivateStoreRootPolicy.platformParent(stat.st_mode,stat.st_uid,stat.st_gid,uid))
            throw new IOException("unsafe platform no-backup directory");
        // The platform may create no_backup with 0771. Never chmod a
        // platform-managed directory or accept that mode for credential data.
        File child=new File(parent,"idroid-private-v1");
        boolean legacy=exists(new File(parent,"idroid-secure-v1")) ||
            exists(new File(parent,"idroid-secure-v1.lock"));
        boolean childExists=exists(child);
        if(!PrivateStoreRootPolicy.useLegacy(legacy,childExists,stat.st_mode)) {
            if(initialize && !childExists) {
                try { Os.mkdir(child.getPath(),0700); }
                catch(ErrnoException e) { if(e.errno!=OsConstants.EEXIST) throw e; }
            }
            StructStat childStat=Os.lstat(child.getPath());
            if(!OsConstants.S_ISDIR(childStat.st_mode) || childStat.st_uid!=uid ||
                !PrivateStoreRootPolicy.privateMode(childStat.st_mode))
                throw new IOException("unsafe credential directory");
            parent=child;
        }
        return new PrivateStoreLifecycle(parent.toPath(),new PrivateStoreLifecycle.Keys() {
            @Override public KeyEnvelope createNew() throws Exception { return AndroidKeyProvider.createNew(); }
            @Override public KeyEnvelope openExisting() throws Exception { return AndroidKeyProvider.openExisting(); }
        });
    }
    public static SecureRecordStore initialize(Context context) throws Exception {
        return lifecycle(context,true).initialize();
    }
    public static SecureRecordStore openExisting(Context context) throws Exception {
        return lifecycle(context,false).openExisting();
    }
    private AndroidPrivateStore() {}
}
