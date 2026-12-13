#!/usr/bin/env python3
# Positive control: both local servers must serve a certificate-verified
# request over their actual protocols before the iOS probe is attempted.
import asyncio,ssl,sys
from pathlib import Path
from aioquic.asyncio import connect,QuicConnectionProtocol
from aioquic.h3.connection import H3Connection,H3_ALPN
from aioquic.h3.events import HeadersReceived,DataReceived
from aioquic.quic.configuration import QuicConfiguration
from h2.connection import H2Connection
from h2.events import ResponseReceived,DataReceived as H2Data,StreamEnded

class Client(QuicConnectionProtocol):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self.http=H3Connection(self._quic);self.response=asyncio.get_running_loop().create_future()
        self.body=bytearray();self.status=None
    def quic_event_received(self,event):
        for item in self.http.handle_event(event):
            if isinstance(item,HeadersReceived):self.status=dict(item.headers).get(b':status')
            if isinstance(item,DataReceived):
                self.body.extend(item.data)
                if item.stream_ended and not self.response.done():self.response.set_result((self.status,bytes(self.body)))
    async def get(self):
        stream=self._quic.get_next_available_stream_id()
        self.http.send_headers(stream,[(b':method',b'GET'),(b':scheme',b'https'),(b':authority',b'127.0.0.1:38443'),(b':path',b'/host-check')],end_stream=True)
        self.transmit();return await asyncio.wait_for(self.response,10)

async def main():
    ca=str(Path(sys.argv[1])/'ca.pem')
    q=QuicConfiguration(is_client=True,alpn_protocols=H3_ALPN,server_name='localhost')
    q.load_verify_locations(cafile=ca)
    async with connect('127.0.0.1',38443,configuration=q,create_protocol=Client) as client:
        assert await client.get()==(b'200',b'idroid-h3')
    tls=ssl.create_default_context(cafile=ca);tls.set_alpn_protocols(['h2'])
    r,w=await asyncio.open_connection('127.0.0.1',38444,ssl=tls,server_hostname='localhost')
    assert w.get_extra_info('ssl_object').selected_alpn_protocol()=='h2'
    c=H2Connection();c.initiate_connection()
    c.send_headers(1,[(b':method',b'GET'),(b':scheme',b'https'),(b':authority',b'127.0.0.1:38444'),(b':path',b'/host-check')],end_stream=True)
    w.write(c.data_to_send());await w.drain()
    status=None;body=bytearray();done=False
    while not done:
        data=await asyncio.wait_for(r.read(65536),10);assert data
        for e in c.receive_data(data):
            if isinstance(e,ResponseReceived):status=dict(e.headers).get(b':status')
            if isinstance(e,H2Data):body.extend(e.data);c.acknowledge_received_data(e.flow_controlled_length,e.stream_id)
            if isinstance(e,StreamEnded):done=True
        w.write(c.data_to_send());await w.drain()
    assert status==b'200' and body==b'idroid-h2'
    w.close();await w.wait_closed()
    print('PASS: independent certificate-verified HTTP/2 and HTTP/3 fixture clients')
asyncio.run(main())
