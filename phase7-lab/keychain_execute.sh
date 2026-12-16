#!/usr/bin/env bash
# Synthetic records only, disposable root, same firmware across both boots.
set -euo pipefail
lab="$GITHUB_WORKSPACE/phase7-lab"
cd "$RUNNER_TEMP/idroid-src"
root="$IDROID_LOCAL_DIR/root"
. scripts/device.sh
dkill
for name in launchd disabled; do test -s "$RUNNER_TEMP/phase7-keychain-stock-$name.plist"; done
cp "$RUNNER_TEMP/phase7-keychain-stock-launchd.plist" "$root/System/Library/xpc/launchd.plist"
cp "$RUNNER_TEMP/phase7-keychain-stock-disabled.plist" "$root/private/var/db/com.apple.xpc.launchd/disabled.plist"
for role in owner other; do
    install -D -m 0755 "build/guest/phase7-key-$role" "$root/usr/local/bin/phase7-key-$role"
done
nonce=$(python3 -c 'import uuid; print(uuid.uuid4())')
for mode in seed cross verify; do
    rm -f "$root/private/var/tmp/phase7-key-$mode.log" "$RUNNER_TEMP/key-$mode.log"
done
boot=""
stop_guest() {
    if [ -n "$boot" ]; then
        kill -TERM "$boot" 2>/dev/null || true
        dkill
        wait "$boot" 2>/dev/null || true
        boot=""
    fi
}
trap stop_guest EXIT
start_boot() {
    only=phase7-key-owner,phase7-key-other,securityd
    uid=$(id -u); gid=$(id -g); soft=$(ulimit -Sn); host_net=$(readlink /proc/self/ns/net)
    timeout --signal=TERM --kill-after=10s 120s sudo unshare --net -- sh -ec '
      ip link set lo up
      test -z "$(ip -o link show | grep -v " lo:")"
      test -z "$(ip route show default)"
      test -z "$(ip -6 route show default)"
      ulimit -Sn "$4"
      exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs --reset-env -- sh -ec '"'"'
        python3 "$1" "$2" "$3"
        exec "$4" --root "$5" --local-dns --log load,missing --only "$6" --panel-port 0 /sbin/launchd
      '"'"' sh "$7" "$1" "$5" "$3" "$6" "$8"
    ' sh "$uid" "$gid" "$IK" "$soft" "$host_net" "$root" "$lab/offline_exec.py" "$only" > "$RUNNER_TEMP/keychain-$1-boot.log" 2>&1 &
    
    boot=$!
}
collect() {
    for mode in "$@"; do
        if [ -f "$root/private/var/tmp/phase7-key-$mode.log" ]; then
            cp "$root/private/var/tmp/phase7-key-$mode.log" "$RUNNER_TEMP/key-$mode.log"
            cat "$RUNNER_TEMP/key-$mode.log"
        fi
    done
}
wait_logs() {
    deadline=$((SECONDS+90))
    while [ "$SECONDS" -lt "$deadline" ]; do
        if ! kill -0 "$boot" 2>/dev/null; then break; fi
        complete=1
        for mode in "$@"; do
            log="$root/private/var/tmp/phase7-key-$mode.log"
            if grep -qx failed "$log" 2>/dev/null; then return; fi
            if ! grep -qx done "$log" 2>/dev/null; then complete=0; fi
        done
        if [ "$complete" = 1 ]; then return; fi
        sleep 1
    done
}
python3 "$lab/stage_keychain.py" "$root/System/Library/xpc/launchd.plist" seed "$nonce"
start_boot seed
wait_logs seed cross
stop_guest
collect seed cross
if grep -qx done "$RUNNER_TEMP/key-seed.log" 2>/dev/null; then
    # Keep the exact same data directory. No reseed, reinstall or data reset.
    python3 "$lab/stage_keychain.py" "$root/System/Library/xpc/launchd.plist" verify "$nonce"
    start_boot verify
    wait_logs verify
    stop_guest
    collect verify
fi
python3 "$lab/check_keychain_batch.py" "$RUNNER_TEMP" | tee "$RUNNER_TEMP/keychain-results.json"
