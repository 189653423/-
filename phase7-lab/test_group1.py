import base64,copy,hashlib,json,os,struct,tempfile,unittest
from pathlib import Path
from group1_panel import (SIZE,TUTORIAL,CONTACTS,FILES_ERROR,RECENTS,key_packet,
                          match,keyboard_grid,footer_columns,send_fifo,difference)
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
    def test_real_fifo_exchange(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"request";os.mkfifo(p,0o600)
            self.assertFalse(send_fifo(p))
            fd=os.open(p,os.O_RDONLY|os.O_NONBLOCK)
            try:
                self.assertTrue(send_fifo(p));self.assertEqual(os.read(fd,3),b"GO\n")
            finally:os.close(fd)
            fake=Path(d)/"file";fake.write_bytes(b"untouched")
            with self.assertRaises(ValueError):send_fifo(fake)
            self.assertEqual(fake.read_bytes(),b"untouched")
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
