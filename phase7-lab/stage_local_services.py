#!/usr/bin/env python3
"""Stage unprivileged native API checks in the disposable offline guest."""
import argparse
import json
from pathlib import Path
from stage_settings import prepare, LABEL
from stage_accounts_api import CACHE, read, write

MODES=("files","contacts","photos","provider")

def stage(root):
    root=root.resolve(strict=True)
    binary=root/"usr/local/bin/local-services"
    if not binary.is_file() or not binary.resolve().is_relative_to(root):
        raise ValueError("missing native local API probe")
    manifest=prepare(root)
    cache=root/CACHE
    prepared=read(cache)
    jobs=prepared["LaunchDaemons"]
    remove=[k for k,j in jobs.items() if isinstance(j,dict) and j.get("Label")==LABEL]
    if len(remove)!=1:
        raise ValueError("expected exactly one diagnostic Settings job")
    del jobs[remove[0]]
    for mode in MODES:
        label="dev.idroid.phase7.local-"+mode
        if any(isinstance(j,dict) and j.get("Label")==label for j in jobs.values()):
            raise ValueError("duplicate local probe")
        log="/private/var/tmp/phase7-local-"+mode+".log"
        jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
            "Label":label,"UserName":"mobile","RunAtLoad":True,
            "ProcessType":"Background","ProgramArguments":["/usr/local/bin/local-services",mode],
            "StandardOutPath":log,"StandardErrorPath":log,
        }
    capability=root/"usr/local/bin/fileport-capability-probe"
    if not capability.is_file() or not capability.resolve().is_relative_to(root):
        raise ValueError("missing native capability probe")
    label="dev.idroid.phase7.fileport-capability"
    if any(isinstance(j,dict) and j.get("Label")==label for j in jobs.values()):
        raise ValueError("duplicate capability probe")
    jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
        "Label":label,"UserName":"mobile","RunAtLoad":True,
        "ProcessType":"Background","ProgramArguments":["/usr/local/bin/fileport-capability-probe"],
        "StandardOutPath":"/private/var/tmp/phase7-fileport-capability.log",
        "StandardErrorPath":"/private/var/tmp/phase7-fileport-capability.log",
    }
    write(cache,prepared)
    return {"scope":"synthetic local file operations and caller authorization/API status; not cloud sync",
            "modes":list(MODES),"account_jobs":manifest["account_jobs"]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--disposable-offline",required=True,action="store_true")
    args=p.parse_args()
    print(json.dumps(stage(args.root),indent=2,sort_keys=True))
