#!/usr/bin/env python3
"""Report real offline boot and service lookup evidence, including missing probe logs."""
import json
import re
import sys
from pathlib import Path

TARGETS = {"com.apple.accountsd", "com.apple.akd", "com.apple.appleaccountd", "com.apple.appleidsetupd"}


def evaluate(manifest, boot, probe):
    if set(manifest) != TARGETS:
        raise ValueError("unexpected account startup manifest")
    result = {}
    for label, job in manifest.items():
        path = job["executable"]
        execs = sum(line.startswith("exec " + path + ": dyld ") for line in boot)
        lookup = f'lookup {label} {job["machService"]} kr=0 port-valid=1' in probe
        result[label] = {"native_dyld_execs": execs, "native_bootstrap_lookup": lookup}
    launched = [m.group(1) for line in boot if (m := re.match(r"^exec (.+): dyld ", line))]
    tzinit_exit = any(re.match(r"^ikernel: pid \d+ \(/usr/libexec/tzinit\) exits, status 0$", line) for line in boot)
    isolation = "offline namespace verified" in boot
    complete = "mach-lookup=4/4" in probe and "startup-probe-finished" in probe
    passed = isolation and complete and all(v["native_dyld_execs"] >= 1 and v["native_bootstrap_lookup"] for v in result.values())
    return {"scope": "offline startup only; not account authorization or daemon RPC acceptance",
            "isolation_verified": isolation, "tzinit_successful_exit": tzinit_exit,
            "last_native_exec": launched[-1] if launched else None,
            "probe_finished": complete, "jobs": result, "passed": passed}


def main():
    manifest = json.loads(Path(sys.argv[1]).read_text())
    boot = Path(sys.argv[2]).read_text(errors="replace").splitlines()
    p = Path(sys.argv[3])
    probe = p.read_text(errors="replace").splitlines() if p.exists() else []
    result = evaluate(manifest, boot, probe)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
