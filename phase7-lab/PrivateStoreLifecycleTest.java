// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.GeneralSecurityException;
import java.util.Arrays;
import java.util.Comparator;
import java.util.concurrent.*;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;

public final class PrivateStoreLifecycleTest {
    private interface Attempt { void run() throws Exception; }
    private static void check(boolean b) { if(!b)throw new AssertionError("lifecycle invariant failed"); }
    private static void reject(Attempt a) throws Exception {
        try { a.run(); } catch(IOException | GeneralSecurityException expected) { return; }
        throw new AssertionError("unsafe lifecycle accepted");
    }
    private static final class TestKeys implements PrivateStoreLifecycle.Keys {
        SecretKey key;
        int creates, opens;
        boolean failCreate;
        public KeyEnvelope createNew() throws Exception {
            creates++;
            if(failCreate || key!=null)throw new GeneralSecurityException("creation denied");
            KeyGenerator g=KeyGenerator.getInstance("AES");g.init(256);key=g.generateKey();
            return new KeyEnvelope(key);
        }
        public KeyEnvelope openExisting() throws Exception {
            opens++;
            if(key==null)throw new GeneralSecurityException("key missing");
            return new KeyEnvelope(key);
        }
    }
    private static Path sub(Path root,String name) throws IOException {
        return Files.createDirectory(root.resolve(name),PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
    }
    public static void main(String[] args) throws Exception {
        Path root=Files.createTempDirectory("idroid-lifecycle-",PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------"))).toRealPath();
        try {
            Path normal=sub(root,"normal");
            TestKeys keys=new TestKeys();
            PrivateStoreLifecycle lifecycle=new PrivateStoreLifecycle(normal,keys);
            reject(()->lifecycle.openExisting());
            check(keys.creates==0 && keys.opens==0);
            check(!Files.exists(normal.resolve("idroid-secure-v1.lock"),LinkOption.NOFOLLOW_LINKS));
            check(!Files.exists(normal.resolve("idroid-secure-v1"),LinkOption.NOFOLLOW_LINKS));
            byte[] value={2,4,8,16};
            lifecycle.initialize().put("synthetic",value);
            check(keys.creates==1);
            reject(()->lifecycle.initialize());
            check(keys.creates==1);
            check(Arrays.equals(value,new PrivateStoreLifecycle(normal,keys).openExisting().get("synthetic")));
            Path lock=normal.resolve("idroid-secure-v1.lock");
            Path savedLock=Files.move(lock,normal.resolve("saved.lock"));
            int opensBefore=keys.opens;
            try {
                reject(()->lifecycle.openExisting());
                check(!Files.exists(lock,LinkOption.NOFOLLOW_LINKS));
                check(keys.creates==1 && keys.opens==opensBefore);
            } finally { Files.move(savedLock,lock); }
            check(Arrays.equals(value,lifecycle.openExisting().get("synthetic")));
            SecretKey saved=keys.key;
            keys.key=null;
            reject(()->lifecycle.openExisting());
            check(keys.creates==1);
            keys.key=saved;
            // A correctly formatted but different key must fail at open,
            // not after the first secret has already been overwritten.
            KeyGenerator wrong=KeyGenerator.getInstance("AES");wrong.init(256);
            keys.key=wrong.generateKey();
            reject(()->lifecycle.openExisting());
            check(keys.creates==1);
            keys.key=saved;
            Path marker=normal.resolve("idroid-secure-v1/.initialized");
            byte[] authentic=Files.readAllBytes(marker);
            check(authentic.length==52);
            int mutations=0;
            for(int i=0;i<authentic.length;i++) {
                byte[] bad=authentic.clone();bad[i]^=1;
                Files.write(marker,bad);
                reject(()->lifecycle.openExisting());
                mutations++;
            }
            Files.write(marker,authentic);
            check(Arrays.equals(value,lifecycle.openExisting().get("synthetic")));
            // Even when two stores use the same test key, records are bound
            // to their individually generated store identities.
            Path other=sub(root,"other");
            TestKeys reused=new TestKeys();
            PrivateStoreLifecycle secondStore=new PrivateStoreLifecycle(other,new PrivateStoreLifecycle.Keys() {
                public KeyEnvelope createNew() throws Exception { reused.creates++;return new KeyEnvelope(saved); }
                public KeyEnvelope openExisting() throws Exception { reused.opens++;return new KeyEnvelope(saved); }
            });
            secondStore.initialize();
            Path record=normal.resolve("idroid-secure-v1/synthetic.key");
            Path foreign=other.resolve("idroid-secure-v1/synthetic.key");
            Files.copy(record,foreign,StandardCopyOption.COPY_ATTRIBUTES);
            reject(()->secondStore.openExisting().get("synthetic"));
            check(reused.creates==1);
            secondStore.openExisting().put("synthetic",value);
            check(Arrays.equals(value,secondStore.openExisting().get("synthetic")));
            // Replacing an entire authenticated snapshot is outside this
            // mechanism's guarantee; only independent record copies tested.
            Files.write(marker,new byte[]{'I','D','S',1});
            reject(()->lifecycle.openExisting());
            check(keys.creates==1);
            System.out.println("PASS: "+mutations+" authenticated marker mutations, wrong key, cross-store record rejection, legacy marker rejection");
            Files.write(marker,new byte[]{1,2});
            int opens=keys.opens;
            reject(()->lifecycle.openExisting());
            check(keys.opens==opens && keys.creates==1);
            Path interrupted=sub(root,"interrupted");
            TestKeys broken=new TestKeys();broken.failCreate=true;
            PrivateStoreLifecycle crash=new PrivateStoreLifecycle(interrupted,broken);
            reject(()->crash.initialize());
            broken.failCreate=false;
            reject(()->crash.initialize());
            reject(()->crash.openExisting());
            check(broken.creates==1 && broken.opens==0);
            Path symlink=sub(root,"symlink");
            TestKeys linkKeys=new TestKeys();
            Files.createSymbolicLink(symlink.resolve("idroid-secure-v1.lock"),normal.resolve("idroid-secure-v1.lock"));
            reject(()->new PrivateStoreLifecycle(symlink,linkKeys).initialize());
            check(linkKeys.creates==0);
            Path permissions=sub(root,"permissions");
            Files.setPosixFilePermissions(permissions,PosixFilePermissions.fromString("rwxr-xr-x"));
            reject(()->new PrivateStoreLifecycle(permissions,linkKeys));
            // An already constructed lifecycle must not create keys or
            // lock files in a replacement directory with identical mode.
            Path original=sub(root,"identity");
            check(Files.readAttributes(original,java.nio.file.attribute.BasicFileAttributes.class).fileKey()!=null);
            TestKeys identityKeys=new TestKeys();
            PrivateStoreLifecycle pinned=new PrivateStoreLifecycle(original,identityKeys);
            Path displaced=Files.move(original,root.resolve("identity-old"));
            sub(root,"identity");
            reject(()->pinned.initialize());
            reject(()->pinned.openExisting());
            check(identityKeys.creates==0 && identityKeys.opens==0);
            check(!Files.exists(original.resolve("idroid-secure-v1.lock"),LinkOption.NOFOLLOW_LINKS));
            Files.delete(original);
            Files.createSymbolicLink(original,displaced);
            reject(()->pinned.initialize());
            reject(()->pinned.openExisting());
            check(identityKeys.creates==0 && identityKeys.opens==0);
            Files.delete(original);
            Files.move(displaced,original);
            pinned.initialize().put("synthetic",value);
            check(Arrays.equals(value,pinned.openExisting().get("synthetic")));
            System.out.println("PASS: parent replacement and symlink rejection before lock creation or key access");
            Path concurrent=sub(root,"concurrent");
            TestKeys shared=new TestKeys();
            ExecutorService pool=Executors.newFixedThreadPool(2);
            try {
                Callable<Boolean> attempt=()->{
                    try { new PrivateStoreLifecycle(concurrent,shared).initialize(); return true; }
                    catch(FileAlreadyExistsException expected) { return false; }
                };
                Future<Boolean> first=pool.submit(attempt),second=pool.submit(attempt);
                check(first.get(15,TimeUnit.SECONDS)!=second.get(15,TimeUnit.SECONDS));
                check(shared.creates==1);
                new PrivateStoreLifecycle(concurrent,shared).openExisting().put("item",value);
                check(Arrays.equals(value,new PrivateStoreLifecycle(concurrent,shared).openExisting().get("item")));
            } finally { pool.shutdownNow(); }
            System.out.println("PASS: explicit initialization, no regeneration on failed open, interrupted initialization, marker and lock rejection, concurrent initialization and reopen");
        } finally {
            try(java.util.stream.Stream<Path> paths=Files.walk(root)) {
                for(Path p:(Iterable<Path>)paths.sorted(Comparator.reverseOrder())::iterator)Files.deleteIfExists(p);
            }
        }
    }
}
