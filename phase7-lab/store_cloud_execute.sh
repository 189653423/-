#!/usr/bin/env bash
# One additional sequential, disposable OFFLINE firmware boot; no user data.
set -euo pipefail
lab="$GITHUB_WORKSPACE/phase7-lab"
cd "$RUNNER_TEMP/idroid-src"
root="$IDROID_LOCAL_DIR/root"
. scripts/device.sh
dkill
dput build/android/ikernel "$IK"
scripts/prepare-data.sh
build/host/fwprep job -root "$root"
# Full acceptance restores the pre-UI cache. The services-only mode starts
# on a newly prepared disposable root and does not rely on any UI evidence.
scope="${PHASE7_SCOPE:-full}"
if [[ "$scope" == services || "$scope" == local-api ]]; then
    install -D -m 0755 build/guest/idroid-dns "$root/usr/libexec/idroid-dns"
    install -D -m 0755 build/guest/idroid-installd "$root/usr/libexec/idroid-installd"
    install -D -m 0755 build/guest/fileport-capability-probe "$root/usr/local/bin/fileport-capability-probe"
else
    test -s "$RUNNER_TEMP/phase7-stock-launchd.plist"
    test -s "$RUNNER_TEMP/phase7-stock-disabled.plist"
    cp "$RUNNER_TEMP/phase7-stock-launchd.plist" "$root/System/Library/xpc/launchd.plist"
    cp "$RUNNER_TEMP/phase7-stock-disabled.plist" "$root/private/var/db/com.apple.xpc.launchd/disabled.plist"
fi
if [[ "$scope" == local-api || "$scope" == full ]]; then
    cp "$root/System/Library/xpc/launchd.plist" "$RUNNER_TEMP/phase7-keychain-stock-launchd.plist"
    cp "$root/private/var/db/com.apple.xpc.launchd/disabled.plist" "$RUNNER_TEMP/phase7-keychain-stock-disabled.plist"
fi
for probe in account-startup store-cloud-startup; do
    install -D -m 0755 "build/guest/$probe" "$root/usr/local/bin/$probe"
done
python3 "$lab/stage_account.py" "$root" --disposable-offline
python3 "$lab/stage_store_cloud.py" "$root" --disposable-offline --group store --group cloud > "$RUNNER_TEMP/store-cloud-manifest.json"
cp "$root/usr/local/share/idroid-phase7/account-startup.json" "$RUNNER_TEMP/store-cloud-account-manifest.json"
account="$root/private/var/tmp/phase7-account-startup.log"
probe="$root/private/var/tmp/phase7-store-cloud.log"
rm -f "$account" "$probe"
fileport="$root/private/var/tmp/phase7-fileport-capability.log"
only=store-cloud-startup,account-startup
if [[ "$scope" == services || "$scope" == local-api ]]; then
    local_flags=()
    if [ "$scope" = local-api ]; then
        install -D -m 0755 build/guest/local-services "$root/usr/local/bin/local-services"
        local_flags+=(--local-files)
        only="$only,local-services,filecoordinationd"
        rm -f "$root/private/var/tmp/phase7-local-files.log"
    fi
    python3 "$lab/stage_headless_fileport.py" "$root" --disposable-offline "${local_flags[@]}"
    rm -f "$fileport"
    only="$only,fileport-capability-probe"
fi
uid=$(id -u); gid=$(id -g); soft=$(ulimit -Sn); host_net=$(readlink /proc/self/ns/net)
timeout --signal=TERM --kill-after=10s 270s sudo unshare --net -- sh -ec '
  ip link set lo up
  test -z "$(ip -o link show | grep -v " lo:")"
  test -z "$(ip route show default)"
  test -z "$(ip -6 route show default)"
  ulimit -Sn "$4"
  exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs --reset-env -- sh -ec '"'"'
    python3 "$1" "$2" "$3"
    exec "$4" --root "$5" --local-dns --log load,missing --only "$6" --panel-port 0 /sbin/launchd
  '"'"' sh "$7" "$1" "$5" "$3" "$6" "$8"
' sh "$uid" "$gid" "$IK" "$soft" "$host_net" "$root" "$lab/offline_exec.py" "$only" > "$RUNNER_TEMP/store-cloud-boot.log" 2>&1 &
boot=$!
stop_guest() {
    kill -TERM "$boot" 2>/dev/null || true
    dkill
    wait "$boot" 2>/dev/null || true
}
trap stop_guest EXIT
deadline=$((SECONDS+240))
while [ "$SECONDS" -lt "$deadline" ]; do
    if ! kill -0 "$boot" 2>/dev/null; then break; fi
    if grep -qx 'startup-probe-finished' "$account" 2>/dev/null &&
       grep -qx 'store-cloud-finished=1' "$probe" 2>/dev/null; then
        if [ "$scope" = full ]; then break; fi
        if grep -qx 'fileport-capability-finished=1' "$fileport" 2>/dev/null || grep -q '^fileport-capability-failed=' "$fileport" 2>/dev/null; then
            if [ "$scope" != local-api ] || grep -Eq '^local-(finished=1|failed=)' "$root/private/var/tmp/phase7-local-files.log" 2>/dev/null; then break; fi
        fi
    fi
    sleep 1
done
stop_guest
trap - EXIT
if [ -f "$account" ]; then cp "$account" "$RUNNER_TEMP/store-cloud-account-startup.log"; cat "$RUNNER_TEMP/store-cloud-account-startup.log"; fi
if [ -f "$probe" ]; then cp "$probe" "$RUNNER_TEMP/store-cloud.log"; cat "$RUNNER_TEMP/store-cloud.log"; fi
status=0
if [[ "$scope" == services || "$scope" == local-api ]]; then
    if [ -f "$fileport" ]; then cp "$fileport" "$RUNNER_TEMP/fileport-capability.log"; cat "$RUNNER_TEMP/fileport-capability.log"; else status=1; fi
fi
if [ "$scope" = local-api ]; then
    if [ -f "$root/private/var/tmp/phase7-local-files.log" ]; then
        cp "$root/private/var/tmp/phase7-local-files.log" "$RUNNER_TEMP/local-files.log"
        cat "$RUNNER_TEMP/local-files.log"
        python3 "$lab/check_headless_files.py" "$RUNNER_TEMP/local-files.log" "$RUNNER_TEMP/store-cloud-boot.log" | tee "$RUNNER_TEMP/local-api-results.json" || status=1
    else status=1; fi
fi
grep -qx 'offline namespace verified' "$RUNNER_TEMP/store-cloud-boot.log" || status=1
python3 "$lab/check_account_startup.py" "$RUNNER_TEMP/store-cloud-account-manifest.json" "$RUNNER_TEMP/store-cloud-boot.log" "$RUNNER_TEMP/store-cloud-account-startup.log" | tee "$RUNNER_TEMP/store-cloud-account-results.json" || status=1
python3 "$lab/check_store_cloud.py" all "$RUNNER_TEMP/store-cloud-manifest.json" "$RUNNER_TEMP/store-cloud-boot.log" "$RUNNER_TEMP/store-cloud.log" | tee "$RUNNER_TEMP/store-cloud-results.json" || status=1
test "$status" = 0
