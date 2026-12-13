#!/usr/bin/env python3
"""Stage only an unauthenticated public probe in a disposable firmware root."""
import plistlib
import sys
from pathlib import Path
p=Path(sys.argv[1])
d=plistlib.loads(p.read_bytes())
jobs=d["LaunchDaemons"]
for j in jobs.values():
    if isinstance(j,dict) and j.get("Label") in ("com.apple.SpringBoard","dev.idroid.installd"):
        for k in ("RunAtLoad","KeepAlive","LaunchEvents"):
            j.pop(k,None)
label="dev.idroid.phase7.public-probe"
if any(isinstance(j,dict) and j.get("Label")==label for j in jobs.values()):
    raise ValueError("probe already staged")
jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
    "Label":label,"UserName":"mobile","RunAtLoad":True,
    "ProcessType":"Background","ProgramArguments":["/usr/local/bin/public-probe"],
    "StandardOutPath":"/private/var/tmp/phase7-public.log",
    "StandardErrorPath":"/private/var/tmp/phase7-public.log",
}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
