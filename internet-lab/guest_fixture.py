#!/usr/bin/env python3
# Test-only fixture, no real domains or external connections.
import os, socket, struct, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body=b"idroid guest network fixture\n"
        self.send_response(200)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def record(family, addr):
    raw=struct.pack("=H",family)+bytes(2)
    raw+=socket.inet_pton(family,addr)
    if family==socket.AF_INET: raw+=bytes(8)
    else: raw=raw[:4]+bytes(4)+raw[4:]+bytes(4)
    return struct.pack("!6I",1,0,family,1,6,len(raw))+raw+bytes(4)

def answer(c):
    with c:
        c.settimeout(8)
        q=b""
        while not q.endswith(b"\0"):
            b=c.recv(320)
            if not b or len(q)+len(b)>320:return
            q+=b
        args=q[:-1].decode("ascii").split()
        if len(args)!=8 or args[0]!="getaddrinfo":return
        name=args[1];family=int(args[4])
        if name.startswith("absent."): payload=b"401\0"+struct.pack("!I",4)+struct.pack("=i",8)
        elif name.startswith("transient."): payload=b"401\0"+struct.pack("!I",4)+struct.pack("=i",2)
        elif name.startswith("dual.") or name.startswith("truncated."):
            payload=b"222\0"
            if family in (0,10):payload+=record(socket.AF_INET6,"2001:db8::42".replace("42","2a"))
            if family in (0,2):payload+=record(socket.AF_INET,"192.0.2.42")
            payload+=bytes(4)
            if name.startswith("truncated."):payload=payload[:-1]
        else: payload=b"401\0"+struct.pack("!I",4)+struct.pack("=i",8)
        for b in payload:
            c.sendall(bytes([b]))

path=sys.argv[1]
s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
s.bind(path);os.chmod(path,0o777);s.listen(16)
http=ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=http.serve_forever,daemon=True).start()
print(http.server_port,flush=True)
while True:
    c,_=s.accept()
    threading.Thread(target=answer,args=(c,),daemon=True).start()
