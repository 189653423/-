#!/usr/bin/env python3
"""Stage isolated synthetic Keychain diagnostics; no account or Apple namespace."""
import plistlib
import sys
import uuid
from pathlib import Path
p=Path(sys.argv[1])
mode,nonce=sys.argv[2:]
uuid.UUID(nonce)
if mode not in ("seed","verify"):raise ValueError("invalid mode")
d=plistlib.loads(p.read_bytes())
jobs=d["LaunchDaemons"]
for k,j in list(jobs.items()):
    if not isinstance(j,dict):continue
    label=j.get("Label","")
    if label.startswith("dev.idroid.phase7.key-"):
        del jobs[k]
    elif label in ("com.apple.SpringBoard","dev.idroid.installd"):
        for flag in ("RunAtLoad","KeepAlive","LaunchEvents"):j.pop(flag,None)
for role,action in ([("owner","seed"),("other","cross")] if mode=="seed" else [("owner","verify")]):
    label="dev.idroid.phase7.key-"+action
    log="/private/var/tmp/phase7-key-"+action+".log"
    jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
        "Label":label,"UserName":"mobile","RunAtLoad":True,
        "ProcessType":"Background","ProgramArguments":["/usr/local/bin/phase7-key-"+role,action,nonce],
        "StandardOutPath":log,"StandardErrorPath":log}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
