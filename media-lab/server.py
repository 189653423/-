import http.server, re, sys, time
from pathlib import Path
from functools import partial
class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map={**http.server.SimpleHTTPRequestHandler.extensions_map,'.m3u8':'application/vnd.apple.mpegurl','.ts':'video/mp2t','.mp4':'video/mp4'}
    def do_GET(self):
        if self.path.split('?',1)[0]=='/close-test':
            # Real HTTP/1 response: split header/body, then normal FIN.
            body=b'{"value":42}\n'
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)));self.send_header('Connection','close')
            self.end_headers();self.wfile.flush();time.sleep(.02)
            self.wfile.write(body);self.wfile.flush();self.close_connection=True
            return
        return super().do_GET()
    def send_head(self):
        path=Path(self.translate_path(self.path)); r=self.headers.get('Range')
        if not path.is_file() or not r:
            self.remaining=None
            return super().send_head()
        length=path.stat().st_size; m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
        if not m or not any(m.groups()):self.send_error(416);return None
        a,b=m.groups();start=int(a) if a else max(0,length-int(b));end=min(length-1,int(b)) if a and b else length-1
        if start>end or start>=length:self.send_error(416);return None
        f=path.open('rb');f.seek(start);self.remaining=end-start+1
        self.send_response(206);self.send_header('Content-Type',self.guess_type(str(path)));self.send_header('Content-Length',str(self.remaining));self.send_header('Accept-Ranges','bytes');self.send_header('Content-Range',f'bytes {start}-{end}/{length}');self.end_headers();return f
    def copyfile(self,source,outputfile):
        left=getattr(self,'remaining',None)
        if left is None:return super().copyfile(source,outputfile)
        while left:
            buf=source.read(min(left,65536))
            if not buf:break
            outputfile.write(buf);left-=len(buf)
http.server.ThreadingHTTPServer(('127.0.0.1',38080),partial(Handler,directory=sys.argv[1])).serve_forever()
