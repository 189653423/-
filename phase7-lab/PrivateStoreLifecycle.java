// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;
import java.nio.file.attribute.UserPrincipal;
import java.security.GeneralSecurityException;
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
    private static final byte[] READY={'I','D','S',1};
    private final Path parent;
    private final UserPrincipal owner;
    private final Keys keys;

    public PrivateStoreLifecycle(Path parent, Keys keys) throws IOException {
        if(keys==null)throw new IllegalArgumentException("key provider required");
        this.parent=parent.toAbsolutePath().normalize();
        this.owner=Files.getOwner(this.parent,LinkOption.NOFOLLOW_LINKS);
        this.keys=keys;
        privateDirectory(this.parent);
        if(!this.parent.toRealPath().equals(this.parent))
            throw new IOException("canonical private parent required");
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
            privateDirectory(parent);
            Path lock=parent.resolve(LOCK);
            try {
                Files.createFile(lock,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
            } catch(FileAlreadyExistsException expected) { /* verify before use */ }
            privateFile(lock);
            try(FileChannel ch=FileChannel.open(lock,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS);
                FileLock held=ch.lock()) {
                if(!held.isValid())throw new IOException("lifecycle lock unavailable");
                privateDirectory(parent);
                privateFile(lock);
                Path dir=parent.resolve(DIR);
                Path ready=dir.resolve(".initialized");
                if(initialize) {
                    // Existing or interrupted initialization is never retried by
                    // regenerating a key. Fail closed even if no record exists.
                    Files.createDirectory(dir,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
                    syncDirectory(parent);
                    privateDirectory(dir);
                    KeyEnvelope envelope=keys.createNew();
                    SecureRecordStore store=new SecureRecordStore(dir,envelope,"local-v1");
                    Files.createFile(ready,PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
                    try(FileChannel fd=FileChannel.open(ready,StandardOpenOption.WRITE,LinkOption.NOFOLLOW_LINKS)) {
                        ByteBuffer b=ByteBuffer.wrap(READY);
                        while(b.hasRemaining())fd.write(b);
                        fd.force(true);
                    }
                    syncDirectory(dir);
                    return store;
                }
                privateDirectory(dir);
                privateFile(ready);
                if(Files.size(ready)!=READY.length || !Arrays.equals(Files.readAllBytes(ready),READY))
                    throw new GeneralSecurityException("incomplete or incompatible store initialization");
                // No createNew on an open failure, even for an empty store.
                return new SecureRecordStore(dir,keys.openExisting(),"local-v1");
            }
        }
    }
    public SecureRecordStore initialize() throws Exception { return operate(true); }
    public SecureRecordStore openExisting() throws Exception { return operate(false); }
}
