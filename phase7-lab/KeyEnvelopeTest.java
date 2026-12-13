// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.phase7;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import java.util.HashSet;
import javax.crypto.KeyGenerator;

public final class KeyEnvelopeTest {
    interface Attempt { void run() throws GeneralSecurityException; }
    static void reject(Attempt op) throws Exception {
        try { op.run(); } catch (GeneralSecurityException expected) { return; }
        throw new AssertionError("invalid envelope accepted");
    }
    static void check(boolean ok) { if (!ok) throw new AssertionError("assertion failed"); }
    public static void main(String[] args) throws Exception {
        KeyGenerator g = KeyGenerator.getInstance("AES"); g.init(256);
        javax.crypto.SecretKey key = g.generateKey();
        KeyEnvelope wrap = new KeyEnvelope(key), other = new KeyEnvelope(g.generateKey());
        byte[] ctx = "test-profile:class-A".getBytes(StandardCharsets.UTF_8);
        byte[] wrong = "test-profile:class-B".getBytes(StandardCharsets.UTF_8);
        HashSet<String> nonces = new HashSet<>(); SecureRandom random = new SecureRandom();
        for (int i = 0; i < 1000; i++) {
            byte[] data = new byte[1 + i % 64]; random.nextBytes(data);
            byte[] sealed = wrap.seal(data, ctx);
            check(nonces.add(Base64.getEncoder().encodeToString(Arrays.copyOfRange(sealed, 4, 16))));
            check(Arrays.equals(data, new KeyEnvelope(key).open(sealed, ctx)));
            reject(() -> wrap.open(sealed, wrong));
            reject(() -> other.open(sealed, ctx));
            for (int pos : new int[]{0, 4, 16, sealed.length - 1}) {
                byte[] bad = sealed.clone(); bad[pos] ^= 1;
                reject(() -> wrap.open(bad, ctx));
            }
            reject(() -> wrap.open(Arrays.copyOf(sealed, sealed.length - 1), ctx));
        }
        reject(() -> wrap.open(new byte[]{'I','D','K','W',0,0,0,0,1}, ctx));
        reject(() -> wrap.seal(new byte[0], ctx));
        reject(() -> wrap.seal(new byte[65], ctx));
        reject(() -> wrap.seal(new byte[1], new byte[0]));
        System.out.println("PASS: 1000 authenticated round trips; 7000 wrong-key/context/tamper/truncation rejections; 4 boundary rejections");
    }
}
