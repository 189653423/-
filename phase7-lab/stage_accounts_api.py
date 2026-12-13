#!/usr/bin/env python3
"""Offline synthetic account-service startup diagnostic, disposable firmware only."""
import argparse
import copy
import json
import plistlib
from pathlib import Path

TARGETS = ("com.apple.accountsd", "com.apple.akd", "com.apple.appleaccountd", "com.apple.appleidsetupd")
CACHE = Path("System/Library/xpc/launchd.plist")
DISABLED = Path("private/var/db/com.apple.xpc.launchd/disabled.plist")
MANIFEST = Path("usr/local/share/idroid-phase7/account-startup.json")

def read(path):
    with path.open("rb") as f:
        return plistlib.load(f)

def write(path, data):
    path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))

def stage(root, baseline=False, functional=False):
    if baseline and functional:
        raise ValueError("baseline cannot run account API probe")
    cache = root / CACHE
    original = read(root / (str(CACHE) + ".orig"))["LaunchDaemons"]
    prepared = read(cache)
    jobs = prepared["LaunchDaemons"]
    disabled_path = root / DISABLED
    disabled = read(disabled_path)
    manifest = {}
    for label in (() if baseline else TARGETS):
        matches = [(k, v) for k, v in original.items() if isinstance(v, dict) and v.get("Label") == label]
        if len(matches) != 1:
            raise ValueError(f"{label}: expected exactly one original job, got {len(matches)}")
        key, original_job = matches[0]
        if any(isinstance(v, dict) and v.get("Label") == label and k != key for k, v in jobs.items()):
            raise ValueError(f"{label}: duplicate prepared job")
        job = copy.deepcopy(original_job)
        args = job.get("ProgramArguments", [])
        executable = job.get("Program") or (args[0] if args else None)
        if not isinstance(executable, str) or not executable.startswith("/") or ".." in Path(executable).parts:
            raise ValueError(f"{label}: unknown original executable")
        services = job.get("MachServices", {})
        if not isinstance(services, dict) or not services:
            raise ValueError(f"{label}: no original MachServices")
        active = sorted(k for k, v in services.items() if v is True or isinstance(v, dict))
        if not active:
            raise ValueError(f"{label}: no active original MachServices")
        # Only scheduling and disabled overrides are changed on this throwaway root.
        # All original program arguments, users, security options and service names stay intact.
        for flag in ("KeepAlive", "LaunchEvents", "Disabled"):
            job.pop(flag, None)
        job["RunAtLoad"] = True
        jobs[key] = job
        disabled.pop(label, None)
        manifest[label] = {"executable": executable, "machService": active[0], "serviceCount": len(active)}
    for j in jobs.values():
        if isinstance(j, dict) and j.get("Label") in ("com.apple.SpringBoard", "dev.idroid.installd"):
            for flag in ("RunAtLoad", "KeepAlive", "LaunchEvents"):
                j.pop(flag, None)
    label = "dev.idroid.phase7.account-startup"
    jobs["/System/Library/LaunchDaemons/" + label + ".plist"] = {
        "Label": label, "UserName": "mobile", "RunAtLoad": True, "ProcessType": "Background",
        "ProgramArguments": ["/usr/local/bin/account-startup"] + (["--baseline"] if baseline else []),
        "StandardOutPath": "/private/var/tmp/phase7-account-startup.log",
        "StandardErrorPath": "/private/var/tmp/phase7-account-startup.log",
    }
    if functional:
        for mode in ("known-type", "missing-account", "enumeration", "unknown-type"):
            api_label = "dev.idroid.phase7.accounts-api." + mode
            if any(isinstance(j, dict) and j.get("Label") == api_label for j in jobs.values()):
                raise ValueError(f"{api_label}: already staged")
            log = "/private/var/tmp/phase7-accounts-api-" + mode + ".log"
            jobs["/System/Library/LaunchDaemons/" + api_label + ".plist"] = {
                "Label": api_label, "UserName": "mobile", "RunAtLoad": True, "ProcessType": "Background",
                "ProgramArguments": ["/usr/local/bin/accounts-api", mode],
                "StandardOutPath": log, "StandardErrorPath": log,
            }
    out = root / MANIFEST
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    write(disabled_path, disabled)
    write(cache, prepared)
    return manifest

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--disposable-offline", required=True, action="store_true")
    p.add_argument("--baseline", action="store_true")
    p.add_argument("--functional", action="store_true")
    args = p.parse_args()
    stage(args.root, args.baseline, args.functional)
