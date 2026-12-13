#!/usr/bin/env python3
"""Require real dyld exec evidence AND native service lookups, not account auth."""
import json
import sys
from pathlib import Path
manifest=json.loads(Path(sys.argv[1]).read_text())
boot=Path(sys.argv[2]).read_text(errors="replace").splitlines()
probe=Path(sys.argv[3]).read_text(errors="replace").splitlines()
result={}
for label,job in manifest.items():
    path=job["executable"]
    execs=sum(line.startswith("exec "+path+": dyld ") for line in boot)
    lookup=f'lookup {label} {job["machService"]} kr=0 port-valid=1' in probe
    result[label]={"native_dyld_execs":execs,"native_bootstrap_lookup":lookup}
print(json.dumps({"scope":"offline startup, not account or daemon RPC acceptance","jobs":result},indent=2))
if not all(v["native_dyld_execs"]>=1 and v["native_bootstrap_lookup"] for v in result.values()):
    raise SystemExit(1)
if "mach-lookup=4/4" not in probe or "startup-probe-finished" not in probe:
    raise SystemExit(1)
