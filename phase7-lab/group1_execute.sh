#!/usr/bin/env bash
# Run only inside the disposable ARM64 CI job.
set -euxo pipefail
lab="$GITHUB_WORKSPACE/phase7-lab"
cd "$RUNNER_TEMP/idroid-src"
root="$IDROID_LOCAL_DIR/root"
. scripts/device.sh
dkill
dput build/android/ikernel "$IK"
install -D -m 0755 build/guest/idroid-dns "$root/usr/libexec/idroid-dns"
install -D -m 0755 build/guest/idroid-installd "$root/usr/libexec/idroid-installd"
scripts/prepare-data.sh
build/host/fwprep job -root "$root"
if [ "${IDROID_NATIVE_FILEPORT_GROUP2:-0}" = 1 ]; then
  # The second, background-only boot must not inherit Group 1 job changes.
  cp "$root/System/Library/xpc/launchd.plist" "$RUNNER_TEMP/phase7-stock-launchd.plist"
  cp "$root/private/var/db/com.apple.xpc.launchd/disabled.plist" "$RUNNER_TEMP/phase7-stock-disabled.plist"
fi
for probe in account-startup group1-native local-services socket-identity-probe fileport-capability-probe; do
  install -D -m 0755 "build/guest/$probe" "$root/usr/local/bin/$probe"
done
rm -f "$root/private/var/idroid/home-ready" "$root/private/var/idroid/home-ready.part" "$root/private/var/tmp/phase7-home.log" "$root/private/var/tmp/phase7-account-startup.log" "$root/private/var/tmp/phase7-socket-activation.log" "$root/private/var/tmp/phase7-activation.sock" "$root/private/var/tmp/phase7-fileport-capability.log" "$root/private/var/tmp/phase7-group1-native.log"
for mode in files contacts; do rm -f "$root/private/var/tmp/phase7-local-$mode.log"; done
stage_flags=(--disposable-offline)
if [ "${IDROID_NATIVE_FILEPORT_GROUP2:-0}" = 1 ]; then stage_flags+=(--fileport-owner); fi
python3 "$lab/group1_stage.py" "$root" "$SERVICE_TARGET" "${stage_flags[@]}" > "$RUNNER_TEMP/group1-manifest.json"
cat "$RUNNER_TEMP/group1-manifest.json"
cp "$root/usr/local/share/idroid-phase7/account-startup.json" "$RUNNER_TEMP/account-manifest.json"
python3 "$lab/service_inventory.py" "$root" account > "$RUNNER_TEMP/service-inventory.json"
if [[ "$SERVICE_TARGET" == files || "$SERVICE_TARGET" == provider ]]; then
  python3 "$lab/group1_provider_inventory.py" "$root" > "$RUNNER_TEMP/group1-provider-inventory.json"
  cat "$RUNNER_TEMP/group1-provider-inventory.json"
fi
app_path=$(python3 -c 'import json,sys; from pathlib import Path; p=Path(sys.argv[1]); t=sys.argv[2]; m=json.loads((p/"group1-manifest.json").read_text()); print(m["daemons"]["fileproviderd"]["executable"] if t=="provider" else json.loads((p/"service-inventory.json").read_text())["apps"][{"account-keyboard":"com.apple.Preferences","contacts":"com.apple.MobileAddressBook","files":"com.apple.DocumentsApp"}[t]]["executable"])' "$RUNNER_TEMP" "$SERVICE_TARGET")
app_process=${app_path##*/}
[[ "$app_process" =~ ^[A-Za-z0-9_]{1,15}$ ]]
uid=$(id -u); gid=$(id -g); soft=$(ulimit -Sn); host_net=$(readlink /proc/self/ns/net)
panel="$RUNNER_TEMP/group1-panel"
mkdir -p "$panel"
crud=0; boot_timeout=930; boot_budget=880
if [ "${PHASE7_SCOPE:-full}" = files-crud ]; then crud=1; boot_timeout=1150; boot_budget=1100; fi
timeout --signal=TERM --kill-after=10s "${boot_timeout}s" sudo unshare --net -- sh -ec '
  ip link set lo up
  test -z "$(ip -o link show | grep -v " lo:")"
  test -z "$(ip route show default)"
  test -z "$(ip -6 route show default)"
  ulimit -Sn "$4"
  exec setpriv --reuid="$1" --regid="$2" --init-groups --no-new-privs --reset-env -- sh -ec '"'"'
    python3 "$1" "$2" "$3"
    if [ "$9" = 1 ]; then
      python3 "$6" "$7" "$5" "$8" --folder-crud > "$7/receiver.log" 2>&1 &
    else
      python3 "$6" "$7" "$5" "$8" > "$7/receiver.log" 2>&1 &
    fi
    echo $! > "$7/receiver.pid"
    export IDROID_PANEL_BIND=127.0.0.1
    exec "$4" --root "$5" --local-dns --log load,missing --only lockdownd,socket-identity-probe,fileport-capability-probe,SpringBoard,Preferences,Contacts,Files,group1-native,local-services,contactsd,fileproviderd,filecoordinationd,bird --panel-port 27042 /sbin/launchd
  '"'"' sh "$7" "$1" "$5" "$3" "$6" "$8" "$9" "${10}" "${11}"
' sh "$uid" "$gid" "$IK" "$soft" "$host_net" "$root" "$lab/offline_exec.py" "$lab/group1_panel.py" "$panel" "$SERVICE_TARGET" "$crud" > "$RUNNER_TEMP/group1-boot.log" 2>&1 &
boot=$!
stop_guest() {
  if [ -f "$panel/receiver.pid" ]; then
    reader=$(cat "$panel/receiver.pid")
    if [[ "$reader" =~ ^[0-9]+$ ]] && [ -r "/proc/$reader/cmdline" ] && tr '\0' ' ' < "/proc/$reader/cmdline" | grep -Fq "$lab/group1_panel.py"; then kill "$reader" 2>/dev/null || true; fi
  fi
  kill -TERM "$boot" 2>/dev/null || true
  dkill
  wait "$boot" 2>/dev/null || true
}
trap 'stop_guest' EXIT
live_pid=""; consecutive=0; post=0; observed=0; absent_after_launch=0
deadline=$((SECONDS+boot_budget))
: > "$RUNNER_TEMP/group1-process.log"
native="$root/private/var/tmp/phase7-group1-native.log"
while [ "$SECONDS" -lt "$deadline" ]; do
  current=""
  if [ -f "$panel/receiver.pid" ]; then
    receiver=$(cat "$panel/receiver.pid")
    receiver_net=$(readlink "/proc/$receiver/ns/net" 2>/dev/null || true)
    for pid in $(pgrep -x "$app_process" || true); do
      exe=$(readlink "/proc/$pid/exe" 2>/dev/null || true)
      net=$(readlink "/proc/$pid/ns/net" 2>/dev/null || true)
      if [ "$exe" = "$IK" ] && [ -n "$net" ] && [ "$net" != "$host_net" ] && [ "$net" = "$receiver_net" ]; then current=$pid; break; fi
    done
  fi
  printf '{"pid":%s}\n' "${current:-0}" > "$panel/live.part"
  mv "$panel/live.part" "$panel/live.json"
  if [ -n "$current" ]; then
    if [ "$current" = "$live_pid" ]; then consecutive=$((consecutive+1)); else consecutive=1; post=0; rm -f "$panel/settings-stable.json"; fi
    live_pid=$current
    if [ "$consecutive" -ge 35 ]; then
      printf '{"pid":%s,"samples":%s}\n' "$current" "$consecutive" > "$panel/settings-stable.part"
      mv "$panel/settings-stable.part" "$panel/settings-stable.json"
    fi
    mark="$panel/terminal.json"
    if [ "$SERVICE_TARGET" = provider ]; then mark="$panel/provider-trigger.json"; fi
    recorded=""
    if [ -f "$mark" ]; then recorded=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pid"])' "$mark" 2>/dev/null || true); fi
    if [ "$recorded" = "$current" ]; then post=$((post+1)); else post=0; fi
    printf '%s pid=%s guest-executable=1 guest-netns=1 consecutive=%s post=%s\n' "$app_process" "$current" "$consecutive" "$post" >> "$RUNNER_TEMP/group1-process.log"
    # Small, read-only host process samples, no ptrace or guest data.
    # Preserve CPU ticks, scheduling wait, start time and main-thread wait
    # channel for the target; useful even if RunningBoard later kills it.
    if [ "$((consecutive % 5))" -eq 1 ]; then
      {
        printf 'elapsed=%s target=%s pid=%s\n' "$SECONDS" "$app_process" "$current"
        cat "/proc/$current/stat" "/proc/$current/schedstat" "/proc/$current/wchan" 2>/dev/null || true
        printf '\n'
        # Bounded read-only thread wait/CPU samples. No memory, syscall
        # arguments, credentials, ptrace or forced wakeups.
        sampled=0
        for thread in "/proc/$current/task/"*; do
          [ -d "$thread" ] || continue
          printf 'target-thread tid=%s\n' "${thread##*/}"
          cat "$thread/stat" "$thread/schedstat" "$thread/wchan" 2>/dev/null || true
          printf '\n'
          sampled=$((sampled+1))
          if [ "$sampled" -ge 32 ]; then break; fi
        done
        if [ "$SERVICE_TARGET" = files ]; then
          for provider_pid in $(pgrep -x fileproviderd || true); do
            if [ "$(readlink "/proc/$provider_pid/exe" 2>/dev/null || true)" = "$IK" ] &&
               [ "$(readlink "/proc/$provider_pid/ns/net" 2>/dev/null || true)" = "$receiver_net" ]; then
              printf 'elapsed=%s target=fileproviderd pid=%s\n' "$SECONDS" "$provider_pid"
              cat "/proc/$provider_pid/stat" "/proc/$provider_pid/schedstat" "/proc/$provider_pid/wchan" 2>/dev/null || true
              printf '\n'
            fi
          done
        fi
      } >> "$RUNNER_TEMP/group1-host-samples.log"
    fi
  else
    live_pid=""; consecutive=0; post=0; rm -f "$panel/settings-stable.json"
  fi
  if [ "$post" -ge 35 ] && grep -qx 'fileport-capability-finished=1' "$root/private/var/tmp/phase7-fileport-capability.log" 2>/dev/null && grep -qx 'activation=pass' "$root/private/var/tmp/phase7-socket-activation.log" 2>/dev/null; then
    if [ "$SERVICE_TARGET" = provider ]; then
      if grep -Eq '^group1-provider-finished=[01]$' "$native" 2>/dev/null; then observed=1; break; fi
    elif [[ "$SERVICE_TARGET" == files || "$SERVICE_TARGET" == contacts ]]; then
      if grep -qx 'local-finished=1' "$root/private/var/tmp/phase7-local-$SERVICE_TARGET.log" 2>/dev/null; then observed=1; break; fi
    else observed=1; break
    fi
  fi
  # Group 2 runs share this observer, but the fileport probe can fail
  # independently after Files has already met its strict UI gate.
  # Preserve real live-PID evidence and stop wasting a full boot deadline.
  # observed stays 0, and the original combined acceptance still fails.
  if [ "${IDROID_NATIVE_FILEPORT_GROUP2:-0}" = 1 ] && [ "$post" -ge 35 ] &&
     grep -q '^fileport-capability-failed=' "$root/private/var/tmp/phase7-fileport-capability.log" 2>/dev/null &&
     grep -qx 'activation=pass' "$root/private/var/tmp/phase7-socket-activation.log" 2>/dev/null &&
     grep -qx 'local-finished=1' "$root/private/var/tmp/phase7-local-$SERVICE_TARGET.log" 2>/dev/null; then
    echo "group2-fileport-failed-after-independent-ui-observation"
    break
  fi
  # Do not spend the remaining boot budget after a confirmed fatal
  # launch watchdog and disappearance of the target. Preserve all logs.
  # This is an explicit failure, never an accepted recovery or retry.
  if [[ "$SERVICE_TARGET" == files || "$SERVICE_TARGET" == contacts ]] &&
     [ -f "$panel/launch-trigger.json" ] && [ -z "$current" ]; then
    absent_after_launch=$((absent_after_launch+1))
    bundle=com.apple.DocumentsApp
    if [ "$SERVICE_TARGET" = contacts ]; then bundle=com.apple.MobileAddressBook; fi
    if [ "$absent_after_launch" -ge 10 ] &&
       grep -Fq "watchdog transgression: app<$bundle(" "$RUNNER_TEMP/group1-boot.log"; then
      echo "group1-confirmed-target-watchdog=$bundle"
      break
    fi
  else
    absent_after_launch=0
  fi
  if [ -f "$panel/crud-failed.json" ]; then
    echo "group1-folder-crud-unverified"
    break
  fi
  if [ -f "$panel/delete-timeout.json" ]; then
    echo "group1-native-backspace-unverified"
    break
  fi
  if [ -f "$panel/local-selection-timeout.json" ]; then
    echo "group1-persistent-browse-selection"
    break
  fi
  if [ -f "$panel/local-loading-timeout.json" ]; then
    echo "group1-persistent-local-loading"
    break
  fi
  if [ -f "$panel/local-destination-labels.json" ] && python3 -c 'import json,sys; sys.exit(0 if not json.load(open(sys.argv[1]))["passed"] else 1)' "$panel/local-destination-labels.json"; then
    echo "group1-local-destination-unverified"
    break
  fi
  # In the focused diagnostic, a terminal local prerequisite failure makes
  # the GUI launch impossible. Preserve failed acceptance instead of waiting
  # through the remaining boot budget. Full mode retains the original policy.
  if [[ "${PHASE7_SCOPE:-full}" == files || "${PHASE7_SCOPE:-full}" == files-crud ]] && [[ "$SERVICE_TARGET" == files || "$SERVICE_TARGET" == contacts ]]; then
    if grep -q '^local-failed=' "$root/private/var/tmp/phase7-local-$SERVICE_TARGET.log" 2>/dev/null ||
       grep -qx 'activation=fail' "$root/private/var/tmp/phase7-socket-activation.log" 2>/dev/null; then
      echo "group1-focused-terminal-prerequisite-failure"
      break
    fi
  fi
  # An explicit terminal native error cannot become a success by waiting
  # another 15 minutes. Keep the actual diagnostics and fail this target.
  if [ "$SERVICE_TARGET" != account-keyboard ] && grep -q '^group1-failed=' "$native" 2>/dev/null; then
    echo "group1-native-terminal-error"
    break
  fi
  sleep 1
done
stop_guest
trap - EXIT
for name in account-startup home socket-activation fileport-capability group1-native local-files local-contacts; do
  if [ -f "$root/private/var/tmp/phase7-$name.log" ]; then
    cp "$root/private/var/tmp/phase7-$name.log" "$RUNNER_TEMP/$name.log"
    cat "$RUNNER_TEMP/$name.log"
  fi
done
status=0
test "$observed" = 1 || status=1
crud_args=()
if [ "$crud" = 1 ]; then crud_args+=("$root"); fi
python3 "$lab/check_group1.py" "$RUNNER_TEMP" "$SERVICE_TARGET" "$app_path" "${live_pid:-0}" "$post" "${crud_args[@]}" | tee "$RUNNER_TEMP/group1-results.json" || status=1
python3 "$lab/check_account_startup.py" "$RUNNER_TEMP/account-manifest.json" "$RUNNER_TEMP/group1-boot.log" "$RUNNER_TEMP/account-startup.log" | tee "$RUNNER_TEMP/account-results.json" || status=1
grep -qx 'phase7-home-event=received' "$RUNNER_TEMP/home.log" || status=1
grep -qx 'phase7-home-marker=written' "$RUNNER_TEMP/home.log" || status=1
grep -qx 'activation=pass' "$RUNNER_TEMP/socket-activation.log" || status=1
grep -qx 'activation-native-payload=1' "$RUNNER_TEMP/socket-activation.log" || status=1
grep -qx 'invalid-fileport-rejected=1' "$RUNNER_TEMP/socket-activation.log" || status=1
for marker in fileport-owned-right-payload=pass fileport-partial-deallocate-retains-right=pass fileport-deallocated-right-rejected=pass fileport-acquired-fds-retained=pass fileport-null-right-rejected=pass fileport-capability-finished=1; do
  grep -qx "$marker" "$RUNNER_TEMP/fileport-capability.log" || status=1
done
printf 'group1-target=%s status=%s post=%s; visual-review-required\n' "$SERVICE_TARGET" "$status" "$post" | tee "$RUNNER_TEMP/group1-status.txt"
test "$status" = 0
