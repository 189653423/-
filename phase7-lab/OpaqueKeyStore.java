// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Objects;

/**
 * Experimental host-only opaque wrapping reference. Preserves n+8 byte
 * capacity for supported key lengths without putting key bytes in the reference.
 * This is a stateful local format, NOT Apple's AKS/SEP format or authorization.
 * A trusted caller supplies the namespace, persistent bag identity and class.
 * Do not expose this API to guest IPC or use real Apple credentials.
 */
public final class OpaqueKeyStore {
    private static final byte[] DOMAIN="idroid-opaque-wrap-v1".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] MAGIC={'I','D','O',1};
    private final SecureRecordStore records;
    private final byte[] namespace;
    private final SecureRandom random=new SecureRandom();

    public OpaqueKeyStore(SecureRecordStore records,String namespace) {
        this.records=Objects.requireNonNull(records);
        if(namespace==null || !namespace.matches("[A-Za-z0-9_-]{1,64}"))
            throw new IllegalArgumentException("trusted namespace required");
        this.namespace=namespace.getBytes(StandardCharsets.US_ASCII);
    }

    private static boolean supported(int length) {
        return length>=16 && length<=64 && length%8==0;
    }
    private static void context(long bag,long keyClass) throws GeneralSecurityException {
        if(bag<=0 || keyClass<0 || keyClass>0xffffffffL)
            throw new GeneralSecurityException("invalid trusted bag or class");
    }
    private String recordId(long bag,long keyClass,byte[] token) throws GeneralSecurityException {
        context(bag,keyClass);
        if(token==null || !supported(token.length-8))
            throw new GeneralSecurityException("invalid opaque reference size");
        for(int i=0;i<MAGIC.length;i++)if(token[i]!=MAGIC[i])
            throw new GeneralSecurityException("invalid opaque reference format");
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        digest.update(DOMAIN);
        digest.update(ByteBuffer.allocate(4).putInt(namespace.length).array());
        digest.update(namespace);
        digest.update(ByteBuffer.allocate(12).putLong(bag).putInt((int)keyClass).array());
        byte[] hash=digest.digest(token);
        StringBuilder id=new StringBuilder(64);
        for(byte b:hash) {
            id.append(Character.forDigit((b&255)>>>4,16));
            id.append(Character.forDigit(b&15,16));
        }
        return id.toString();
    }
    public byte[] wrap(long bag,long keyClass,byte[] key) throws IOException,GeneralSecurityException {
        context(bag,keyClass);
        if(key==null || !supported(key.length))
            throw new GeneralSecurityException("unsupported key size");
        for(int attempt=0;attempt<4;attempt++) {
            byte[] token=new byte[key.length+8];
            random.nextBytes(token);
            System.arraycopy(MAGIC,0,token,0,MAGIC.length);
            try {
                records.putNew(recordId(bag,keyClass,token),key);
                return token;
            } catch(FileAlreadyExistsException collision) {
                // A reference collision must never overwrite an existing key.
            }
        }
        throw new GeneralSecurityException("cannot allocate unique opaque reference");
    }
    public byte[] unwrap(long bag,long keyClass,byte[] token) throws IOException,GeneralSecurityException {
        byte[] snapshot=token==null?null:token.clone();
        byte[] value=records.get(recordId(bag,keyClass,snapshot));
        if(value.length!=snapshot.length-8) {
            java.util.Arrays.fill(value,(byte)0);
            throw new GeneralSecurityException("invalid wrapped key length");
        }
        return value;
    }
    /** Explicit trusted-host retirement only. Not protection against disk rollback. */
    public void retire(long bag,long keyClass,byte[] token) throws IOException,GeneralSecurityException {
        records.remove(recordId(bag,keyClass,token==null?null:token.clone()));
    }
}
