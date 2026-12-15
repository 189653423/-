#!/usr/bin/env python3
"""Group 1: stage original local service scheduling and bounded test-only launch control."""
import argparse
import copy
import json
from pathlib import Path
from stage_settings import prepare, LABEL
from stage_accounts_api import CACHE, read, write

TARGETS=("account-keyboard","contacts","files","provider")
DAEMONS={
    "contactsd":"/System/Library/Frameworks/Contacts.framework/Support/contactsd",
    "filecoordinationd":"/usr/sbin/filecoordinationd",
    "fileproviderd":"/System/Library/Frameworks/FileProvider.framework/Support/fileproviderd",
}
BUNDLES={"contacts":"com.apple.MobileAddressBook","files":"com.apple.DocumentsApp"}
LOG="/private/var/tmp/phase7-group1-native.log"

def executable(job):
    args=job.get("ProgramArguments",[])
    return job.get("Program") or (args[0] if args else None)

def eager_original(root,prepared,names):
    original=read(root/(str(CACHE)+".orig"))["LaunchDaemons"]
    jobs=prepared["LaunchDaemons"]
    result={}
    for name in names:
        wanted=DAEMONS[name]
        matches=[(k,v) for k,v in original.items() if isinstance(v,dict) and executable(v)==wanted]
        if len(matches)!=1:
            raise ValueError(f"{name}: expected one original daemon, got {len(matches)}")
        key,stock=matches[0]
        if key not in jobs:
            # Do not silently restore a deliberately disabled service.
            raise ValueError(f"{name}: absent from prepared job cache")
        job=jobs[key]
        if job.get("Label")!=stock.get("Label") or executable(job)!=wanted:
            raise ValueError(f"{name}: prepared identity differs")
        binary=root/wanted.lstrip("/")
        if not binary.is_file() or not binary.resolve().is_relative_to(root):
            raise ValueError(f"{name}: missing original binary")
        services=job.get("MachServices",{})
        if not isinstance(services,dict):
            raise ValueError(f"{name}: invalid MachServices")
        active=sorted(k for k,v in services.items() if isinstance(k,str) and (v is True or isinstance(v,dict)))
        if not active:
            raise ValueError(f"{name}: no original service names")
        # Only the scheduling bit changes; no user, entitlement, sandbox,
        # environment, executable, MachService or disabled-policy changes.
        previous=copy.deepcopy(job)
        job["RunAtLoad"]=True
        assert {k:v for k,v in previous.items() if k!="RunAtLoad"}=={k:v for k,v in job.items() if k!="RunAtLoad"}
        result[name]={"label":stock["Label"],"executable":wanted,"mach_services":active}
    return result

FILEPORT_SERVICE="dev.idroid.phase7.fileport-transfer"
FILEPORT_JOB="/System/Library/LaunchDaemons/dev.idroid.phase7.group1.fileport.plist"

def add_fileport_service(jobs):
    """Only the disposable native test's own job may receive this service."""
    job=jobs[FILEPORT_JOB]
    if job.get("Label")!="dev.idroid.phase7.group1.fileport" or job.get("ProgramArguments")!=["/usr/local/bin/fileport-capability-probe"] or job.get("UserName")!="mobile" or "MachServices" in job:
        raise ValueError("unexpected synthetic job identity")
    for item in jobs.values():
        services=item.get("MachServices",{}) if isinstance(item,dict) else {}
        if isinstance(services,dict) and FILEPORT_SERVICE in services:
            raise ValueError("duplicate synthetic Mach service")
    job["MachServices"]={FILEPORT_SERVICE:True}

def stage(root,target,*,fileport_owner=False):
    root=root.resolve(strict=True)
    if target not in TARGETS: raise ValueError("invalid target")
    manifest=prepare(root)
    prepared=read(root/CACHE)
    jobs=prepared["LaunchDaemons"]
    keys=[k for k,j in jobs.items() if isinstance(j,dict) and j.get("Label")==LABEL]
    if len(keys)!=1: raise ValueError("expected one test Settings job")
    del jobs[keys[0]]
    names=("contactsd",) if target=="contacts" else ("filecoordinationd","fileproviderd") if target in ("files","provider") else ()
    daemons=eager_original(root,prepared,names)
    if target!="account-keyboard":
        native="/usr/local/bin/group1-native"
        binary=root/native.lstrip("/")
        if not binary.is_file() or not binary.resolve().is_relative_to(root): raise ValueError("missing test binary")
        argv=[native,target]
        if target=="provider":
            # Use actual configured service names, never invented XPC identities.
            argv+=daemons["fileproviderd"]["mach_services"]
        else:
            argv.append(BUNDLES[target])
        jobs["/System/Library/LaunchDaemons/dev.idroid.phase7.group1.plist"]={
            "Label":"dev.idroid.phase7.group1","UserName":"mobile","RunAtLoad":True,
            "ProcessType":"Background","ProgramArguments":argv,
            "StandardOutPath":LOG,"StandardErrorPath":LOG}
    # Keep the already passing local Foundation/privacy and fileport-right
    # regression in the same actual firmware run; do not rely on UI alone.
    if target in ("files","contacts"):
        probe="/usr/local/bin/local-services"
        if not (root/probe.lstrip("/")).is_file():raise ValueError("missing local API binary")
        label="dev.idroid.phase7.group1.local-"+target
        log="/private/var/tmp/phase7-local-"+target+".log"
        jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
            "Label":label,"UserName":"mobile","RunAtLoad":True,
            "ProcessType":"Background","ProgramArguments":[probe,target],
            "StandardOutPath":log,"StandardErrorPath":log}
    probe="/usr/local/bin/fileport-capability-probe"
    if not (root/probe.lstrip("/")).is_file():raise ValueError("missing fileport regression binary")
    label="dev.idroid.phase7.group1.fileport"
    jobs["/System/Library/LaunchDaemons/"+label+".plist"]={
        "Label":label,"UserName":"mobile","RunAtLoad":True,
        "ProcessType":"Background","ProgramArguments":[probe],
        "StandardOutPath":"/private/var/tmp/phase7-fileport-capability.log",
        "StandardErrorPath":"/private/var/tmp/phase7-fileport-capability.log"}
    if fileport_owner:
        add_fileport_service(jobs)
    write(root/CACHE,prepared)
    return {"target":target,"daemons":daemons,"accounts":manifest["account_jobs"],
            "scope":"original service scheduling and isolated functional checks; no credentials or cloud data"}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("target",choices=TARGETS)
    p.add_argument("--disposable-offline",action="store_true",required=True)
    p.add_argument("--fileport-owner",action="store_true",help="Group 2 disposable synthetic rendezvous only")
    a=p.parse_args()
    print(json.dumps(stage(a.root,a.target,fileport_owner=a.fileport_owner),indent=2,sort_keys=True))
