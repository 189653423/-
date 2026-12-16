// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.PosixFilePermissions;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.UserPrincipal;
import java.security.GeneralSecurityException;
import java.util.Objects;

/** Host-private storage primitive, not guest authorization or an AKS implementation.
 * Directory must be owned and exclusively controlled by the trusted host process.
 * No rollback protection: an older authenticated record can still be replayed.
 */
public final class SecureRecordStore {
    private static final int MAX_ENVELOPE = 96;
    private final Path directory;
    private final KeyEnvelope envelope;
    private final String profile;
    private final UserPrincipal owner;
    private final Object directoryKey;

    public SecureRecordStore(Path directory, KeyEnvelope envelope, String profile) throws IOException {
        this.directory = Objects.requireNonNull(directory).toAbsolutePath().normalize();
        this.envelope = Objects.requireNonNull(envelope);
        this.profile = checkedName(profile);
        this.owner = Files.getOwner(this.directory, LinkOption.NOFOLLOW_LINKS);
        this.directoryKey = Files.readAttributes(this.directory,BasicFileAttributes.class,LinkOption.NOFOLLOW_LINKS).fileKey();
        verifyDirectory();
    }
    private void verifyDirectory() throws IOException {
        BasicFileAttributes current=Files.readAttributes(directory,BasicFileAttributes.class,LinkOption.NOFOLLOW_LINKS);
        if (!current.isDirectory() || !directory.toRealPath().equals(directory) ||
            !Files.getOwner(directory,LinkOption.NOFOLLOW_LINKS).equals(owner) ||
            !Files.getPosixFilePermissions(directory,LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rwx------")) ||
            (directoryKey!=null && !directoryKey.equals(current.fileKey())))
            throw new IOException("private host directory changed or unavailable");
    }
    private void verifyRecord(Path target) throws IOException {
        if (!Files.isRegularFile(target, LinkOption.NOFOLLOW_LINKS) ||
            !Files.getOwner(target,LinkOption.NOFOLLOW_LINKS).equals(owner) ||
            !Files.getPosixFilePermissions(target,LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rw-------")))
            throw new IOException("private regular record required");
    }
    private static String checkedName(String s) {
        if (s == null || !s.matches("[A-Za-z0-9_-]{1,64}"))
            throw new IllegalArgumentException("invalid record/profile identifier");
        return s;
    }
    private byte[] context(String id) {
        return ("idroid-local-record-v1:" + profile + ":" + checkedName(id)).getBytes(StandardCharsets.US_ASCII);
    }
    private Path path(String id) { return directory.resolve(checkedName(id) + ".key"); }
    private void syncDirectory() throws IOException {
        verifyDirectory();
        try (FileChannel dir = FileChannel.open(directory, StandardOpenOption.READ,LinkOption.NOFOLLOW_LINKS)) { dir.force(true); }
    }
    public synchronized void put(String id, byte[] value) throws IOException, GeneralSecurityException {
        publish(id,value,false);
    }
    /** Immutable publication: a second writer may never replace an existing ID. */
    public synchronized void putNew(String id, byte[] value) throws IOException, GeneralSecurityException {
        publish(id,value,true);
    }
    private void publish(String id, byte[] value, boolean exclusive) throws IOException, GeneralSecurityException {
        Path target = path(id);
        verifyDirectory();
        // Atomic replacement must not silently overwrite an unsafe entry.
        if(Files.exists(target,LinkOption.NOFOLLOW_LINKS))verifyRecord(target);
        byte[] sealed = envelope.seal(value, context(id));
        // Never fall back to a non-atomic replacement or write plaintext to disk.
        Path tmp = Files.createTempFile(directory, ".pending-", ".key", PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
        try {
            try (FileChannel file = FileChannel.open(tmp, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                ByteBuffer b = ByteBuffer.wrap(sealed);
                while (b.hasRemaining()) file.write(b);
                file.force(true);
            }
            verifyDirectory();
            if(Files.exists(target,LinkOption.NOFOLLOW_LINKS))verifyRecord(target);
            if(exclusive) {
                // Atomic no-replace publication on the same filesystem.
                // ATOMIC_MOVE alone may overwrite an existing target.
                Files.createLink(target,tmp);
                Files.delete(tmp);
            } else {
                Files.move(tmp, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            }
            syncDirectory();
        } finally { Files.deleteIfExists(tmp); }
    }
    public synchronized byte[] get(String id) throws IOException, GeneralSecurityException {
        Path target = path(id);
        verifyDirectory();
        verifyRecord(target);
        try (FileChannel file = FileChannel.open(target, StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS)) {
            long size = file.size();
            if (size < 33 || size > MAX_ENVELOPE) throw new IOException("invalid record size");
            ByteBuffer b = ByteBuffer.allocate((int)size);
            while (b.hasRemaining()) if (file.read(b) < 0) throw new IOException("truncated record");
            if (file.read(ByteBuffer.allocate(1)) != -1) throw new IOException("record changed");
            return envelope.open(b.array(), context(id));
        }
    }
    public synchronized void remove(String id) throws IOException {
        Path target=path(id);
        verifyDirectory();
        verifyRecord(target);
        Files.delete(target);
        syncDirectory();
    }
}
