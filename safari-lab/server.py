# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent real HTTP challenge for the actual MobileSafari application."""
import http.server, json, secrets, sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs

root = Path(sys.argv[1])
nonce = secrets.token_hex(16)
value = secrets.randbelow(900000) + 100000
root.mkdir(parents=True, exist_ok=True)
(root / "challenge.json").write_text(json.dumps({"nonce":nonce,"value":value}))
class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self, status, data, mime):
        body = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urlparse(self.path)
        ua = self.headers.get("User-Agent","")
        if u.path == "/health":
            self.answer(200,"ready","text/plain")
        elif u.path == "/safari/"+nonce:
            html = """<!doctype html><meta charset=utf-8><title>Safari native test</title><h1 id=result>Loading</h1><script>
(async()=>{
 const n=location.pathname.split('/').pop();
 const r=await fetch('/data/'+n,{cache:'no-store'});
 if(!r.ok)throw Error('fetch');
 const d=await r.json();
 const el=document.querySelector('#result');el.textContent=String(d.value*3+17);
 const sum=Array.from({length:1000},(_,i)=>i).reduce((a,b)=>a+b,0);
 if(d.nonce!==n||sum!==499500||el.textContent!==String(d.value*3+17))throw Error('DOM');
 await fetch('/proof/'+n+'?value='+encodeURIComponent(el.textContent)+'&sum='+sum,{cache:'no-store'});
})().catch(e=>{document.body.textContent=String(e)});
</script>"""
            self.answer(200,html,"text/html; charset=utf-8")
        elif u.path == "/data/"+nonce:
            self.answer(200,json.dumps({"nonce":nonce,"value":value}),"application/json")
        elif u.path == "/proof/"+nonce:
            q = parse_qs(u.query)
            valid = ("Version/" in ua and "Safari/" in ua and
                     q.get("value")==[str(value*3+17)] and q.get("sum")==["499500"])
            if not valid:
                self.answer(400,"invalid proof","text/plain");return
            tmp=root/"proof.tmp"
            tmp.write_text(json.dumps({"nonce":nonce,"value":value*3+17,"sum":499500,"user_agent":ua}))
            tmp.replace(root/"proof.json")
            self.answer(200,"pass","text/plain")
        else:
            self.answer(404,"not found","text/plain")
http.server.ThreadingHTTPServer(("127.0.0.1",38081),Handler).serve_forever()
