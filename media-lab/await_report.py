import json,sys,time
from pathlib import Path
root=Path(sys.argv[1]);out=Path(sys.argv[2])
for _ in range(540):
    candidates=list((root/'private/var/mobile/Containers/Data/Application').glob('*/Documents/idroid-web-probe.json'))+list((root/'private/var/mobile/Containers/Data/System').glob('*/Documents/idroid-web-probe.json'))+list((root/'private/var/containers').glob('**/idroid-web-probe.json'))
    for p in candidates:
        try:d=json.loads(p.read_bytes())
        except (OSError,ValueError):continue
        out.write_text(json.dumps(d,indent=2))
        if d.get('status')!='running':
            print(d);sys.exit(0 if d.get('status')=='pass' and all(d.get(k,{}).get('ok') is True for k in ('dom-js','fetch','mp4','hls','finished')) else 1)
    time.sleep(2)
log=root/'private/var/tmp/webprobe-launch.log'
if log.exists():print(log.read_text(errors='replace'))
sys.exit('No completed WebKit report; boot/registration/media not verified')
