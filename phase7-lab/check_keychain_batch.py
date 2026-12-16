#!/usr/bin/env python3
"""Check synthetic Keychain owner/foreign/reboot results, not device trust."""
import json,re,sys
from pathlib import Path
DENIED=r"(?:-34018|-25300)"
EXPECTED={
 "seed": [r"absent status=-25300 expected=-25300",r"add status=0 expected=0",
          r"duplicate status=-25299 expected=-25299",r"read-initial status=0 expected=0",
          r"update status=0 expected=0",r"read-updated status=0 expected=0","done"],
 "cross": [r"other-own-add status=0 expected=0",r"other-own-read status=0 expected=0",
           r"other-own-delete status=0 expected=0",r"foreign-read status="+DENIED+r" no-data=1",
           r"foreign-add status=-34018 expected=-34018",r"foreign-update status="+DENIED,
           r"foreign-delete status="+DENIED,"done"],
 "verify": [r"reboot-read status=0 expected=0",r"delete status=0 expected=0",
            r"deleted status=-25300 expected=-25300","done"],
}
PREFIXES=tuple(("absent ","add ","duplicate ","read-initial ","update ","read-updated ",
                "other-own-","foreign-","reboot-read ","delete ","deleted "))
def evaluate(logs,seed_boot,verify_boot):
    result={}
    for mode,patterns in EXPECTED.items():
        lines=[l for l in logs.get(mode,"").splitlines()
               if l in ("done","failed","owner-seed-unavailable") or l.startswith(PREFIXES)]
        result[mode]=len(lines)==len(patterns) and all(re.fullmatch(p,l) for p,l in zip(patterns,lines))
    for mode,boot,roles in (("seed",seed_boot,("owner","other")),("verify",verify_boot,("owner",))):
        result[mode+"_offline"]="offline namespace verified" in boot.splitlines()
        result[mode+"_native_exec"]=all("exec /usr/local/bin/phase7-key-"+r+": dyld " in boot for r in roles)
    return {"passed":all(result.values()),"assertions":result,
            "scope":"synthetic native Keychain CRUD, cross-group read/add/update/delete denial and reboot; not signature trust or AKS protection"}
if __name__=="__main__":
    d=Path(sys.argv[1])
    def read(name):
        p=d/name
        return p.read_text(errors="replace") if p.is_file() else ""
    r=evaluate({m:read("key-"+m+".log") for m in EXPECTED},read("keychain-seed-boot.log"),read("keychain-verify-boot.log"))
    print(json.dumps(r,indent=2,sort_keys=True))
    sys.exit(0 if r["passed"] else 1)
