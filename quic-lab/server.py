#!/usr/bin/env python3
# Test-only loopback endpoints; no public listening socket.
import asyncio, ssl, sys
from pathlib import Path
from aioquic.asyncio import serve, QuicConnectionProtocol
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import ProtocolNegotiated, StreamDataReceived
from aioquic.h3.connection import H3Connection, H3_ALPN
from aioquic.h3.events import HeadersReceived, DataReceived
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2.events import StreamEnded

BODY=b"idroid protocol fixture\n"
class H3(QuicConnectionProtocol):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.http=None;self.sent=set()
    def quic_event_received(self,event):
        if isinstance(event,ProtocolNegotiated):
            self.http=H3Connection(self._quic)
            print("H3 ALPN",event.alpn_protocol,flush=True)
        if self.http:
            for e in self.http.handle_event(event):
                if isinstance(e,(HeadersReceived,DataReceived)) and e.stream_ended and e.stream_id not in self.sent:
                    self.sent.add(e.stream_id)
                    self.http.send_headers(e.stream_id,[(b":status",b"200"),(b"content-length",str(len(BODY)).encode()),(b"content-type",b"text/plain")])
                    self.http.send_data(e.stream_id,BODY,end_stream=True)
                    print("H3 response",e.stream_id,flush=True)
                    self.transmit()
class Echo(QuicConnectionProtocol):
    def quic_event_received(self,event):
        if isinstance(event,ProtocolNegotiated):print("QUIC ALPN",event.alpn_protocol,flush=True)
        if isinstance(event,StreamDataReceived):
            self._quic.send_stream_data(event.stream_id,event.data,end_stream=event.end_stream)
            self.transmit()
            print("QUIC echo",event.stream_id,len(event.data),event.end_stream,flush=True)
async def h2(reader,writer):
    try:
        if writer.get_extra_info("ssl_object").selected_alpn_protocol()!="h2":return
        conn=H2Connection(config=H2Configuration(client_side=False))
        conn.initiate_connection();writer.write(conn.data_to_send());await writer.drain()
        while data:=await asyncio.wait_for(reader.read(65536),timeout=30):
            for e in conn.receive_data(data):
                if isinstance(e,StreamEnded):
                    conn.send_headers(e.stream_id,[(":status","200"),("content-length",str(len(BODY))),("content-type","text/plain")])
                    conn.send_data(e.stream_id,BODY,end_stream=True)
                    print("H2 response",e.stream_id,flush=True)
            writer.write(conn.data_to_send());await writer.drain()
    except (TimeoutError,ConnectionError):pass
    finally:
        writer.close()
        try:await writer.wait_closed()
        except (ConnectionError,ssl.SSLError):pass
async def main():
    directory=Path(sys.argv[1])
    crt,key=directory/"leaf.pem",directory/"leaf.key"
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.minimum_version=ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(crt,key);tls.set_alpn_protocols(["h2"])
    h2server=await asyncio.start_server(h2,"127.0.0.1",38443,ssl=tls)
    configs=[]
    for port,alpn,protocol in [(38443,H3_ALPN,H3),(38444,["idroid-echo"],Echo)]:
        c=QuicConfiguration(is_client=False,alpn_protocols=alpn)
        c.load_cert_chain(crt,key)
        configs.append(await serve("127.0.0.1",port,configuration=c,create_protocol=protocol))
    print("READY",flush=True)
    async with h2server:await h2server.serve_forever()
asyncio.run(main())
