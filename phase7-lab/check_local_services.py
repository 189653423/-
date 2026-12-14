#!/usr/bin/env python3
"""Strict, separate results for native local file and public framework probes."""
import json
import re
import sys
from pathlib import Path

PATTERNS={
    "files": (
        r"foundation-atomic-roundtrips=16",
        r"foundation-rename-enumeration=pass",
        r"foundation-coordinated-roundtrips=8",
        r"foundation-delete=pass",
    ),
    "contacts": (r"contacts-authorization-status=[0-4]",),
    "photos": (r"photos-readwrite-status=[0-4]",r"photos-addonly-status=[0-4]"),
    "provider": (r"provider-caller-domain-count=[0-9]+",),
}
def check(mode,content):
    lines=content.splitlines()
    markers=[r"local-mode="+mode,*PATTERNS[mode],r"local-finished=1"]
    # Every expected line occurs once, in order; an explicit failure is never accepted.
    expected=[line for line in lines if line.startswith(("local-","foundation-","contacts-","photos-","provider-"))]
    passed=len(expected)==len(markers) and all(re.fullmatch(p,l) for p,l in zip(markers,expected))
    return {"passed":passed,"markers":expected,"scope":{
        "files":"synthetic local file and coordination operations only",
        "contacts":"authorization status only; no contact data read",
        "photos":"authorization status only; no photo assets read",
        "provider":"caller-owned domain enumeration only; not global iCloud",
    }[mode]}
def main(directory):
    report={}
    for mode in PATTERNS:
        path=directory/("local-"+mode+".log")
        report[mode]=check(mode,path.read_text(errors="replace") if path.is_file() else "")
    print(json.dumps(report,indent=2,sort_keys=True))
    return int(not all(item["passed"] for item in report.values()))
if __name__=="__main__":
    sys.exit(main(Path(sys.argv[1])))
