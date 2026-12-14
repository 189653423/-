#!/usr/bin/env python3
"""Read only stock provider extension and local-document app declarations.

This identifies missing firmware components or metadata, not registered
runtime providers. Never edits bundle plists, identities, or user containers.
"""
import json
import os
import plistlib
import sys
from pathlib import Path
from stage_accounts_api import CACHE, read

ROOTS=("Applications","System/Applications","System/Library/PrivateFrameworks",
       "System/Library/Frameworks","System/Library/ExtensionKit/Extensions",
       "System/Library/Extensions","private/var/staged_system_apps")
def safe_info(root,bundle):
    p=bundle/"Info.plist"
    if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root):return None
    if p.stat().st_size>4*1024*1024:return None
    try:
        info=read(p)
        return info if isinstance(info,dict) else None
    except (OSError,ValueError,plistlib.InvalidFileException):return None

def describe(root,bundle,info):
    exe=info.get("CFBundleExecutable")
    candidate=bundle/exe if isinstance(exe,str) and exe and Path(exe).name==exe and exe not in (".","..") else None
    return {"path":"/"+str(bundle.relative_to(root)),"bundle_id":info.get("CFBundleIdentifier"),
            "executable":exe,"binary_present":bool(candidate and candidate.is_file() and candidate.resolve().is_relative_to(root))}

def inventory(root):
    root=root.resolve(strict=True)
    providers=[];sharing=[];unreadable=[]
    seen=set()
    for part in ROOTS:
        start=root/part
        if not start.is_dir() or not start.resolve().is_relative_to(root):continue
        for directory,dirs,_ in os.walk(start,followlinks=False):
            here=Path(directory)
            dirs[:]=sorted(x for x in dirs if not (here/x).is_symlink() and x not in ("_CodeSignature","Resources","Frameworks","Headers","Modules"))
            if here.suffix not in (".appex",".app",".xpc"):continue
            if here in seen:continue
            seen.add(here)
            info=safe_info(root,here)
            if info is None:
                if here.suffix==".appex":unreadable.append("/"+str(here.relative_to(root)))
                continue
            n=info.get("NSExtension")
            e=info.get("EXAppExtensionAttributes")
            points=[x for x in ((n or {}).get("NSExtensionPointIdentifier") if isinstance(n,dict) else None,
                                 (e or {}).get("EXExtensionPointIdentifier") if isinstance(e,dict) else None)
                    if isinstance(x,str)]
            if any("fileprovider" in x.casefold() or "documentprovider" in x.casefold() for x in points):
                providers.append(dict(describe(root,here,info),extension_points=points))
            if here.suffix==".app" and info.get("UIFileSharingEnabled") is True:
                sharing.append(dict(describe(root,here,info),opening_in_place=info.get("LSSupportsOpeningDocumentsInPlace") is True))
    original=read(root/(str(CACHE)+".orig")).get("AppExtensions",{})
    prepared=read(root/CACHE).get("AppExtensions",{})
    for item in providers:
        ident=item["bundle_id"];path=item["path"]
        def matching(entries):
            if not isinstance(entries,dict):return []
            return sorted(str(k) for k,v in entries.items() if isinstance(k,str) and
                ((isinstance(ident,str) and ident and (ident==k or ident in str(v))) or path in k or path in str(v)))
        item["original_cache_keys"]=matching(original)
        item["prepared_cache_keys"]=matching(prepared)
    return {"scope":"read-only stock bundle metadata; runtime registration and caller access unverified",
            "provider_extensions":sorted(providers,key=lambda x:x["path"]),
            "document_sharing_apps":sorted(sharing,key=lambda x:x["path"]),
            "unreadable_extension_plists":sorted(unreadable)}

if __name__=="__main__":
    print(json.dumps(inventory(Path(sys.argv[1])),indent=2,sort_keys=True))
