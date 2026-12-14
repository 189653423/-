import socket
import struct
import unittest
import zlib
from panel_capture import record, png, FRAME, POWER, SENSOR


class PanelTests(unittest.TestCase):
    def packet(self, data):
        a,b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        a.sendall(data)
        a.shutdown(socket.SHUT_WR)
        return b

    def test_control_and_real_frame(self):
        pixels = bytes(range(16))
        s = self.packet(struct.pack("<4I",POWER,1,60,0) +
                        struct.pack("<4I",SENSOR,1,10000,0) +
                        struct.pack("<4I",FRAME,2,2,7) + pixels)
        self.assertIsNone(record(s))
        self.assertIsNone(record(s))
        self.assertEqual(record(s),(2,2,7,pixels))
        with self.assertRaises(EOFError):
            record(s)

    def test_reject_bad_headers(self):
        for magic,w,h in ((0,1,1),(FRAME,0,1),(FRAME,4097,1),(FRAME,1,4097)):
            with self.subTest(magic=magic,w=w,h=h), self.assertRaises(ValueError):
                record(self.packet(struct.pack("<4I",magic,w,h,0)))

    def test_reject_truncated_frame(self):
        with self.assertRaises(EOFError):
            record(self.packet(struct.pack("<4I",FRAME,2,2,0)+b"\x00"))

    def test_png_is_lossless(self):
        pixels=bytes(range(16))
        image=png(2,2,pixels)
        self.assertEqual(image[:8],b"\x89PNG\r\n\x1a\n")
        i=8
        data=b""
        while i<len(image):
            n,tag=struct.unpack_from(">I4s",image,i)
            payload=image[i+8:i+8+n]
            self.assertEqual(zlib.crc32(tag+payload),struct.unpack_from(">I",image,i+8+n)[0])
            if tag==b"IDAT":
                data+=payload
            i+=12+n
        self.assertEqual(zlib.decompress(data),b"\0"+pixels[:8]+b"\0"+pixels[8:])


if __name__ == "__main__":
    unittest.main()
