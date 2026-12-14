#!/usr/bin/env python3
"""Stage an offline Settings launch diagnostic on a disposable firmware root."""
import argparse
import hashlib
import json
from pathlib import Path
from stage_accounts_api import CACHE, stage, read, write

LABEL = "dev.idroid.phase7.settings-probe"
BUNDLE = "com.apple.Preferences"
URL = "prefs:root=APPLE_ACCOUNT"


def prepare(root):
    root = root.resolve(strict=True)
    app = root / "Applications/Preferences.app"
    info = read(app / "Info.plist")
    if info.get("CFBundleIdentifier") != BUNDLE:
        raise ValueError("unexpected Settings bundle identifier")
    executable = info.get("CFBundleExecutable")
    if executable != "Preferences":
        raise ValueError("unexpected Settings executable")
    binary = app / executable
    if not binary.is_file() or not binary.resolve().is_relative_to(root):
        raise ValueError("missing native Settings binary")
    with binary.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    stock = read(root / CACHE)
    stock_jobs = stock["LaunchDaemons"]
    # Reuse the already tested account daemon staging, then restore the
    # untouched UI scheduling removed by that background-only diagnostic.
    manifest = stage(root, functional=False)
    prepared = read(root / CACHE)
    jobs = prepared["LaunchDaemons"]
    for key, job in stock_jobs.items():
        if isinstance(job, dict) and job.get("Label") in ("com.apple.SpringBoard", "dev.idroid.installd"):
            jobs[key] = job
    installers = [job for job in jobs.values() if isinstance(job, dict) and job.get("Label") == "dev.idroid.installd"]
    if len(installers) != 1:
        raise ValueError("expected exactly one original iDroid installer job")
    # Capture actual notification registration and marker write errors; do not
    # change launch identity, permissions, executable, or scheduling.
    installers[0]["StandardOutPath"] = "/private/var/tmp/phase7-home.log"
    installers[0]["StandardErrorPath"] = "/private/var/tmp/phase7-home.log"
    native_install = [job for job in jobs.values() if isinstance(job, dict)
                      and any(str(arg).endswith("/installd") for arg in job.get("ProgramArguments", []))]
    if len(native_install) != 1:
        raise ValueError("expected exactly one native installd job")
    native_install[0]["RunAtLoad"] = True
    if any(isinstance(job, dict) and job.get("Label") == LABEL for job in jobs.values()):
        raise ValueError("duplicate Settings probe")
    jobs["/System/Library/LaunchDaemons/" + LABEL + ".plist"] = {
        "Label": LABEL, "UserName": "mobile", "RunAtLoad": True, "ProcessType": "Background",
        "ProgramArguments": ["/usr/local/bin/settings-probe", URL],
        "StandardOutPath": "/private/var/tmp/phase7-settings.log",
        "StandardErrorPath": "/private/var/tmp/phase7-settings.log",
    }
    activation_label = "dev.idroid.phase7.socket-activation"
    if any(isinstance(j, dict) and j.get("Label") == activation_label for j in jobs.values()):
        raise ValueError("duplicate socket activation probe")
    jobs["/System/Library/LaunchDaemons/" + activation_label + ".plist"] = {
        "Label": activation_label, "UserName": "mobile", "RunAtLoad": True,
        "ProcessType": "Background",
        "ProgramArguments": ["/usr/local/bin/socket-identity-probe", "activated"],
        "StandardOutPath": "/private/var/tmp/phase7-socket-activation.log",
        "StandardErrorPath": "/private/var/tmp/phase7-socket-activation.log",
        "Sockets": {"Phase7Listener": {"SockPathName": "/private/var/tmp/phase7-activation.sock",
                                        "SockType": "stream", "SockPathMode": 0o600}},
    }
    write(root / CACHE, prepared)
    with binary.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
            raise ValueError("Settings binary modified")
    schemes = [scheme for entry in info.get("CFBundleURLTypes", []) if isinstance(entry, dict)
               for scheme in entry.get("CFBundleURLSchemes", []) if isinstance(scheme, str)]
    return {"scope": "offline original Settings launch and URL dispatch, not screen or sign-in acceptance",
            "bundle": BUNDLE, "executable": "/Applications/Preferences.app/Preferences",
            "prepared_binary_sha256": sha, "declared_url_schemes": sorted(set(schemes)),
            "candidate_url": URL, "account_jobs": manifest}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--disposable-offline", required=True, action="store_true")
    args = p.parse_args()
    print(json.dumps(prepare(args.root), indent=2, sort_keys=True))
