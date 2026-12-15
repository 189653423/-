#!/usr/bin/env python3
"""Stage the same synthetic native Fileport probe without a graphical boot."""
import argparse
from pathlib import Path
from group1_stage import FILEPORT_JOB,add_fileport_service,eager_original
from stage_account import CACHE,read,write

def stage(root,local_files=False):
    root=root.resolve(strict=True)
    probe="/usr/local/bin/fileport-capability-probe"
    binary=root/probe.lstrip("/")
    if not binary.is_file() or not binary.resolve().is_relative_to(root):
        raise ValueError("missing native fileport probe")
    prepared=read(root/CACHE)
    jobs=prepared["LaunchDaemons"]
    label="dev.idroid.phase7.group1.fileport"
    if FILEPORT_JOB in jobs or any(isinstance(v,dict) and v.get("Label")==label for v in jobs.values()):
        raise ValueError("duplicate synthetic fileport job")
    log="/private/var/tmp/phase7-fileport-capability.log"
    jobs[FILEPORT_JOB]={"Label":label,"UserName":"mobile","RunAtLoad":True,
        "ProcessType":"Background","ProgramArguments":[probe],
        "StandardOutPath":log,"StandardErrorPath":log}
    add_fileport_service(jobs)
    if local_files:
        native=root/"usr/local/bin/local-services"
        if not native.is_file() or not native.resolve().is_relative_to(root):
            raise ValueError("missing local API probe")
        eager_original(root,prepared,("filecoordinationd",))
        label="dev.idroid.phase7.headless-files"
        key="/System/Library/LaunchDaemons/"+label+".plist"
        if key in jobs or any(isinstance(v,dict) and v.get("Label")==label for v in jobs.values()):
            raise ValueError("duplicate local API probe")
        log="/private/var/tmp/phase7-local-files.log"
        jobs[key]={"Label":label,"UserName":"mobile","RunAtLoad":True,
            "ProcessType":"Background","ProgramArguments":["/usr/local/bin/local-services","files","--headless-files"],
            "StandardOutPath":log,"StandardErrorPath":log}
    write(root/CACHE,prepared)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--disposable-offline",action="store_true",required=True)
    p.add_argument("--local-files",action="store_true")
    a=p.parse_args()
    stage(a.root,a.local_files)
