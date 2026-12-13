#!/usr/bin/env python3
import plistlib,sys
from pathlib import Path
p=Path(sys.argv[1]);d=plistlib.loads(p.read_bytes())
def job(name,args,log,user='mobile'):
    d['LaunchDaemons']['/System/Library/LaunchDaemons/dev.idroid.'+name+'.plist']={
        'Label':'dev.idroid.'+name,'UserName':user,'RunAtLoad':True,
        'ProcessType':'Background','ProgramArguments':args,
        'StandardOutPath':log,'StandardErrorPath':log}
job('webprobe-launch',['/usr/local/bin/launchprobe'],'/private/var/tmp/webprobe-launch.log')
# Start actual media probes via the same launchd bootstrap as the system
# services, rather than a second isolated guest process with no Mach services.
job('media-sequence',['/usr/local/bin/media-sequence'],'/private/var/tmp/media-sequence.log')
installers=[v for v in d["LaunchDaemons"].values() if isinstance(v,dict) and any(str(a).endswith("/idroid-installd") for a in v.get("ProgramArguments",[]))]
assert len(installers)==1, "Expected exactly one real iDroid installer job"
installers[0].update(StandardOutPath="/private/var/tmp/installer-diagnostic.log",StandardErrorPath="/private/var/tmp/installer-diagnostic.log")
native_installd=[v for v in d["LaunchDaemons"].values() if isinstance(v,dict) and any(str(a).endswith("/installd") for a in v.get("ProgramArguments",[]))]
assert len(native_installd)==1, "Expected real native installd"
native_installd[0]["RunAtLoad"]=True
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
