// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import java.io.*;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.TimeUnit;
import javax.crypto.spec.SecretKeySpec;

/** Tests only disposable synthetic keys and records. No Apple data or Android hardware claims. */
public final class SecureRecordProcessTest {
    private static void check(boolean b) {
        if(!b) throw new AssertionError("record/process invariant failed");
    }
    private static byte[] record(int writer,int generation) {
        byte[] value=new byte[64];
        value[0]=(byte)writer;
        value[1]=(byte)(generation>>>8);
        value[2]=(byte)generation;
        for(int i=3;i<value.length;i++) value[i]=(byte)(writer*17+generation*31+i*7);
        return value;
    }
    private static void verify(byte[] value) {
        check(value.length==64);
        int writer=value[0]&255, generation=((value[1]&255)<<8)|(value[2]&255);
        check(writer<=3 && generation<=1024);
        check(Arrays.equals(value,record(writer,generation)));
    }
    private static SecureRecordStore store(Path root,byte[] key) throws Exception {
        return new SecureRecordStore(root,new KeyEnvelope(new SecretKeySpec(key,"AES")),"process-test");
    }
    private static void child(String[] args) throws Exception {
        Path root=Paths.get(args[1]);
        int id=Integer.parseInt(args[2]);
        byte[] key=new byte[32];
        new DataInputStream(System.in).readFully(key);
        SecureRecordStore s=store(root,key);
        Arrays.fill(key,(byte)0);
        Files.createFile(root.resolve("ready-"+id));
        long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(20);
        while(!Files.exists(root.resolve("start"))) {
            if(System.nanoTime()>end) throw new IOException("start timeout");
            Thread.sleep(5);
        }
        if(id==0) {
            for(int i=0;i<512;i++) {
                verify(s.get("item"));
                if(i%8==0) Thread.sleep(1);
            }
        } else {
            for(int i=1;i<=128;i++) {
                if(id!=3 && i==128) waitFile(root.resolve("writer-killed"));
                s.put("item",record(id,i));
                if(i==1) Files.createFile(root.resolve("wrote-"+id));
                if(id==3) Thread.sleep(10);
            }
        }
        System.out.println("PASS child="+id);
    }
    private static Process spawn(Path root,byte[] key,int id) throws Exception {
        Process p=new ProcessBuilder(Paths.get(System.getProperty("java.home"),"bin","java").toString(),
            "-cp",System.getProperty("java.class.path"),SecureRecordProcessTest.class.getName(),
            "child",root.toString(),Integer.toString(id)).inheritIO().redirectInput(ProcessBuilder.Redirect.PIPE).start();
        try(OutputStream out=p.getOutputStream()) { out.write(key); }
        return p;
    }
    private static void waitFile(Path p) throws Exception {
        long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(20);
        while(!Files.exists(p)) {
            if(System.nanoTime()>end) throw new IOException("child marker timeout");
            Thread.sleep(5);
        }
    }
    public static void main(String[] args) throws Exception {
        if(args.length!=0) { child(args); return; }
        Path root=Files.createTempDirectory("idroid-process-",PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        List<Process> children=new ArrayList<>();
        byte[] key=new byte[32];
        new SecureRandom().nextBytes(key);
        try {
            SecureRecordStore s=store(root,key);
            s.put("item",record(0,0));
            for(int id=0;id<=3;id++) children.add(spawn(root,key,id));
            for(int id=0;id<=3;id++) waitFile(root.resolve("ready-"+id));
            Files.createFile(root.resolve("start"));
            waitFile(root.resolve("wrote-3"));
            // Kill an active writer; timing relative to a particular fsync/rename is unspecified.
            children.get(3).destroyForcibly();
            check(children.get(3).waitFor(10,TimeUnit.SECONDS));
            Files.createFile(root.resolve("writer-killed"));
            for(int id=0;id<3;id++) {
                Process p=children.get(id);
                check(p.waitFor(30,TimeUnit.SECONDS) && p.exitValue()==0);
            }
            byte[] finalValue=store(root,key).get("item");
            verify(finalValue);
            // After both surviving writers finish, a fully committed final record remains.
            check((finalValue[0]==1 || finalValue[0]==2) && (finalValue[2]&255)==128 && finalValue[1]==0);
            byte[] disk=Files.readAllBytes(root.resolve("item.key"));
            check(disk.length==96 && !Arrays.equals(disk,finalValue));
            // An orphaned encrypted pending record cannot supersede the committed one.
            Files.write(root.resolve(".pending-orphan.key"),new KeyEnvelope(new SecretKeySpec(key,"AES")).seal(record(3,1024),
                "idroid-local-record-v1:process-test:item".getBytes(java.nio.charset.StandardCharsets.US_ASCII)));
            check(Arrays.equals(finalValue,store(root,key).get("item")));
            System.out.println("PASS: 256 complete concurrent writes, 512 authenticated cross-process reads, killed writer, reopen and orphan isolation");
        } finally {
            Arrays.fill(key,(byte)0);
            for(Process p:children) if(p.isAlive()) { p.destroyForcibly(); p.waitFor(10,TimeUnit.SECONDS); }
            try(java.util.stream.Stream<Path> paths=Files.walk(root)) {
                for(Path p:(Iterable<Path>)paths.sorted(Comparator.reverseOrder())::iterator) Files.deleteIfExists(p);
            }
        }
    }
}
