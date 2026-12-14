#!/usr/bin/env python3
"""Check original Settings process/route evidence; deliberately not UI-render acceptance."""
import json
import re
import sys
from pathlib import Path

PATH = "/Applications/Preferences.app/Preferences"
MARKERS = (
    "settings-home-ready=1",
    "settings-installed=1",
    "settings-route-request=prefs:root=APPLE_ACCOUNT",
    "settings-route-error-domain=none code=0",
    "settings-route-dispatched=1",
    "settings-probe-finished",
)


def evaluate(manifest, boot, probe, process):
    valid_manifest = (manifest.get("bundle") == "com.apple.Preferences"
                      and manifest.get("executable") == PATH
                      and manifest.get("candidate_url") == "prefs:root=APPLE_ACCOUNT"
                      and re.fullmatch(r"[a-f0-9]{64}", manifest.get("prepared_binary_sha256", "")) is not None)
    isolation = "offline namespace verified" in boot
    native_exec = any(line.startswith("exec " + PATH + ": dyld ") for line in boot)
    account_execs = {label: any(line.startswith("exec " + job["executable"] + ": dyld ") for line in boot)
                     for label, job in manifest.get("account_jobs", {}).items()}
    accounts_ready = set(account_execs) == {"com.apple.accountsd", "com.apple.akd", "com.apple.appleaccountd", "com.apple.appleidsetupd"} and all(account_execs.values())
    live_guest = any(re.fullmatch(r"Preferences pid=[1-9][0-9]* guest-executable=1 guest-netns=1", line)
                     for line in process)
    # Control and diagnostic lines do not substitute for any route marker.
    complete = [line for line in probe if line.startswith("settings-")
                and not line.startswith(("settings-control-", "settings-diagnostic-"))] == list(MARKERS)
    normal_launch = (native_exec and live_guest and
                     probe.count("settings-control-bundle-request=com.apple.Preferences") == 1 and
                     probe.count("settings-control-bundle-returned=1") == 1 and
                     any(re.fullmatch(r"Preferences pid=[1-9][0-9]* guest-executable=1 guest-netns=1 before-route=1", line)
                         for line in process))
    passed = all((valid_manifest, isolation, native_exec, live_guest, complete, accounts_ready))
    return {"scope": "offline original Settings launch and URL dispatch; not screen rendering or authentication",
            "passed": passed, "manifest_valid": valid_manifest, "isolation_verified": isolation,
            "native_settings_exec": native_exec, "live_guest_process": live_guest,
            "normal_launch_observed": normal_launch,
            "route_dispatch_verified": complete, "account_daemon_execs": account_execs,
            "screen_render_verified": False, "login_verified": False,
            "probe_output": probe}


def main():
    m, b, p, s = map(Path, sys.argv[1:])
    def lines(path):
        return path.read_text(errors="replace").splitlines() if path.is_file() else []
    report = evaluate(json.loads(m.read_text()), lines(b), lines(p), lines(s))
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
