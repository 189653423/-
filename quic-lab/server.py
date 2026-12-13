#!/usr/bin/env python3
# Only loopback endpoints; H3 port has no TCP listener and H2 port has no UDP.
import asyncio, ssl, sys
from pathlib import Path
from aioquic.asyncio import serve, QuicConnectionProtocol
from aioquic.h3.connection import H3_ALPN, H3Connection
from aioquic.h3.events import HeadersReceived
from aioquic.quic.configuration import QuicConfiguration
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2.events import RequestReceived, DataReceived

class H3(QuicConnectionProtocol):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.http=H3Connection(self._quic)
    def quic_event_received(self,event):
        for item in self.http.handle_event(event):
            if isinstance(item,HeadersReceived):
                path=dict(item.headers).get(b':path',b'')
                if path not in (b'/guest-check',b'/host-check'):
                    self.http.send_headers(item.stream_id,[(b':status',b'404')],end_stream=True)
                else:
                    print('H3',path.decode(),flush=True)
                    self.http.send_headers(item.stream_id,[(b':status',b'200'),(b'content-length',b'9')])
                    self.http.send_data(item.stream_id,b'idroid-h3',end_stream=True)
                self.transmit()

async def h2_server(reader,writer):
    try:
        if writer.get_extra_info('ssl_object').selected_alpn_protocol()!='h2':return
        conn=H2Connection(H2Configuration(client_side=False))
        conn.initiate_connection();writer.write(conn.data_to_send());await writer.drain()
        while data:=await reader.read(65536):
            for event in conn.receive_data(data):
                if isinstance(event,RequestReceived):
                    path=dict(event.headers).get(b':path',b'')
                    if path not in (b'/guest-check',b'/host-check'):
                        conn.send_headers(event.stream_id,[(b':status',b'404')],end_stream=True)
                    else:
                        print('H2',path.decode(),flush=True)
                        conn.send_headers(event.stream_id,[(b':status',b'200'),(b'content-length',b'9')])
                        conn.send_data(event.stream_id,b'idroid-h2',end_stream=True)
                elif isinstance(event,DataReceived):
                    conn.acknowledge_received_data(event.flow_controlled_length,event.stream_id)
            writer.write(conn.data_to_send());await writer.drain()
    finally:
        writer.close()
        try:await writer.wait_closed()
        except (ConnectionError,ssl.SSLError):pass

async def main():
    directory=Path(sys.argv[1])
    cfg=QuicConfiguration(is_client=False,alpn_protocols=H3_ALPN)
    cfg.load_cert_chain(directory/'server.pem',directory/'server.key')
    quic=await serve('127.0.0.1',38443,configuration=cfg,create_protocol=H3)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version=ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(directory/'server.pem',directory/'server.key')
    tls.set_alpn_protocols(['h2'])
    tcp=await asyncio.start_server(h2_server,'127.0.0.1',38444,ssl=tls)
    print('READY',flush=True)
    async with tcp:
        try:await tcp.serve_forever()
        finally:quic.close()
asyncio.run(main())
