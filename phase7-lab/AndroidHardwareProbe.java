// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.os.Build;
import android.os.Bundle;
import android.os.Process;
import android.system.ErrnoException;
import android.system.OsConstants;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.SecretKey;
import javax.crypto.SecretKeyFactory;

/** Device-only acceptance, synthetic records, dedicated package/UID. Never run in iDroid. */
public final class AndroidHardwareProbe extends Instrumentation {
    private static final String PACKAGE="dev.idroid.phase7.hardwareprobe";
    private static final String ALIAS="dev.idroid.phase7.local-wrap.v1";
    private static final byte[] FIXTURE={0x49,0x44,0x52,0x4f,0x49,0x44,0x2d,0x54,0x45,0x53,0x54};
    private static byte[] opaqueFixture() {
        byte[] key=new byte[32];
        Arrays.fill(key,(byte)0x3c);
        return key;
    }
    private static OpaqueKeyStore opaque(SecureRecordStore store) {
        return new OpaqueKeyStore(store,"hardware-probe");
    }
    private static void rejectOpaque(OpaqueKeyStore store,long bag,long cls,byte[] token) throws Exception {
        try {
            byte[] unexpected=store.unwrap(bag,cls,token);
            Arrays.fill(unexpected,(byte)0);
        } catch(IOException|GeneralSecurityException expected) {return;}
        throw new GeneralSecurityException("invalid opaque reference accepted");
    }
    private String mode;
    @Override public void onCreate(Bundle args) {
        super.onCreate(args);
        mode=args==null?"":args.getString("mode","");
        start();
    }
    private static void require(boolean value,String label) throws GeneralSecurityException {
        if(!value)throw new GeneralSecurityException(label);
    }
    private static KeyStore keys() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);return ks;
    }
    private static String hardwareLevel() throws Exception {
        SecretKey key=(SecretKey)keys().getKey(ALIAS,null);
        require(key!=null && key.getEncoded()==null && key.getFormat()==null,"nonexportable key");
        KeyInfo info=(KeyInfo)SecretKeyFactory.getInstance("AES","AndroidKeyStore").getKeySpec(key,KeyInfo.class);
        require(info.getKeySize()==256 && info.getOrigin()==KeyProperties.ORIGIN_GENERATED,"AES generated 256");
        if(Build.VERSION.SDK_INT>=31) {
            int level=info.getSecurityLevel();
            require(level==KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT ||
                level==KeyProperties.SECURITY_LEVEL_STRONGBOX,"TEE/StrongBox required");
            return level==KeyProperties.SECURITY_LEVEL_STRONGBOX?"StrongBox":"TEE";
        }
        require(info.isInsideSecureHardware(),"secure hardware required");
        return "hardware-pre-31";
    }
    private static Path directory(Context app) throws IOException {
        return app.getNoBackupFilesDir().getCanonicalFile().toPath()
                .resolve("idroid-private-v1").resolve("idroid-secure-v1");
    }
    private static void rejectTamper(SecureRecordStore store,String id) throws Exception {
        try { store.get(id); }
        catch(GeneralSecurityException expected) { return; }
        throw new GeneralSecurityException("tampered or transplanted record authenticated");
    }
    private static void initialize(Context app,Bundle result) throws Exception {
        require(!keys().containsAlias(ALIAS),"test package must be freshly installed");
        try {
            AndroidPrivateStore.openExisting(app);
            throw new GeneralSecurityException("empty store accepted");
        } catch(IOException expected) { /* no implicit initialization */ }
          catch(ErrnoException expected) { if(expected.errno!=OsConstants.ENOENT)throw expected; }
        require(!keys().containsAlias(ALIAS),"open created a key");
        SecureRecordStore store=AndroidPrivateStore.initialize(app);
        store.put("synthetic",FIXTURE);
        byte[] key=opaqueFixture();
        byte[] token=opaque(store).wrap(1,7,key);
        require(token.length==40,"opaque wrap ABI length");
        store.put("opaque-test-reference",token);
        require(Arrays.equals(key,opaque(store).unwrap(1,7,token)),"initial opaque reference");
        result.putString("opaque-initialize","PASS");
        store.put("init-pid",ByteBuffer.allocate(4).putInt(Process.myPid()).array());
        require(Arrays.equals(FIXTURE,store.get("synthetic")),"initial authenticated roundtrip");
        Path dir=directory(app);
        require(Files.getPosixFilePermissions(dir).equals(PosixFilePermissions.fromString("rwx------")),"private directory");
        Path file=dir.resolve("synthetic.key");
        require(Files.getPosixFilePermissions(file).equals(PosixFilePermissions.fromString("rw-------")),"private file");
        byte[] ciphertext=Files.readAllBytes(file);
        require(ciphertext.length==FIXTURE.length+32 && !Arrays.equals(ciphertext,FIXTURE),"encrypted record envelope");
        result.putString("hardware",hardwareLevel());
        result.putString("initialize","PASS");
    }
    private static void reopen(Context app,Bundle result) throws Exception {
        SecureRecordStore store=AndroidPrivateStore.openExisting(app);
        require(Arrays.equals(FIXTURE,store.get("synthetic")),"persisted fixture");
        require(ByteBuffer.wrap(store.get("init-pid")).getInt()!=Process.myPid(),"fresh process required");
        byte[] token=store.get("opaque-test-reference");
        OpaqueKeyStore keys=opaque(store);
        require(Arrays.equals(opaqueFixture(),keys.unwrap(1,7,token)),"persisted opaque reference");
        rejectOpaque(keys,2,7,token);
        rejectOpaque(keys,1,8,token);
        rejectOpaque(new OpaqueKeyStore(store,"foreign"),1,7,token);
        byte[] changed=token.clone();changed[changed.length-1]^=1;
        rejectOpaque(keys,1,7,changed);
        keys.retire(1,7,token);
        rejectOpaque(keys,1,7,token);
        store.remove("opaque-test-reference");
        result.putString("opaque-reopen-context-retire","PASS");
        Path dir=directory(app);
        Path file=dir.resolve("synthetic.key");
        byte[] original=Files.readAllBytes(file);
        byte[] bad=original.clone(); bad[bad.length-1]^=1;
        try {
            Files.write(file,bad);
            rejectTamper(store,"synthetic");
        } finally { Files.write(file,original); }
        require(Arrays.equals(FIXTURE,store.get("synthetic")),"restored fixture");
        store.put("other",new byte[]{7,8,9});
        Path other=dir.resolve("other.key");
        byte[] otherOriginal=Files.readAllBytes(other);
        try {
            Files.write(other,original);
            rejectTamper(store,"other");
        } finally { Files.write(other,otherOriginal); }
        require(Arrays.equals(new byte[]{7,8,9},store.get("other")),"record identity");
        store.remove("other");
        try {
            store.get("other");
            throw new GeneralSecurityException("deleted record available");
        } catch(IOException expected) { /* record gone */ }
        result.putString("hardware",hardwareLevel());
        result.putString("reopen-tamper-cross-record-delete","PASS");
    }
    private static void missingKey(Context app,Bundle result) throws Exception {
        // Destructive negative control in the dedicated test package only.
        SecureRecordStore store=AndroidPrivateStore.openExisting(app);
        require(Arrays.equals(FIXTURE,store.get("synthetic")),"existing test fixture required");
        keys().deleteEntry(ALIAS);
        try {
            AndroidPrivateStore.openExisting(app);
            throw new AssertionError("missing key accepted");
        } catch(GeneralSecurityException expected) { /* fail closed */ }
        require(!keys().containsAlias(ALIAS),"key regenerated during open");
        require(Files.isRegularFile(directory(app).resolve(".initialized")),"marker removed unexpectedly");
        result.putString("missing-key-no-regeneration","PASS");
    }
    static void execute(Context context,String mode,Bundle result) throws Exception {
        Context app=context.getApplicationContext();
        require(app!=null && PACKAGE.equals(app.getPackageName()) &&
            app.getApplicationInfo().uid==Process.myUid(),"dedicated test package/UID required");
        require(Build.VERSION.SDK_INT>=26,"API 26 required");
        result.putString("device",Build.MANUFACTURER+" "+Build.MODEL);
        result.putInt("android-api",Build.VERSION.SDK_INT);
        if("initialize".equals(mode))initialize(app,result);
        else if("isolation".equals(mode))AndroidIsolationProbe.run(app,result);
        else if("reopen".equals(mode))reopen(app,result);
        else if("missing-key".equals(mode))missingKey(app,result);
        else throw new GeneralSecurityException("explicit synthetic probe mode required");
        result.putString("scope","synthetic Android hardware and isolated worker only; not Apple SEP/AKS or full guest isolation");
    }
    @Override public void onStart() {
        Bundle result=new Bundle();
        try {
            require(PACKAGE.equals(getContext().getPackageName()),"dedicated instrumentation package required");
            execute(getTargetContext(),mode,result);
            finish(Activity.RESULT_OK,result);
        } catch(Exception | AssertionError failure) {
            result.putString("failure",failure.getClass().getName()+": "+failure.getMessage());
            finish(Activity.RESULT_CANCELED,result);
        }
    }
}
