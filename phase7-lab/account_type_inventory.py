#!/usr/bin/env python3
"""Read only static Apple account type resources from prepared disposable firmware."""
import json
import os
import plistlib
import re
import sys
from pathlib import Path
from xml.parsers.expat import ExpatError

ROOTS = (
    "System/Library/Accounts",
    "System/Library/Frameworks/Accounts.framework",
    "System/Library/PrivateFrameworks/AccountsDaemon.framework",
    "System/Library/PrivateFrameworks/AccountsFoundation.framework",
    "System/Library/PrivateFrameworks/AppleAccount.framework",
    "System/Library/PrivateFrameworks/AppleAccountUI.framework",
)
IDENTIFIER = re.compile(r"com\.apple\.account\.[A-Za-z0-9._-]{1,120}\Z")
LIMIT = 8 * 1024 * 1024


def identifiers(value):
    if isinstance(value, str):
        if IDENTIFIER.fullmatch(value):
            yield value
    elif isinstance(value, dict):
        for key, child in value.items():
            yield from identifiers(key)
            yield from identifiers(child)
    elif isinstance(value, (tuple, list)):
        for child in value:
            yield from identifiers(child)


def inventory(root):
    root = root.resolve(strict=True)
    records, directories, errors = [], {}, []
    for relative in ROOTS:
        start = root / relative
        if not start.is_dir() or start.is_symlink() or not start.resolve().is_relative_to(root):
            directories[relative] = False
            continue
        directories[relative] = True
        for parent, dirs, files in os.walk(start, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not (Path(parent) / d).is_symlink())
            for name in sorted(files):
                path = Path(parent) / name
                if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
                    continue
                suffix = path.suffix.lower()
                if suffix not in (".plist", ".mom", ".omo"):
                    continue
                rel = str(path.relative_to(root))
                try:
                    size = path.stat().st_size
                    if size > LIMIT:
                        errors.append({"path": rel, "reason": "size-limit"})
                        continue
                    data = path.read_bytes()
                    try:
                        found = sorted(set(identifiers(plistlib.loads(data))))
                    except (ValueError, TypeError, OverflowError, plistlib.InvalidFileException, ExpatError):
                        errors.append({"path": rel, "reason": "not-decodable-plist"})
                        found = []
                    records.append({"path": rel, "size": size, "account_type_identifiers": found})
                except OSError as exc:
                    errors.append({"path": rel, "reason": type(exc).__name__})
    matches = sorted({entry for record in records for entry in record["account_type_identifiers"]})
    return {"scope": "static firmware resources only; not account database, login, or permission evidence",
            "directories": directories, "resources": records, "errors": errors,
            "identifiers": matches, "icloud_exact_identifier_present": "com.apple.account.iCloud" in matches}


if __name__ == "__main__":
    print(json.dumps(inventory(Path(sys.argv[1])), indent=2, sort_keys=True))
