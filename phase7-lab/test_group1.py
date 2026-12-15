import base64,copy,hashlib,json,os,socket,struct,tempfile,time,unittest
from pathlib import Path
from group1_panel import (SIZE,TUTORIAL,CONTACTS,FILES_ERROR,RECENTS,key_packet,
                          match,keyboard_grid,footer_columns,Control,difference,GLYPHS,ERROR_BACK,OFFSETS,observed_keyboard,glyph_scores)
from group1_stage import CACHE,DAEMONS,eager_original,write
from check_group1 import read_frame
from panel_capture import png

def frame(pixels,seq=1):
    return (*SIZE,seq,pixels,hashlib.sha256(pixels).hexdigest())

class Group1Tests(unittest.TestCase):
    def test_reference_sizes_and_reject_blank(self):
        for patches in (TUTORIAL,CONTACTS,FILES_ERROR,RECENTS):
            for _,_,b64 in patches:self.assertEqual(len(base64.b64decode(b64,validate=True)),108)
            for value in (0,255):
                w,h=SIZE
                self.assertFalse(match(frame(bytes([value])*(w*h*4)),patches))
        self.assertEqual(footer_columns(frame(b"\xff"*(SIZE[0]*SIZE[1]*4))),[0,0,0])
    def test_native_hid_packet(self):
        self.assertEqual(struct.unpack("<5I",key_packet(4,1)),(0x594b4449,7,4,1,0))
        self.assertEqual(struct.unpack("<5I",key_packet(0x2a,0)),(0x594b4449,7,0x2a,0,0))
        for args in ((0,1),(4,2),(0x2b,0)):
            with self.assertRaises(ValueError):key_packet(*args)
    def test_control_handshake(self):
        control=Control(0)
        try:
            self.assertFalse(control.send())
            addr=control.listener.getsockname()
            self.assertEqual(addr[0],"127.0.0.1")
            with socket.create_connection(addr,timeout=2) as client:
                client.sendall(b"IDROID-")
                control.pump();self.assertFalse(control.send())
                client.sendall(b"GROUP1\n")
                deadline=time.monotonic()+2
                while control.pending!=b"IDROID-GROUP1\n" and time.monotonic()<deadline:
                    control.pump();time.sleep(.005)
                self.assertTrue(control.send())
                with client.makefile("rb") as stream:self.assertEqual(stream.read(3),b"GO\n")
                self.assertFalse(control.send())
        finally:control.close()
    def test_control_reject_invalid_hello(self):
        control=Control(0)
        try:
            with socket.create_connection(control.listener.getsockname(),timeout=2) as client:
                client.sendall(b"WRONG\n")
                deadline=time.monotonic()+2
                while time.monotonic()<deadline:
                    control.pump()
                    if control.peer is None:
                        client.settimeout(.05)
                        try:
                            if client.recv(1)==b"":break
                        except TimeoutError:pass
                    time.sleep(.005)
                self.assertFalse(control.send());self.assertIsNone(control.peer)
        finally:control.close()
    def test_keycap_layout(self):
        w,h=SIZE;p=bytearray(b"\xc8\xc8\xc8\xff"*(w*h))
        self.assertIsNone(keyboard_grid(frame(p)))
        for n,y0,offset in ((10,.70,.05),(9,.76,.10)):
            for i in range(n):
                x0=round((offset+i*.10-.04)*w);x1=round((offset+i*.10+.04)*w)
                for y in range(round(y0*h),round((y0+.024)*h)):
                    p[4*(y*w+x0):4*(y*w+x1)]=b"\xff"*(4*(x1-x0))
        xy=keyboard_grid(frame(p));self.assertIsNotNone(xy)
        self.assertAlmostEqual(xy[0],.1,delta=.025)
        self.assertAlmostEqual(xy[1],.772,delta=.02)
    def test_translucent_native_keyboard_glyphs(self):
        w,h=SIZE
        pixels=bytearray(b"\xff"*(w*h*4))
        for x,y,b64 in GLYPHS:
            ref=base64.b64decode(b64,validate=True)
            self.assertEqual(len(ref),108)
            k=0
            for dy in OFFSETS:
                for dx in OFFSETS:
                    i=4*(round((y+dy*.003)*h)*w+round((x+dx*.004)*w))
                    pixels[i:i+3]=ref[k:k+3];k+=3
        self.assertEqual(glyph_scores(frame(pixels)),[0.0]*len(GLYPHS))
        self.assertEqual(observed_keyboard(frame(pixels)),(.107,.761))
        for value in (0,255):
            self.assertIsNone(observed_keyboard(frame(bytes([value])*(w*h*4))))
        x,y,_=GLYPHS[0]
        for dy in OFFSETS:
            for dx in OFFSETS:
                i=4*(round((y+dy*.003)*h)*w+round((x+dx*.004)*w))
                pixels[i:i+3]=b"\xff"*3
        self.assertIsNone(observed_keyboard(frame(pixels)))
        self.assertEqual(len(base64.b64decode(ERROR_BACK[2],validate=True)),108)
    def test_exact_native_job_only_scheduling(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cache=root/CACHE;cache.parent.mkdir(parents=True)
            exe=DAEMONS["fileproviderd"];binary=root/exe.lstrip("/")
            binary.parent.mkdir(parents=True);binary.write_bytes(b"fixture")
            job={"Label":"stock.provider","ProgramArguments":[exe,"--original"],
                 "UserName":"mobile","MachServices":{"stock.service":True},"EnvironmentVariables":{"A":"B"}}
            write(root/(str(CACHE)+".orig"),{"LaunchDaemons":{"stock":job}})
            prepared={"LaunchDaemons":{"stock":copy.deepcopy(job)}}
            m=eager_original(root,prepared,["fileproviderd"])
            self.assertEqual(m["fileproviderd"]["mach_services"],["stock.service"])
            self.assertEqual(prepared["LaunchDaemons"]["stock"],dict(job,RunAtLoad=True))
            with self.assertRaises(ValueError):eager_original(root,{"LaunchDaemons":{}},["fileproviderd"])
    def test_fileport_service_is_only_added_to_synthetic_job(self):
        from group1_stage import add_fileport_service,FILEPORT_JOB,FILEPORT_SERVICE
        probe={"Label":"dev.idroid.phase7.group1.fileport",
               "ProgramArguments":["/usr/local/bin/fileport-capability-probe"],
               "UserName":"mobile","RunAtLoad":True}
        stock={"Label":"stock","UserName":"root","MachServices":{"stock.service":True}}
        jobs={FILEPORT_JOB:copy.deepcopy(probe),"stock":copy.deepcopy(stock)}
        add_fileport_service(jobs)
        self.assertEqual(jobs["stock"],stock)
        self.assertEqual(jobs[FILEPORT_JOB],dict(probe,MachServices={FILEPORT_SERVICE:True}))
        with self.assertRaises(ValueError):add_fileport_service(jobs)
        for wrong in (dict(probe,UserName="root"),dict(probe,ProgramArguments=["/bin/other"]),dict(probe,Label="stock")):
            with self.assertRaises(ValueError):add_fileport_service({FILEPORT_JOB:wrong})
        jobs={FILEPORT_JOB:copy.deepcopy(probe),"stock":dict(stock,MachServices={FILEPORT_SERVICE:True})}
        before=copy.deepcopy(jobs)
        with self.assertRaises(ValueError):add_fileport_service(jobs)
        self.assertEqual(jobs,before)
    def test_provider_inventory_no_identity_changes(self):
        from group1_provider_inventory import inventory
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cache=root/CACHE;cache.parent.mkdir(parents=True)
            extension=root/"Applications/Fixture.app/PlugIns/Provider.appex"
            extension.mkdir(parents=True)
            ident="dev.idroid.fixture.provider"
            write(extension/"Info.plist",{"CFBundleIdentifier":ident,"CFBundleExecutable":"Provider",
                "NSExtension":{"NSExtensionPointIdentifier":"com.apple.fileprovider-nonui"}})
            (extension/"Provider").write_bytes(b"fixture")
            write(extension.parent.parent/"Info.plist",{"CFBundleIdentifier":"dev.idroid.fixture",
                "CFBundleExecutable":"Fixture","UIFileSharingEnabled":True,"LSSupportsOpeningDocumentsInPlace":True})
            (extension.parent.parent/"Fixture").write_bytes(b"fixture")
            doc={"AppExtensions":{ident:{"Path":"/"+str(extension.relative_to(root))}}}
            write(root/(str(CACHE)+".orig"),doc);write(cache,doc)
            before=(extension/"Info.plist").read_bytes()
            result=inventory(root)
            self.assertEqual(len(result["provider_extensions"]),1)
            p=result["provider_extensions"][0]
            self.assertTrue(p["binary_present"])
            self.assertEqual(p["prepared_cache_keys"],[ident])
            self.assertTrue(result["document_sharing_apps"][0]["opening_in_place"])
            self.assertEqual((extension/"Info.plist").read_bytes(),before)
            (extension/"Provider").unlink()
            (extension/"Provider").symlink_to("/etc/passwd")
            self.assertFalse(inventory(root)["provider_extensions"][0]["binary_present"])
    def test_scanout_integrity(self):
        w,h=SIZE;rgba=b"\x00\x01\x02\xff"*(w*h)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"frame.png").write_bytes(png(w,h,rgba))
            m={"width":w,"height":h,"sequence":5,"frame_sha256":hashlib.sha256(rgba).hexdigest()}
            (p/"frame.json").write_text(json.dumps(m))
            self.assertEqual(read_frame(p,"frame")[1][-1],m["frame_sha256"])
            m["frame_sha256"]="0"*64;(p/"frame.json").write_text(json.dumps(m))
            with self.assertRaises(ValueError):read_frame(p,"frame")
    def test_field_difference(self):
        self.assertEqual(difference(b"abc",b"abc"),0)
        self.assertGreater(difference(b"abc",b"xyz"),1)
        self.assertEqual(difference(b"",b""),999)

if __name__=="__main__":unittest.main()
