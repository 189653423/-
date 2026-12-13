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
# The stock fwprep job must have installed the real iDroid DNS/service publisher.
dns=[j for j in jobs.values() if isinstance(j,dict) and j.get("Label")=="dev.idroid.dns"]
if len(dns)!=1 or dns[0].get("MachServices",{}).get("com.apple.dnssd.service") is not True:
    raise ValueError("stock idroid-dns job not registered")
dns[0]["StandardOutPath"]="/private/var/tmp/phase7-dns.log"
dns[0]["StandardErrorPath"]="/private/var/tmp/phase7-dns.log"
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
