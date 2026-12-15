#!/usr/bin/env python3
"""Stage the same synthetic native Fileport probe without a graphical boot."""
import argparse
from pathlib import Path
from group1_stage import FILEPORT_JOB,add_fileport_service
from stage_account import CACHE,read,write

def stage(root):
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
    write(root/CACHE,prepared)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--disposable-offline",action="store_true",required=True)
    a=p.parse_args()
    stage(a.root)
