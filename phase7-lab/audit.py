#!/usr/bin/env python3
"""Read-only inventory of the original and prepared iOS launchd job caches.
Presence is not a runtime or security PASS. No network, account DBs or secrets.
"""
import argparse
import json
import plistlib
from pathlib import Path

GROUPS = {
    "security": ("com.apple.securityd", "com.apple.trustd", "com.apple.mobile.keybagd"),
    "account": ("com.apple.accountsd", "com.apple.akd", "com.apple.appleaccountd", "com.apple.appleidsetupd", "com.apple.cdpd"),
    "store": ("com.apple.amsaccountsd", "com.apple.appstored", "com.apple.itunesstored", "com.apple.fairplayd.H2"),
    "cloud": ("com.apple.cloudd", "com.apple.apsd", "com.apple.syncdefaultsd", "com.apple.backupd"),
}
CACHE = Path("System/Library/xpc/launchd.plist")
DISABLED = Path("private/var/db/com.apple.xpc.launchd/disabled.plist")


def load(path):
    with path.open("rb") as f:
        data = plistlib.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"not a dictionary: {path.name}")
    return data


def jobs(path):
    entries = load(path).get("LaunchDaemons")
    if not isinstance(entries, dict):
        raise ValueError("missing LaunchDaemons")
    result = {}
    issues = []
    for key, value in entries.items():
        if not isinstance(value, dict):
            issues.append({"key": key, "issue": "invalid-job-entry"})
            continue
        label = value.get("Label")
        if not isinstance(label, str) or not label:
            issues.append({"key": key, "issue": "missing-job-label"})
            continue
        result.setdefault(label, []).append(value)
    for label, matches in result.items():
        if len(matches) > 1:
            issues.append({"label": label, "issue": "duplicate-label", "count": len(matches)})
    return result, issues


def inventory(root):
    root = Path(root).resolve()
    original, original_issues = jobs(root / (str(CACHE) + ".orig"))
    prepared, prepared_issues = jobs(root / CACHE)
    disabled_path = root / DISABLED
    disabled = load(disabled_path) if disabled_path.exists() else {}
    if any(type(v) is not bool for v in disabled.values()):
        raise ValueError("invalid disabled.plist values")
    result = {"kind": "static-inventory", "native_acceptance": "not-run", "disabled_map_present": disabled_path.exists(), "groups": {}}
    result["inventory_issues"] = {"original": original_issues, "prepared": prepared_issues}
    result["inventory_complete"] = not (original_issues or prepared_issues)
    for group, labels in GROUPS.items():
        report = {}
        for label in labels:
            matches = prepared.get(label, [])
            original_count = len(original.get(label, []))
            if original_count > 1 or len(matches) > 1:
                report[label] = {"state": "ambiguous-duplicate-label", "original_count": original_count,
                                 "prepared_count": len(matches), "mach_service_count": None, "eager_start": None}
                continue
            job = matches[0] if matches else None
            if label not in original:
                state = "not-in-original-cache"
            elif job is None:
                state = "pruned"
            elif disabled.get(label) is True or job.get("Disabled") is True:
                state = "disabled"
            else:
                state = "registered-not-runtime-verified"
            mach = job.get("MachServices", {}) if job else {}
            if not isinstance(mach, dict):
                raise ValueError("invalid MachServices")
            report[label] = {"state": state, "mach_service_count": len(mach), "eager_start": bool(job and job.get("RunAtLoad"))}
        result["groups"][group] = report
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="materialized disposable firmware root")
    args = parser.parse_args()
    try:
        print(json.dumps(inventory(args.root), indent=2, sort_keys=True))
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        parser.exit(2, f"inventory incomplete: {exc}\n")


if __name__ == "__main__":
    main()
