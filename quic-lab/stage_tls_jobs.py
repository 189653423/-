#!/usr/bin/env python3
"""Launch native Foundation clients in the actual system bootstrap, including trustd."""
import plistlib
import sys
from pathlib import Path
p=Path(sys.argv[1])
d=plistlib.loads(p.read_bytes())
for protocol in ("h2","h3"):
    label="dev.idroid.tls-"+protocol
    log="/private/var/tmp/idroid-"+protocol+".log"
    d["LaunchDaemons"]["/System/Library/LaunchDaemons/"+label+".plist"]={
        "Label":label,"UserName":"mobile","RunAtLoad":True,
        "ProcessType":"Background","ProgramArguments":["/usr/local/bin/http_probe",protocol,"/usr/local/share/idroid-tls/ca.der"],
        "StandardOutPath":log,"StandardErrorPath":log}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
