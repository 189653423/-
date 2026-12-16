#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds ONLY a separate, disposable hardware probe, never the iDroid APK.
set -euo pipefail
lab="$(cd "$(dirname "$0")" && pwd)"
sdk="${ANDROID_HOME:?Android SDK required}"
tools="${ANDROID_BUILD_TOOLS:?Set ANDROID_BUILD_TOOLS to the installed build-tools directory}"
out="${1:?Specify absolute output path for the disposable probe APK}"
[[ "$out" == /* && "$out" == */idroid-hardware-probe.apk && ! -e "$out" ]]
jar="$sdk/platforms/android-35/android.jar"
test -s "$jar"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/classes" "$work/dex"
sources=(KeyEnvelope.java SecureRecordStore.java PrivateStoreLifecycle.java PrivateStoreRootPolicy.java AndroidKeyProvider.java AndroidPrivateStore.java OpaqueKeyStore.java AndroidIsolationWorker.java AndroidIsolationProbe.java AndroidProbeActivity.java AndroidHardwareProbe.java)
cd "$lab"
javac --release 8 -Xlint:all,-options,-deprecation -Werror -cp "$jar" -d "$work/classes" "${sources[@]}"
mapfile -d '' classes < <(find "$work/classes" -name '*.class' -print0)
"$tools/d8" --min-api 26 --lib "$jar" --output "$work/dex" "${classes[@]}"
"$tools/aapt2" link -I "$jar" --manifest "$lab/hardware-probe-manifest.xml" -o "$work/base.apk"
(cd "$work/dex"; zip -q "$work/base.apk" classes*.dex)
"$tools/zipalign" -f 4 "$work/base.apk" "$work/aligned.apk"
# One-off test signing material; never load or touch the project's signing key.
keytool -genkeypair -keystore "$work/test.jks" -storepass disposable-test -keypass disposable-test \
    -alias hardwareprobe -dname "CN=iDroid disposable synthetic probe" -keyalg RSA -keysize 2048 -validity 365 -noprompt
"$tools/apksigner" sign --ks "$work/test.jks" --ks-pass pass:disposable-test \
    --key-pass pass:disposable-test --out "$work/signed.apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose "$work/signed.apk"
mkdir -p "$(dirname "$out")"
cp "$work/signed.apk" "$out"
echo "Disposable synthetic hardware probe only: $out"
