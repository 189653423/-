#!/usr/bin/env python3
"""Read prepared firmware app metadata without changing stock applications."""
import json
import plistlib
import sys
from pathlib import Path

IDS={"com.apple.Preferences","com.apple.AppStore","com.apple.DocumentsApp",
     "com.apple.mobileslideshow","com.apple.MobileAddressBook","com.apple.mobilephone",
     "com.apple.MobileSMS","com.apple.mobilenotes"}

def inventory(root):
    root=root.resolve(strict=True)
    found={}
    for folder in (root/"Applications",root/"System/Applications"):
        if not folder.is_dir():
            continue
        for app in sorted(folder.glob("*.app")):
            info=app/"Info.plist"
            if not info.is_file() or not info.resolve().is_relative_to(root):
                continue
            with info.open("rb") as f:
                p=plistlib.load(f)
            identifier=p.get("CFBundleIdentifier")
            if identifier not in IDS:
                continue
            exe=p.get("CFBundleExecutable")
            if not isinstance(exe,str) or not exe or Path(exe).name!=exe:
                raise ValueError(f"invalid executable for {identifier}")
            binary=app/exe
            if identifier in found:
                raise ValueError(f"duplicate {identifier}")
            found[identifier]={"bundle":"/"+str(app.relative_to(root)),
                "executable":"/"+str(binary.relative_to(root)),
                "binary_present":binary.is_file() and binary.resolve().is_relative_to(root),
                "version":str(p.get("CFBundleShortVersionString","")),
                "schemes":sorted({s for e in p.get("CFBundleURLTypes",[]) if isinstance(e,dict)
                    for s in e.get("CFBundleURLSchemes",[]) if isinstance(s,str)})}
    return found

if __name__=="__main__":
    data=inventory(Path(sys.argv[1]))
    print(json.dumps({"scope":"prepared firmware metadata, not functional acceptance","apps":data,
        "missing":sorted(IDS-data.keys())},indent=2,sort_keys=True))
    target={"account":"com.apple.Preferences","store":"com.apple.AppStore"}[sys.argv[2]]
    sys.exit(0 if data.get(target,{}).get("binary_present") else 1)
