import plistlib,sys
from pathlib import Path
p=Path(sys.argv[1]);d=plistlib.loads(p.read_bytes())
d['LaunchDaemons']['/System/Library/LaunchDaemons/dev.idroid.webprobe-launch.plist']={'Label':'dev.idroid.webprobe-launch','UserName':'mobile','RunAtLoad':True,'StartInterval':180,'POSIXSpawnType':'Interactive','ProcessType':'Interactive','ProgramArguments':['/usr/local/bin/launchprobe'],'StandardOutPath':'/private/var/tmp/webprobe-launch.log','StandardErrorPath':'/private/var/tmp/webprobe-launch.log'}
p.write_bytes(plistlib.dumps(d,fmt=plistlib.FMT_BINARY))
