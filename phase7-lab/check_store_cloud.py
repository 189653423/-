#!/usr/bin/env python3
"""Require actual native exec and exact bootstrap lookups for all selected jobs."""
import argparse
import json
from pathlib import Path
from stage_store_cloud import TARGETS

def check(manifest,boot,probe,group):
    wanted=set(label for labels in TARGETS.values() for label in labels) if group=="all" else set(TARGETS[group])
    if set(manifest)!=wanted:raise ValueError("unexpected service manifest")
    log=probe.splitlines()
    result={}
    for label in sorted(wanted):
        row=manifest[label]
        result[label]={
            "native_dyld_exec":f'exec {row["executable"]}: dyld ' in boot,
            "native_bootstrap_lookup":log.count(f'store-cloud-lookup {label} {row["machService"]} kr=0 port-valid=1')==1,
        }
    finished=log.count("store-cloud-finished=1")==1 and log.count(f"store-cloud-lookups={len(wanted)}/{len(wanted)}")==1
    passed=finished and "exec /usr/local/bin/store-cloud-startup: dyld " in boot and all(all(v.values()) for v in result.values())
    return {"group":group,"scope":"native original service startup/lookup only, offline; no authentication, catalog, download, push, purchase or sync acceptance","jobs":result,"finished":finished,"passed":passed}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("group",choices=[*TARGETS,"all"])
    p.add_argument("manifest",type=Path)
    p.add_argument("boot",type=Path)
    p.add_argument("probe",type=Path)
    a=p.parse_args()
    try:out=check(json.loads(a.manifest.read_text()),a.boot.read_text(errors="replace"),a.probe.read_text(),a.group)
    except (OSError,ValueError,TypeError,KeyError) as e:out={"passed":False,"error":str(e)}
    print(json.dumps(out,indent=2,sort_keys=True))
    raise SystemExit(0 if out["passed"] else 1)
