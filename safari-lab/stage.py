# SPDX-License-Identifier: GPL-3.0-or-later
import plistlib,sys
from pathlib import Path
p=Path(sys.argv[1]);nonce=sys.argv[2]
assert len(nonce)==32 and all(c in "0123456789abcdef" for c in nonce)
d=plistlib.loads(p.read_bytes())
jobs=d["LaunchDaemons"]
native=[v for v in jobs.values() if isinstance(v,dict) and any(str(a).endswith("/installd") for a in v.get("ProgramArguments",[]))]
assert len(native)==1
native[0]["RunAtLoad"]=True
jobs["/System/Library/LaunchDaemons/dev.idroid.safari-probe.plist"]={
 "Label":"dev.idroid.safari-probe","UserName":"mobile","RunAtLoad":True,
 "ProcessType":"Background","ProgramArguments":["/usr/local/bin/safari-probe","http://127.0.0.1:38081/safari/"+nonce],
 "StandardOutPath":"/private/var/tmp/safari-probe.log","StandardErrorPath":"/private/var/tmp/safari-probe.log"}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
