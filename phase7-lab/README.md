# Phase 7 — native Apple services compatibility lab

Baseline: 377144ce767a474bbb81c3d78aee9608b3eee2d4. This lab is deliberately not in the production materializer or APK. It neither claims to be an iPhone nor changes device identity, Apple trust, licensing, or DRM. The user approved all twelve functional goals recorded in PROJECT_STATE.md. Actual Apple authorization remains an external feasibility gate.

## First implementation
- `audit.py ROOT` compares the original and pruned launchd caches on a disposable root; reports registration only, never runtime acceptance.
- `KeyEnvelope.java` uses AES-GCM with provider-generated nonces and authenticated trusted context. Rejects old plaintext envelope, wrong context/key, tampering and truncated data. It is a primitive for later integration, not AKS, SEP, complete secure storage or caller authorization.
- `AndroidKeyProvider.java` is an unintegrated Android adapter. Requires hardware-backed AES-256, separate explicit creation vs reopening, no key export or software fallback. Actual Android SDK compilation and device tests pending.
- `PublicReachability.swift`: public HTTPS HEAD probe with default TLS validation, no redirect, credentials, cookies, identity override, or retries. `--self-test` does not use network. `--live-public` makes three requests. A valid HTTP response is transport-only, never an account or licensing PASS.
- `NativeServicesTests.swift`: real Security/CloudKit/StoreKit XCTest source, not a runnable Xcode project. Requires SDK, correctly signed owner-authorized app targets and explicit cloud/store opt-in. No purchases or real credentials in CI.

## Local verification
From phase7-lab:
```sh
python3 -m unittest -v test_audit.py
out=$(mktemp -d)
javac -Xlint:all -Werror -d "$out" KeyEnvelope.java KeyEnvelopeTest.java
java -cp "$out" dev.idroid.phase7.KeyEnvelopeTest
swiftc -parse-as-library -warnings-as-errors PublicReachability.swift -o "$out/public-probe"
"$out/public-probe" --self-test
swiftc -frontend -parse NativeServicesTests.swift
rm -rf "$out"
```
Executed on Linux x86_64: 12 inventory tests, two Java runs (2000 round trips, 14000 negative and 8 boundary checks), six offline Swift classifications and XCTest syntax parse. This is not guest execution, Android hardware validation, signature verification, nor a live server test.

## Next gates
1. Inspect actual firmware inventory and native public reachability on a disposable guest. No login.
2. Secure local storage using genuine hardware-backed keys, verify caller authorization, signature/entitlement validation, process/file isolation, authenticated migration, persistence and revocation. Test negative cases before any real credentials.
3. Enable minimum original Apple Account services on demand, only after security gates; manual authorized test of genuine login/2FA, persistence and sign-out. Stop on unsupported Apple trust; do not fabricate attestation.
4. App Store catalog, genuine permitted download/install/update/launch, official StoreKit sandbox of owned product; a local fixture or unencrypted IPA is not production App Store proof. No DRM circumvention.
5. CloudKit private development container roundtrip, iCloud Drive/photos/contacts sync with synthetic data on authorized clients, push via official provisioning; real server acknowledgments and cleanup.
6. Regressions: existing performance, network/media and UI tests on exact integrated revision; measure CPU/RAM on Vivo. No global weakening of security.

Official sources: https://support.apple.com/101555 ; https://developer.android.com/privacy-and-security/keystore ; https://developer.apple.com/documentation/security ; https://developer.apple.com/documentation/cloudkit/enabling-cloudkit-in-your-app ; https://developer.apple.com/documentation/storekit/testing-in-app-purchases-with-sandbox ; https://support.apple.com/guide/security/sec8a37b4cb2/web .
