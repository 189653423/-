#!/usr/bin/env python3
"""Check account API diagnostic independently of daemon-startup acceptance."""
import json
import sys
from pathlib import Path


def evaluate(lines):
    expected = [
        "accounts-step=known-type",
        "known-type error-domain=none error-code=0",
        "known-type-match=1",
        "accounts-step=missing-account",
        "missing-account error-domain=none error-code=0",
        "missing-account-empty=1",
        "accounts-step=enumeration",
        "enumeration error-domain=none error-code=0",
        "enumeration-count=0",
        "accounts-api-checks=3/3",
        "accounts-probe-finished",
    ]
    position = -1
    missing = []
    for line in expected:
        # Exact, unique, ordered evidence. Never accept a duplicate stale marker.
        if lines.count(line) != 1:
            missing.append(line)
            continue
        i = lines.index(line)
        if i <= position:
            missing.append(line)
        position = i
    failures = [line for line in lines if line.startswith("accounts-failed=")]
    passed = not missing and not failures and bool(lines) and lines[-1] == "accounts-probe-finished"
    return {"scope": "offline read-only account API; not login, storage mutation or server authorization",
            "passed": passed, "missing_or_out_of_order": missing, "failures": failures}


def main():
    path = Path(sys.argv[1])
    lines = path.read_text(errors="replace").splitlines() if path.exists() else []
    report = evaluate(lines)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
