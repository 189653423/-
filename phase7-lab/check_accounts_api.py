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


# Per-process evidence. A native hang remains a failure of that operation,
# not a reason to discard independent observations from the other processes.
OPERATIONS = {
    "known-type": ("known-type-match=1", False),
    "missing-account": ("missing-account-empty=1", True),
    "enumeration": ("enumeration-count=0", False),
}


def evaluate_split(logs):
    operations = {}
    for mode, (success, nil_expected) in OPERATIONS.items():
        lines = logs.get(mode, [])
        prefix = mode + "-result-class="
        classes = [line for line in lines if line.startswith(prefix)]
        expected = ["accounts-step=" + mode, mode + " error-domain=none error-code=0"]
        if len(classes) == 1:
            expected.append(classes[0])
        expected.extend([success, "accounts-probe-finished"])
        missing = []
        last = -1
        for line in expected:
            if lines.count(line) != 1 or lines.index(line) <= last:
                missing.append(line)
            else:
                last = lines.index(line)
        result_class = classes[0][len(prefix):] if len(classes) == 1 else None
        class_ok = bool(result_class) and ((result_class == "nil") == nil_expected)
        failures = [line for line in lines if line.startswith("accounts-failed=")]
        extra_steps = [line for line in lines if line.startswith("accounts-step=")
                       and line != expected[0]]
        passed = bool(not missing and class_ok and not failures and not extra_steps
                      and lines and lines[-1] == "accounts-probe-finished")
        operations[mode] = {"passed": passed, "result_class": result_class,
                            "finished": bool(lines and lines[-1] == "accounts-probe-finished"),
                            "missing_or_out_of_order": missing, "failures": failures,
                            "unexpected_steps": extra_steps}
    count = sum(op["passed"] for op in operations.values())
    return {"scope": "offline read-only account API; not login, storage mutation or server authorization",
            "passed": count == len(OPERATIONS), "checks": count, "operations": operations}


def main():
    path = Path(sys.argv[1])
    if path.is_dir():
        logs = {}
        for mode in OPERATIONS:
            log = path / ("accounts-api-" + mode + ".log")
            logs[mode] = log.read_text(errors="replace").splitlines() if log.is_file() else []
        report = evaluate_split(logs)
    else:
        lines = path.read_text(errors="replace").splitlines() if path.is_file() else []
        report = evaluate(lines)
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
