// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;
import java.nio.file.attribute.UserPrincipal;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * Explicit lifecycle for one host-private store. The caller must exclusively
 * control the parent directory. All participating processes must use this
 * lifecycle for key initialization. No rollback protection or guest authorization.
 */
public final class PrivateStoreLifecycle {
    public interface Keys {
        KeyEnvelope createNew() throws Exception;
        KeyEnvelope openExisting() throws Exception;
    }
    private static final String DIR="idroid-secure-v1", LOCK="idroid-secure-v1.lock";
    // The marker is authenticated by the hardware-backed wrapping key. A
    // different valid AES key must not open even an otherwise empty store.
    // Old lab-only v1 plaintext markers fail closed; no automatic migration.
    private static final byte[] READY={'I','D','S',2};
    private static final byte[] MARKER_CONTEXT="idroid-local-store-marker-v2".getBytes(StandardCharsets.US_ASCII);
    private static final int ID_BYTES=16, MARKER_SIZE=4+12+4+ID_BYTES+16;

    private static String profile(byte[] identity) throws GeneralSecurityException {
        if(identity.length!=READY.length+ID_BYTES ||
            !Arrays.equals(READY,Arrays.copyOf(identity,READY.length)))
            throw new GeneralSecurityException("invalid authenticated store identity");
        StringBuilder s=new StringBuilder("store-");
        for(int i=READY.length;i<identity.length;i++) {
            int b=identity[i]&255;
            s.append(Character.forDigit(b>>>4,16)).append(Character.forDigit(b&15,16));
        }
        return s.toString();
    }

    private static byte[] readMarker(Path marker) throws IOException {
        try(FileChannel fd=FileChannel.open(marker,StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS)) {
            if(fd.size()!=MARKER_SIZE)throw new IOException("incomplete or incompatible store initialization");
            ByteBuffer b=ByteBuffer.allocate(MARKER_SIZE);
            while(b.hasRemaining())if(fd.read(b)<0)throw new IOException("truncated store marker");
            if(fd.read(ByteBuffer.allocate(1))!=-1)throw new IOException("store marker changed");
            return b.array();
        }
    }
    private final Path parent;
    private final UserPrincipal owner;
    private final Object parentKey;
    private final Keys keys;

    public PrivateStoreLifecycle(Path parent, Keys keys) throws IOException {
        if(keys==null)throw new IllegalArgumentException("key provider required");
        this.parent=parent.toAbsolutePath().normalize();
        this.owner=Files.getOwner(this.parent,LinkOption.NOFOLLOW_LINKS);
        this.keys=keys;
        this.parentKey=fileKey(this.parent);
        verifyParent();
    }
    private static Object fileKey(Path p) throws IOException {
        return Files.readAttributes(p,BasicFileAttributes.class,LinkOption.NOFOLLOW_LINKS).fileKey();
    }
    private static void sameIdentity(Path p,Object expected) throws IOException {
        if(expected!=null && !expected.equals(fileKey(p)))
            throw new IOException("private path identity changed");
    }
    private void verifyParent() throws IOException {
        privateDirectory(parent);
        if(!parent.toRealPath().equals(parent))
            throw new IOException("canonical private parent required");
        sameIdentity(parent,parentKey);
    }
    private void privateDirectory(Path p) throws IOException {
        if(!Files.isDirectory(p,LinkOption.NOFOLLOW_LINKS) ||
            !Files.getOwner(p,LinkOption.NOFOLLOW_LINKS).equals(owner) ||
            !Files.getPosixFilePermissions(p,LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rwx------")))
            throw new IOException("private directory required");
    }
    private void privateFile(Path p) throws IOException {
        if(!Files.isRegularFile(p,LinkOption.NOFOLLOW_LINKS) ||
            !Files.getOwner(p,LinkOption.NOFOLLOW_LINKS).equals(owner) ||
            !Files.getPosixFilePermissions(p,LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rw-------")))
            throw new IOException("private regular file required");
    }
    private static void syncDirectory(Path p) throws IOException {
        try(FileChannel fd=FileChannel.open(p,StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS)) {
            fd.force(true);
        }
    }
    private SecureRecordStore operate(boolean initialize) throws Exception {
        // Java file locks in one JVM can overlap; serialize all local lifecycle
        // callers as well as cooperating host processes.
        synchronized(PrivateStoreLifecycle.class) {
            verifyParent();
            Path lock=parent.resolve(LOCK);
            if(initialize) {
                try {
                    Files.createFile(lock,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
                } catch(FileAlreadyExistsException expected) { /* verify before use */ }
            }
            // Read/open must not create even a lock file, including after
            // incomplete initialization or deletion of a lifecycle lock.
            privateFile(lock);
            Object lockKey=fileKey(lock);
            try(FileChannel ch=FileChannel.open(lock,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS);
                FileLock held=ch.lock()) {
                if(!held.isValid())throw new IOException("lifecycle lock unavailable");
                verifyParent();
                privateFile(lock);
                sameIdentity(lock,lockKey);
                Path dir=parent.resolve(DIR);
                Path ready=dir.resolve(".initialized");
                if(initialize) {
                    // Existing or interrupted initialization is never retried by
                    // regenerating a key. Fail closed even if no record exists.
                    Files.createDirectory(dir,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
                    syncDirectory(parent);
                    privateDirectory(dir);
                    verifyParent();
                    sameIdentity(lock,lockKey);
                    KeyEnvelope envelope=keys.createNew();
                    byte[] identity=new byte[READY.length+ID_BYTES];
                    new SecureRandom().nextBytes(identity);
                    System.arraycopy(READY,0,identity,0,READY.length);
                    String profile=profile(identity);
                    byte[] marker=envelope.seal(identity,MARKER_CONTEXT);
                    if(marker.length!=MARKER_SIZE)throw new GeneralSecurityException("unexpected marker size");
                    SecureRecordStore store=new SecureRecordStore(dir,envelope,profile);
                    Files.createFile(ready,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
                    try(FileChannel fd=FileChannel.open(ready,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS)) {
                        ByteBuffer b=ByteBuffer.wrap(marker);
                        while(b.hasRemaining())fd.write(b);
                        fd.force(true);
                    }
                    syncDirectory(dir);
                    return store;
                }
                privateDirectory(dir);
                privateFile(ready);
                byte[] marker=readMarker(ready);
                // No createNew on any open failure, even for an empty store.
                verifyParent();
                sameIdentity(lock,lockKey);
                KeyEnvelope envelope=keys.openExisting();
                byte[] identity=envelope.open(marker,MARKER_CONTEXT);
                return new SecureRecordStore(dir,envelope,profile(identity));
            }
        }
    }
    public SecureRecordStore initialize() throws Exception { return operate(true); }
    public SecureRecordStore openExisting() throws Exception { return operate(false); }
}
