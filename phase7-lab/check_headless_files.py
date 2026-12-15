#!/usr/bin/env python3
"""Independent native filesystem acceptance; never a graphical Files pass."""
import json
import sys
from pathlib import Path
from check_local_services import check

def evaluate(probe,boot):
    lines=probe.splitlines()
    result={
        "local_api":check("files",probe)["passed"],
        "explicit_headless":lines.count("diagnostic-headless-files=1")==1,
        "vnode":lines.count("vnode-native-kevent=pass")==1 and not any(l.startswith("vnode-native-failed=") for l in lines),
        "native_probe":"exec /usr/local/bin/local-services: dyld " in boot,
        "native_coordinator":"exec /usr/sbin/filecoordinationd: dyld " in boot,
        "offline":"offline namespace verified" in boot.splitlines(),
    }
    return {"passed":all(result.values()),"assertions":result,"scope":"headless synthetic filesystem operations, not Files UI or registered FileProvider access"}

if __name__=="__main__":
    try:
        out=evaluate(Path(sys.argv[1]).read_text(errors="replace"),Path(sys.argv[2]).read_text(errors="replace"))
    except (OSError,IndexError) as e:
        out={"passed":False,"error":str(e)}
    print(json.dumps(out,indent=2,sort_keys=True))
    sys.exit(0 if out["passed"] else 1)
