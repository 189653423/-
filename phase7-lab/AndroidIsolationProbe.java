// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Binder;
import android.os.Bundle;
import android.os.IBinder;
import android.os.Looper;
import android.os.Parcel;
import android.os.Process;
import android.os.RemoteException;
import android.system.OsConstants;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.util.Arrays;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Proves one real Android UID boundary for synthetic data, not guest integration. */
final class AndroidIsolationProbe {
    private static void require(boolean value,String label) throws GeneralSecurityException {
        if(!value)throw new GeneralSecurityException(label);
    }
    private static boolean denied(int errno) {
        return errno==OsConstants.EACCES || errno==OsConstants.EPERM;
    }

    static void run(Context context,Bundle result) throws Exception {
        Context app=context.getApplicationContext();
        require(app!=null && "dev.idroid.phase7.hardwareprobe".equals(app.getPackageName()) &&
            app.getApplicationInfo().uid==Process.myUid(),"dedicated owner UID required");
        require(Looper.myLooper()!=Looper.getMainLooper(),"background probe thread required");
        SecureRecordStore owner=AndroidPrivateStore.openExisting(app);
        byte[] before=owner.get("synthetic");
        Path path=app.getNoBackupFilesDir().getCanonicalFile().toPath()
                .resolve("idroid-private-v1/idroid-secure-v1/synthetic.key");
        byte[] ciphertext=Files.readAllBytes(path);
        require(ciphertext.length==before.length+32,"owner positive control");
        CountDownLatch connected=new CountDownLatch(1);
        AtomicReference<IBinder> remote=new AtomicReference<>();
        AtomicInteger callbackUid=new AtomicInteger(-1);
        Binder callback=new Binder() {
            @Override protected boolean onTransact(int code,Parcel data,Parcel reply,int flags) throws RemoteException {
                if(code!=AndroidIsolationWorker.RUN)return super.onTransact(code,data,reply,flags);
                data.enforceInterface(AndroidIsolationWorker.CALLBACK);
                if(data.dataAvail()!=0 || reply==null)throw new SecurityException("invalid callback");
                int caller=Binder.getCallingUid();
                if(!callbackUid.compareAndSet(-1,caller))throw new SecurityException("duplicate callback");
                // No key access or capability returned by this endpoint.
                reply.writeNoException();
                reply.writeInt(caller==Process.myUid()?1:0);
                return true;
            }
        };
        ServiceConnection connection=new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name,IBinder service) {
                remote.set(service);connected.countDown();
            }
            @Override public void onServiceDisconnected(ComponentName name) {remote.set(null);connected.countDown();}
            @Override public void onBindingDied(ComponentName name) {remote.set(null);connected.countDown();}
            @Override public void onNullBinding(ComponentName name) {remote.set(null);connected.countDown();}
        };
        boolean bound=false;
        ExecutorService call=Executors.newSingleThreadExecutor(r->{
            Thread t=new Thread(r,"isolation-probe-binder");t.setDaemon(true);return t;
        });
        try {
            bound=app.bindService(new Intent(app,AndroidIsolationWorker.class),connection,Context.BIND_AUTO_CREATE);
            require(bound && connected.await(15,TimeUnit.SECONDS),"isolated worker connection failed");
            IBinder service=remote.get();
            require(service!=null,"isolated worker binder absent");
            Bundle observed=call.submit(()->{
                Parcel request=Parcel.obtain(),response=Parcel.obtain();
                try {
                    request.writeInterfaceToken(AndroidIsolationWorker.REQUEST);
                    request.writeString(path.toString());
                    request.writeString("dev.idroid.phase7.local-wrap.v1");
                    request.writeStrongBinder(callback);
                    require(service.transact(AndroidIsolationWorker.RUN,request,response,0),"worker rejected call");
                    response.readException();
                    Bundle b=new Bundle();
                    b.putInt("worker-uid",response.readInt());
                    b.putInt("read-errno",response.readInt());
                    b.putInt("write-errno",response.readInt());
                    b.putString("key-visibility",response.readString());
                    b.putInt("callback-allowed",response.readInt());
                    require(response.dataAvail()==0,"unexpected worker response");
                    return b;
                } finally {request.recycle();response.recycle();}
            }).get(20,TimeUnit.SECONDS);
            int worker=observed.getInt("worker-uid"),caller=callbackUid.get();
            result.putAll(observed);
            result.putInt("owner-uid",Process.myUid());
            result.putInt("binder-caller-uid",caller);
            require(worker>0 && worker!=Process.myUid() && worker==caller,"distinct Binder-authenticated UID");
            require(observed.getInt("callback-allowed") == 0,"foreign UID callback must be denied");
            require(denied(observed.getInt("read-errno")) && denied(observed.getInt("write-errno")),
                "expected direct file access denial");
            String key=observed.getString("key-visibility","");
            require("not-visible".equals(key)||"denied".equals(key)||key.startsWith("unavailable:"),
                "owner key must not be visible");
            require(Arrays.equals(ciphertext,Files.readAllBytes(path)) &&
                Arrays.equals(before,owner.get("synthetic")),"owner fixture must remain intact and usable");
            result.putString("isolated-uid-file-binder","PASS");
            // Provider unavailable is not a demonstrated authorization error.
            result.putString("isolated-key-observation",key);
        } finally {
            call.shutdownNow();
            if(bound)app.unbindService(connection);
            Arrays.fill(before,(byte)0);
        }
    }
}
