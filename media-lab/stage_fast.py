#!/usr/bin/env python3
"""Fast real MP4 diagnostic bootstrap. Full UI acceptance is a separate job."""
import plistlib,sys
from pathlib import Path
p=Path(sys.argv[1]);d=plistlib.loads(p.read_bytes());jobs=d['LaunchDaemons']
# Defer only UI/installer startup in this isolated disposable test.
# All original Mach service definitions and media daemons are retained.
for j in jobs.values():
    if not isinstance(j,dict):continue
    label=j.get('Label','')
    if label in ('com.apple.SpringBoard','dev.idroid.installd'):
        for k in ('RunAtLoad','KeepAlive','LaunchEvents'):j.pop(k,None)
jobs['/System/Library/LaunchDaemons/dev.idroid.fast-mp4.plist']={
    'Label':'dev.idroid.fast-mp4','UserName':'mobile','RunAtLoad':True,
    'ProcessType':'Background',
    'ProgramArguments':['/usr/local/bin/decodeprobe','/usr/local/share/idroid-media/clip.mp4','boot'],
    'StandardOutPath':'/private/var/tmp/fast-mp4.log','StandardErrorPath':'/private/var/tmp/fast-mp4.log'}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
