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
job('decode-boot',['/usr/local/bin/decodeprobe','/private/var/tmp/idroid-clip.mp4','boot'],'/private/var/tmp/decode-boot.log')
job('raw-boot',['/usr/local/bin/rawdecode','/private/var/tmp/clip.idh','boot'],'/private/var/tmp/raw-boot.log')
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
