// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import java.io.IOException;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.GeneralSecurityException;
import java.util.*;
import java.util.concurrent.*;
import javax.crypto.spec.SecretKeySpec;

public final class OpaqueKeyStoreTest {
    interface Checked { void run() throws Exception; }
    static void check(boolean ok) { if(!ok)throw new AssertionError("opaque wrapping regression"); }
    static void reject(Checked action) throws Exception {
        try {action.run();}catch(IOException|GeneralSecurityException expected){return;}
        throw new AssertionError("invalid operation accepted");
    }
    static void deleteTree(Path root) throws IOException {
        try(java.util.stream.Stream<Path> paths=Files.walk(root)){
            for(Path p:paths.sorted(Comparator.reverseOrder()).toArray(Path[]::new))Files.delete(p);
        }
    }
    public static void main(String[] args) throws Exception {
        Path dir=Files.createTempDirectory("idroid-opaque-",PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        ExecutorService pool=Executors.newFixedThreadPool(8);
        try {
            byte[] master=new byte[32];new java.security.SecureRandom().nextBytes(master);
            KeyEnvelope envelope=new KeyEnvelope(new SecretKeySpec(master,"AES"));
            SecureRecordStore records=new SecureRecordStore(dir,envelope,"test-profile");
            OpaqueKeyStore a=new OpaqueKeyStore(records,"fixture");
            OpaqueKeyStore b=new OpaqueKeyStore(new SecureRecordStore(dir,envelope,"test-profile"),"fixture");
            OpaqueKeyStore foreign=new OpaqueKeyStore(records,"foreign");
            for(int n=16;n<=64;n+=8){
                byte[] key=new byte[n];Arrays.fill(key,(byte)0x45);
                byte[] token=a.wrap(1,7,key);
                check(token.length==n+8 && Arrays.equals(key,b.unwrap(1,7,token)));
                reject(()->b.unwrap(2,7,token));reject(()->b.unwrap(1,8,token));
                reject(()->foreign.unwrap(1,7,token));
                for(int i=0;i<token.length;i++){
                    byte[] changed=token.clone();changed[i]^=1;
                    reject(()->a.unwrap(1,7,changed));
                }
                check(!Arrays.equals(token,a.wrap(1,7,key)));
                a.retire(1,7,token);reject(()->b.unwrap(1,7,token));
            }
            for(int n:new int[]{0,1,8,15,17,65,72})reject(()->a.wrap(1,7,new byte[n]));
            reject(()->a.wrap(0,7,new byte[16]));
            reject(()->a.wrap(1,-1,new byte[16]));
            reject(()->a.wrap(1,0x100000000L,new byte[16]));
            byte[] legacy=new byte[40];legacy[0]='I';legacy[1]='D';legacy[2]='K';legacy[3]='W';
            reject(()->a.unwrap(1,7,legacy));
            // Multiple independent instances may race; exactly one ID wins.
            List<Future<Boolean>> writes=new ArrayList<>();
            for(int i=0;i<32;i++){
                final byte v=(byte)i;
                writes.add(pool.submit(()->{
                    SecureRecordStore s=new SecureRecordStore(dir,envelope,"test-profile");
                    try{s.putNew("race",new byte[]{v});return true;}
                    catch(FileAlreadyExistsException expected){return false;}
                }));
            }
            int won=0,winner=-1;
            for(int i=0;i<writes.size();i++)if(writes.get(i).get()){won++;winner=i;}
            check(won==1 && records.get("race")[0]==(byte)winner);
            reject(()->records.putNew("race",new byte[]{99}));
            check(records.get("race")[0]==(byte)winner);
            List<Future<String>> refs=new ArrayList<>();
            for(int i=0;i<128;i++)refs.add(pool.submit(()->{
                byte[] key=new byte[32];
                byte[] token=a.wrap(9,4,key);
                check(Arrays.equals(key,b.unwrap(9,4,token)));
                return Base64.getEncoder().encodeToString(token);
            }));
            Set<String> unique=new HashSet<>();
            for(Future<String> f:refs)check(unique.add(f.get()));
            System.out.println("PASS: opaque wrap sizes, 336 token mutations, namespace/bag/class binding, retire, 32 immutable competing writers, 128 concurrent references");
        } finally {pool.shutdownNow();pool.awaitTermination(10,TimeUnit.SECONDS);deleteTree(dir);}
    }
}
