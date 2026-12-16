# Physical Android hardware acceptance (synthetic only)

This is a separate package (dev.idroid.phase7.hardwareprobe), with no network
permissions and no backup. It is not the iDroid app, an Apple ID client, an AKS
implementation, or evidence of hostile guest isolation. Never run this probe
in the real application's UID. Do not copy real credentials into it.

The CI workflow phase7-hardware-probe compiles against the actual Android SDK and packages a disposable, separately signed probe APK. It does not execute the probe on a device or build iDroid.

When physical-device testing is authorized, use Android SDK 35, JDK 21, the
installed Android build-tools directory, and adb on a trusted host. The optional
test-only build helper never reads or uses iDroid's production signing key.

    export ANDROID_HOME=/absolute/path/to/android-sdk
    export ANDROID_BUILD_TOOLS=/absolute/path/to/android-sdk/build-tools/35.0.0
    bash phase7-lab/build_hardware_probe.sh /absolute/path/idroid-hardware-probe.apk

Use a fresh install of the disposable test package, not the existing iDroid app:

    adb install /absolute/path/idroid-hardware-probe.apk
    adb shell am instrument -w -e mode initialize dev.idroid.phase7.hardwareprobe/dev.idroid.phase7.AndroidHardwareProbe
    adb shell am instrument -w -e mode isolation dev.idroid.phase7.hardwareprobe/dev.idroid.phase7.AndroidHardwareProbe
    adb shell am force-stop dev.idroid.phase7.hardwareprobe
    adb shell am instrument -w -e mode reopen dev.idroid.phase7.hardwareprobe/dev.idroid.phase7.AndroidHardwareProbe
    adb shell am force-stop dev.idroid.phase7.hardwareprobe
    adb shell am instrument -w -e mode missing-key dev.idroid.phase7.hardwareprobe/dev.idroid.phase7.AndroidHardwareProbe

Record each command's raw instrumentation result, Android OS/API and test device
model. Require INSTRUMENTATION_CODE: -1 and the exact markers:
- initialize=PASS, opaque-initialize=PASS and hardware=TEE or StrongBox (hardware-pre-31 on API 26–30)
- isolated-uid-file-binder=PASS, distinct owner/worker UID and Binder caller UID equal to worker UID, read and write errno EACCES or EPERM, and key-visibility observation
- reopen-tamper-cross-record-delete=PASS, opaque-reopen-context-retire=PASS and hardware marker
- missing-key-no-regeneration=PASS

An exception, missing marker, or any other result is failure, not a software-key
fallback. The missing-key stage deliberately removes only the synthetic test
package's key after prior checks and does not regenerate it. Uninstall only the
disposable probe afterwards:

    adb uninstall dev.idroid.phase7.hardwareprobe

No hardware attestation, Apple SEP, rollback resistance, or real credential
isolation is proven by this test. Never enable Apple account login on its basis
alone.

Opaque references exercise the original key-length-plus-eight capacity with
synthetic 32-byte input, fresh-process reopen, wrong bag/class/namespace,
reference mutation and retirement. The format is local and stateful, not
Apple-compatible ciphertext. No guest IPC is exposed by this adapter.

## Phone-only device run

Download the `idroid-hardware-probe` CI artifact, unpack the single APK and install it as a separate application. Do not remove iDroid or enter personal information. Open the probe, run buttons 1 and 2, then button 3 to end only the probe process. Reopen the probe and run button 4, then optionally 5 for the synthetic missing-key test. Copy the full report. Repeating the entire sequence requires removing only this disposable test package and reinstalling it. Each CI build has a fresh disposable signing key; it is not an update to iDroid.

The non-exported isolated worker has no application permissions. It receives only the path and alias of a synthetic fixture, not secret bytes or a wrapping capability. Binder-authenticated identity must differ from the owner, the owner's dummy callback must deny the foreign UID, and both direct opens must fail with permission errors. The owner checks that its fixture is still usable and unchanged. An unavailable isolated Keystore provider is recorded separately from an explicit denial: it is not proof of key authorization. This demonstrates one platform isolation boundary if actually executed, not migration of iDroid's native kernel, firmware filesystem, or guest IPC into that boundary.
