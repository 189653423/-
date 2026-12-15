#!/usr/bin/env python3
"""Stage only original Store and cloud daemons in a disposable OFFLINE root.
Never restore FairPlay/DRM or change entitlements, sandbox, identity or trust.
The result is a startup/lookup gate, NOT login, download or sync acceptance.
"""
import argparse
import copy
import json
from pathlib import Path
from stage_account import CACHE, DISABLED, read, write

TARGETS={
    "store":("com.apple.amsaccountsd","com.apple.appstored","com.apple.itunesstored"),
    "cloud":("com.apple.cloudd","com.apple.apsd","com.apple.syncdefaultsd"),
}
PROBE="/usr/local/bin/store-cloud-startup"
MANIFEST=Path("usr/local/share/idroid-phase7/store-cloud.json")
LOG="/private/var/tmp/phase7-store-cloud.log"
JOB="dev.idroid.phase7.store-cloud-startup"

def prepare_jobs(root, original, prepared, disabled, groups):
    jobs=copy.deepcopy(prepared)
    flags=copy.deepcopy(disabled)
    manifest={}
    labels=[label for group in groups for label in TARGETS[group]]
    if len(labels)!=len(set(labels)):
        raise ValueError("duplicate requested group")
    for label in labels:
        matches=[(k,v) for k,v in original.items() if isinstance(v,dict) and v.get("Label")==label]
        if len(matches)!=1:
            raise ValueError(f"{label}: expected exactly one original job, got {len(matches)}")
        key,stock=matches[0]
        if any(isinstance(v,dict) and v.get("Label")==label and k!=key for k,v in jobs.items()):
            raise ValueError(f"{label}: duplicate prepared identity")
        args=stock.get("ProgramArguments",[])
        exe=stock.get("Program") or (args[0] if isinstance(args,list) and args else None)
        if not isinstance(exe,str) or not exe.startswith("/") or ".." in Path(exe).parts:
            raise ValueError(f"{label}: invalid original executable")
        binary=root/exe.lstrip("/")
        if not binary.is_file() or not binary.resolve().is_relative_to(root):
            raise ValueError(f"{label}: original executable unavailable")
        services=stock.get("MachServices",{})
        if not isinstance(services,dict):
            raise ValueError(f"{label}: invalid original MachServices")
        active=sorted(k for k,v in services.items() if isinstance(k,str) and 0<len(k)<128 and (v is True or isinstance(v,dict)))
        if not active:
            raise ValueError(f"{label}: no active original MachServices")
        job=copy.deepcopy(stock)
        # Bound diagnostic startup without permanently changing the original job.
        for keyflag in ("KeepAlive","LaunchEvents","Disabled"):
            job.pop(keyflag,None)
        job["RunAtLoad"]=True
        for k,v in stock.items():
            if k not in ("KeepAlive","LaunchEvents","Disabled","RunAtLoad") and job.get(k)!=v:
                raise ValueError("original service policy changed")
        jobs[key]=job
        flags.pop(label,None)
        manifest[label]={"executable":exe,"machService":active[0],"serviceCount":len(active)}
    if any(isinstance(v,dict) and v.get("Label")==JOB for v in jobs.values()):
        raise ValueError("duplicate probe")
    jobs["/System/Library/LaunchDaemons/"+JOB+".plist"]={
        "Label":JOB,"UserName":"mobile","RunAtLoad":True,"ProcessType":"Background",
        "ProgramArguments":[PROBE],"StandardOutPath":LOG,"StandardErrorPath":LOG}
    return jobs,flags,manifest

def stage(root,groups):
    root=root.resolve(strict=True)
    binary=root/PROBE.lstrip("/")
    if not binary.is_file() or not binary.resolve().is_relative_to(root):
        raise ValueError("missing native probe")
    original=read(root/(str(CACHE)+".orig"))["LaunchDaemons"]
    prepared=read(root/CACHE)
    disabled=read(root/DISABLED)
    jobs,flags,manifest=prepare_jobs(root,original,prepared["LaunchDaemons"],disabled,groups)
    prepared["LaunchDaemons"]=jobs
    out=root/MANIFEST
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(manifest,indent=2,sort_keys=True))
    write(root/CACHE,prepared)
    write(root/DISABLED,flags)
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--group",choices=TARGETS,action="append",required=True)
    p.add_argument("--disposable-offline",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(stage(a.root,a.group),indent=2,sort_keys=True))
