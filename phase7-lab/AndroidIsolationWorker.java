// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import android.app.Service;
import android.content.Intent;
import android.os.Binder;
import android.os.IBinder;
import android.os.Parcel;
import android.os.Process;
import android.os.RemoteException;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import java.io.FileDescriptor;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.security.ProviderException;

/** Disposable isolated UID worker. Never receives plaintext or a crypto capability. */
public final class AndroidIsolationWorker extends Service {
    static final String REQUEST="dev.idroid.phase7.hardwareprobe.isolation.v1";
    static final String CALLBACK=REQUEST+".callback";
    static final int RUN=IBinder.FIRST_CALL_TRANSACTION;

    private static int openResult(String path,int access) throws ErrnoException {
        FileDescriptor fd;
        try {
            fd=Os.open(path,access|OsConstants.O_CLOEXEC|OsConstants.O_NOFOLLOW,0);
        } catch(ErrnoException e) {
            return e.errno;
        }
        Os.close(fd);
        return 0; // Unexpected success. Never read or modify the test file.
    }

    private static String keyResult(String alias) {
        try {
            KeyStore store=KeyStore.getInstance("AndroidKeyStore");
            store.load(null);
            return store.getKey(alias,null)==null?"not-visible":"UNEXPECTED-KEY";
        } catch(SecurityException e) {
            return "denied";
        } catch(GeneralSecurityException|IOException|ProviderException e) {
            return "unavailable:"+e.getClass().getSimpleName();
        }
    }

    private final Binder endpoint=new Binder() {
        @Override protected boolean onTransact(int code,Parcel data,Parcel reply,int flags) throws RemoteException {
            if(code!=RUN)return super.onTransact(code,data,reply,flags);
            data.enforceInterface(REQUEST);
            String path=data.readString();
            String alias=data.readString();
            IBinder callback=data.readStrongBinder();
            int caller=Binder.getCallingUid(), worker=Process.myUid();
            if(data.dataAvail()!=0 || reply==null || path==null || alias==null || callback==null ||
               caller==worker || !path.endsWith("/idroid-secure-v1/synthetic.key") ||
               !"dev.idroid.phase7.local-wrap.v1".equals(alias))
                throw new SecurityException("invalid synthetic request");
            // Do not accidentally perform nested service calls under the caller's identity.
            long identity=Binder.clearCallingIdentity();
            try {
                int read,write;
                try {
                    read=openResult(path,OsConstants.O_RDONLY);
                    write=openResult(path,OsConstants.O_WRONLY);
                } catch(ErrnoException e) {throw new IllegalStateException("fixture close failed",e);}
                String key=keyResult(alias);
                Parcel request=Parcel.obtain(),response=Parcel.obtain();
                try {
                    request.writeInterfaceToken(CALLBACK);
                    if(!callback.transact(RUN,request,response,0))
                        throw new RemoteException("callback not handled");
                    response.readException();
                    int allowed=response.readInt();
                    if(response.dataAvail()!=0)throw new SecurityException("unexpected callback data");
                    reply.writeNoException();
                    reply.writeInt(worker);
                    reply.writeInt(read);
                    reply.writeInt(write);
                    reply.writeString(key);
                    reply.writeInt(allowed);
                    return true;
                } finally {request.recycle();response.recycle();}
            } finally {Binder.restoreCallingIdentity(identity);}
        }
    };
    @Override public IBinder onBind(Intent intent) {return endpoint;}
}
