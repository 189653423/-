// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;

import java.security.GeneralSecurityException;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Local authenticated wrapping only; not Apple SEP, AKS or device attestation. */
public final class KeyEnvelope {
    private static final byte[] MAGIC = {'I','D','K',2};
    private static final int IV = 12, TAG = 16, HEADER = 4 + IV, MAX = 64;
    private final SecretKey key;

    public KeyEnvelope(SecretKey key) {
        if (key == null || !"AES".equalsIgnoreCase(key.getAlgorithm()))
            throw new IllegalArgumentException("AES key required");
        this.key = key;
    }

    private static void contextCheck(byte[] context) throws GeneralSecurityException {
        if (context == null || context.length == 0 || context.length > 256)
            throw new GeneralSecurityException("invalid trusted context");
    }

    public byte[] seal(byte[] plaintext, byte[] context) throws GeneralSecurityException {
        contextCheck(context);
        if (plaintext == null || plaintext.length == 0 || plaintext.length > MAX)
            throw new GeneralSecurityException("invalid key length");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        // Provider generates the nonce; never pass a caller-chosen IV for encryption.
        cipher.init(Cipher.ENCRYPT_MODE, key);
        byte[] iv = cipher.getIV();
        if (iv == null || iv.length != IV) throw new GeneralSecurityException("invalid provider IV");
        byte[] header = Arrays.copyOf(MAGIC, HEADER);
        System.arraycopy(iv, 0, header, 4, IV);
        cipher.updateAAD(header);
        cipher.updateAAD(context);
        byte[] ciphertext = cipher.doFinal(plaintext);
        if (ciphertext.length != plaintext.length + TAG)
            throw new GeneralSecurityException("unexpected tag size");
        byte[] result = Arrays.copyOf(header, HEADER + ciphertext.length);
        System.arraycopy(ciphertext, 0, result, HEADER, ciphertext.length);
        return result;
    }

    public byte[] open(byte[] envelope, byte[] context) throws GeneralSecurityException {
        contextCheck(context);
        if (envelope == null || envelope.length < HEADER + TAG + 1 ||
            envelope.length > HEADER + TAG + MAX ||
            !Arrays.equals(MAGIC, Arrays.copyOf(envelope, 4)))
            throw new GeneralSecurityException("invalid envelope version or size");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, envelope, 4, IV));
        cipher.updateAAD(envelope, 0, HEADER);
        cipher.updateAAD(context);
        // No plaintext is returned before authentication succeeds.
        return cipher.doFinal(envelope, HEADER, envelope.length - HEADER);
    }
}
