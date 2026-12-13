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

    public SecureRecordStore(Path directory, KeyEnvelope envelope, String profile) throws IOException {
        this.directory = Objects.requireNonNull(directory).toAbsolutePath().normalize();
        this.envelope = Objects.requireNonNull(envelope);
        this.profile = checkedName(profile);
        if (!Files.isDirectory(this.directory, LinkOption.NOFOLLOW_LINKS) ||
            !Files.getPosixFilePermissions(this.directory, LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rwx------")))
            throw new IOException("private host directory required");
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
        try (FileChannel dir = FileChannel.open(directory, StandardOpenOption.READ)) { dir.force(true); }
    }
    public synchronized void put(String id, byte[] value) throws IOException, GeneralSecurityException {
        Path target = path(id);
        byte[] sealed = envelope.seal(value, context(id));
        // Never fall back to a non-atomic replacement or write plaintext to disk.
        Path tmp = Files.createTempFile(directory, ".pending-", ".key", PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
        try {
            try (FileChannel file = FileChannel.open(tmp, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                ByteBuffer b = ByteBuffer.wrap(sealed);
                while (b.hasRemaining()) file.write(b);
                file.force(true);
            }
            Files.move(tmp, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            syncDirectory();
        } finally { Files.deleteIfExists(tmp); }
    }
    public synchronized byte[] get(String id) throws IOException, GeneralSecurityException {
        Path target = path(id);
        if (!Files.isRegularFile(target, LinkOption.NOFOLLOW_LINKS)) throw new IOException("record unavailable");
        if (!Files.getPosixFilePermissions(target, LinkOption.NOFOLLOW_LINKS)
                .equals(PosixFilePermissions.fromString("rw-------"))) throw new IOException("unsafe record permissions");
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
        Files.delete(path(id));
        syncDirectory();
    }
}
