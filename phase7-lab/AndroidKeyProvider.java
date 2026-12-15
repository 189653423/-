// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.SecretKeyFactory;

/** Experimental Android adapter. Not wired to guest services. No exported key or software fallback. */
public final class AndroidKeyProvider {
    private static final String PROVIDER = "AndroidKeyStore";
    private static final String ALIAS = "dev.idroid.phase7.local-wrap.v1";
    private static KeyStore store() throws Exception {
        KeyStore ks = KeyStore.getInstance(PROVIDER); ks.load(null); return ks;
    }
    private static KeyEnvelope verified(SecretKey key) throws GeneralSecurityException {
        if (key == null || !"AES".equalsIgnoreCase(key.getAlgorithm()))
            throw new GeneralSecurityException("local key absent or incompatible");
        KeyInfo info = (KeyInfo) SecretKeyFactory.getInstance("AES", PROVIDER).getKeySpec(key, KeyInfo.class);
        boolean hardware;
        if (Build.VERSION.SDK_INT >= 31) {
            int level = info.getSecurityLevel();
            hardware = level == KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT ||
                       level == KeyProperties.SECURITY_LEVEL_STRONGBOX;
        } else { hardware = info.isInsideSecureHardware(); }
        if (!hardware || info.getKeySize() != 256)
            throw new GeneralSecurityException("hardware-backed AES-256 unavailable");
        // Refuse an existing alias with broader or incompatible authorization.
        // Do not silently regenerate, import, or downgrade a key on failure.
        if (info.getOrigin() != KeyProperties.ORIGIN_GENERATED ||
            info.getPurposes() != (KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT) ||
            !Arrays.equals(info.getBlockModes(), new String[]{KeyProperties.BLOCK_MODE_GCM}) ||
            !Arrays.equals(info.getEncryptionPaddings(), new String[]{KeyProperties.ENCRYPTION_PADDING_NONE}))
            throw new GeneralSecurityException("local key authorization mismatch");
        // Hardware-backed local keys must not be exportable through JCA.
        byte[] encoded=key.getEncoded();
        if (encoded != null) {
            Arrays.fill(encoded,(byte)0);
            throw new GeneralSecurityException("exportable local key rejected");
        }
        if (key.getFormat()!=null)
            throw new GeneralSecurityException("unexpected local key export format");
        return new KeyEnvelope(key);
    }
    // Invoke only on explicit initialization of an empty local store. Never on read failure.
    public static synchronized KeyEnvelope createNew() throws Exception {
        if (store().containsAlias(ALIAS)) throw new GeneralSecurityException("key already exists");
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER);
        g.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build());
        return verified(g.generateKey());
    }
    public static synchronized KeyEnvelope openExisting() throws Exception {
        return verified((SecretKey) store().getKey(ALIAS, null));
    }
    private AndroidKeyProvider() {}
}
