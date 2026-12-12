#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import re,sys
from pathlib import Path
root=Path(sys.argv[1])
bad=False
for pkg in ("metal2vulkan-runtime","metal2vulkan"):
    results={}
    for label in ("baseline","candidate"):
        log=(root/f"{label}-{pkg}.log").read_text()
        summary=re.findall(r"test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored;",log)
        if not summary:
            raise SystemExit(f"{label} {pkg}: no executed test summary (compilation/tool failure)")
        failures=set(re.findall(r"^test (.+?) \.\.\. FAILED$",log,re.M))
        passed,failed,ignored=map(int,summary[-1])
        if len(failures)!=failed:
            raise SystemExit(f"{label} {pkg}: failed-test list inconsistent with summary")
        results[label]=(passed,failed,ignored,failures)
    b,c=results["baseline"],results["candidate"]
    print(f"{pkg}: baseline {b[:3]}, candidate {c[:3]}")
    print("Existing failures:",sorted(b[3]&c[3]))
    print("New failures:",sorted(c[3]-b[3]))
    print("Resolved failures:",sorted(b[3]-c[3]))
    if c[1] or c[2]>b[2] or c[0]<b[0]-len(c[3]-b[3]):bad=True
if bad: raise SystemExit("Full graphics gate remains red: existing failures are not waived")
