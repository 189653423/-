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
# Restore the pristine prepared caches from before Group 1 staging. The root
# is disposable and has never been connected to any external network.
test -s "$RUNNER_TEMP/phase7-stock-launchd.plist"
test -s "$RUNNER_TEMP/phase7-stock-disabled.plist"
cp "$RUNNER_TEMP/phase7-stock-launchd.plist" "$root/System/Library/xpc/launchd.plist"
cp "$RUNNER_TEMP/phase7-stock-disabled.plist" "$root/private/var/db/com.apple.xpc.launchd/disabled.plist"
for probe in account-startup store-cloud-startup; do
    install -D -m 0755 "build/guest/$probe" "$root/usr/local/bin/$probe"
done
python3 "$lab/stage_account.py" "$root" --disposable-offline
python3 "$lab/stage_store_cloud.py" "$root" --disposable-offline --group store --group cloud > "$RUNNER_TEMP/store-cloud-manifest.json"
cp "$root/usr/local/share/idroid-phase7/account-startup.json" "$RUNNER_TEMP/store-cloud-account-manifest.json"
account="$root/private/var/tmp/phase7-account-startup.log"
probe="$root/private/var/tmp/phase7-store-cloud.log"
rm -f "$account" "$probe"
uid=$(id -u); gid=$(id -g); soft=$(ulimit -Sn); host_net=$(readlink /proc/self/ns/net)
timeout --signal=TERM --kill-after=10s 270s sudo unshare --net -- sh -ec '
  ip link set lo up
  test -z "$(ip -o link show | grep -v " lo:")"
  test -z "$(ip route show default)"
  test -z "$(ip -6 route show default)"
  ulimit -Sn "$4"
  exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs --reset-env -- sh -ec '"'"'
    python3 "$1" "$2" "$3"
    exec "$4" --root "$5" --local-dns --log load,missing --only store-cloud-startup,account-startup --panel-port 0 /sbin/launchd
  '"'"' sh "$7" "$1" "$5" "$3" "$6"
' sh "$uid" "$gid" "$IK" "$soft" "$host_net" "$root" "$lab/offline_exec.py" > "$RUNNER_TEMP/store-cloud-boot.log" 2>&1 &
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
       grep -qx 'store-cloud-finished=1' "$probe" 2>/dev/null; then break; fi
    sleep 1
done
stop_guest
trap - EXIT
if [ -f "$account" ]; then cp "$account" "$RUNNER_TEMP/store-cloud-account-startup.log"; cat "$RUNNER_TEMP/store-cloud-account-startup.log"; fi
if [ -f "$probe" ]; then cp "$probe" "$RUNNER_TEMP/store-cloud.log"; cat "$RUNNER_TEMP/store-cloud.log"; fi
status=0
grep -qx 'offline namespace verified' "$RUNNER_TEMP/store-cloud-boot.log" || status=1
python3 "$lab/check_account_startup.py" "$RUNNER_TEMP/store-cloud-account-manifest.json" "$RUNNER_TEMP/store-cloud-boot.log" "$RUNNER_TEMP/store-cloud-account-startup.log" | tee "$RUNNER_TEMP/store-cloud-account-results.json" || status=1
python3 "$lab/check_store_cloud.py" all "$RUNNER_TEMP/store-cloud-manifest.json" "$RUNNER_TEMP/store-cloud-boot.log" "$RUNNER_TEMP/store-cloud.log" | tee "$RUNNER_TEMP/store-cloud-results.json" || status=1
test "$status" = 0
