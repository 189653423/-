// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Comparator;
import javax.crypto.KeyGenerator;

public final class SecureRecordStoreTest {
    interface Attempt { void run() throws Exception; }
    static void reject(Attempt a) throws Exception {
        try { a.run(); } catch(IOException | GeneralSecurityException | IllegalArgumentException e) { return; }
        throw new AssertionError("unsafe input accepted");
    }
    static void check(boolean b) { if(!b)throw new AssertionError("check failed"); }
    public static void main(String[] args) throws Exception {
        Path root=Files.createTempDirectory("idroid-records-",PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        try {
            KeyGenerator g=KeyGenerator.getInstance("AES");g.init(256);
            javax.crypto.SecretKey key=g.generateKey();
            SecureRecordStore store=new SecureRecordStore(root,new KeyEnvelope(key),"profileA");
            SecureRandom rng=new SecureRandom();
            for(int i=0;i<256;i++) {
                byte[] value=new byte[1+i%64];rng.nextBytes(value);
                store.put("item",value);
                SecureRecordStore reopened=new SecureRecordStore(root,new KeyEnvelope(key),"profileA");
                check(Arrays.equals(value,reopened.get("item")));
                byte[] disk=Files.readAllBytes(root.resolve("item.key"));
                check(disk.length==32+value.length);
                Files.copy(root.resolve("item.key"),root.resolve("other.key"),java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                Files.setPosixFilePermissions(root.resolve("other.key"),PosixFilePermissions.fromString("rw-------"));
                reject(()->reopened.get("other"));
                reject(()->new SecureRecordStore(root,new KeyEnvelope(key),"profileB").get("item"));
                disk[disk.length-1]^=1;Files.write(root.resolve("other.key"),disk);
                reject(()->reopened.get("other"));
                reopened.remove("other");
                reject(()->reopened.get("other"));
            }
            reject(()->new SecureRecordStore(root,new KeyEnvelope(g.generateKey()),"profileA").get("item"));
            for(String s:new String[]{"../escape","/absolute",".","a/b","","a.key"})reject(()->store.get(s));
            Files.createSymbolicLink(root.resolve("link.key"),root.resolve("item.key"));
            reject(()->store.get("link"));
            reject(()->store.put("link",new byte[]{1}));
            reject(()->store.remove("link"));
            check(Files.isSymbolicLink(root.resolve("link.key")));
            byte[] original=store.get("item");
            Files.setPosixFilePermissions(root.resolve("item.key"),PosixFilePermissions.fromString("rw-r--r--"));
            reject(()->store.get("item"));
            reject(()->store.put("item",new byte[]{1}));
            reject(()->store.remove("item"));
            Files.setPosixFilePermissions(root.resolve("item.key"),PosixFilePermissions.fromString("rw-------"));
            Files.setPosixFilePermissions(root,PosixFilePermissions.fromString("rwxr-xr-x"));
            reject(()->new SecureRecordStore(root,new KeyEnvelope(key),"profileA"));
            reject(()->store.get("item"));
            reject(()->store.put("item",new byte[]{1}));
            reject(()->store.remove("item"));
            Files.setPosixFilePermissions(root,PosixFilePermissions.fromString("rwx------"));
            check(Arrays.equals(original,store.get("item")));
            Path live=Files.createDirectory(root.resolve("identity"),PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
            SecureRecordStore held=new SecureRecordStore(live,new KeyEnvelope(key),"profileA");
            held.put("item",original);
            check(Files.readAttributes(live,java.nio.file.attribute.BasicFileAttributes.class).fileKey()!=null);
            Path saved=Files.move(live,root.resolve("identity-old"));
            Files.createDirectory(live,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
            Files.copy(saved.resolve("item.key"),live.resolve("item.key"),java.nio.file.StandardCopyOption.COPY_ATTRIBUTES);
            reject(()->held.get("item"));
            reject(()->held.put("item",new byte[]{1}));
            reject(()->held.remove("item"));
            check(Arrays.equals(original,new SecureRecordStore(saved,new KeyEnvelope(key),"profileA").get("item")));
            check(Arrays.equals(original,new SecureRecordStore(live,new KeyEnvelope(key),"profileA").get("item")));
            store.remove("item");reject(()->store.get("item"));
            System.out.println("PASS: 256 atomic record replacements/reopens; 1024 context/delete rejections; symlink, permission and directory replacement rejection");
        } finally {
            try(java.util.stream.Stream<Path> paths=Files.walk(root)){
                for(Path p:(Iterable<Path>)paths.sorted(Comparator.reverseOrder())::iterator)Files.deleteIfExists(p);
            }
        }
    }
}
