import plistlib
import struct
import tempfile
import unittest
from pathlib import Path
from panel_services import SETTINGS_PATCHES, settings_scores, matches_settings, touch_packet, SIZE, OFFSETS, TOUCH
from panel_ui import home_scores, matches_home
from service_inventory import inventory

class GuardTests(unittest.TestCase):
    def reference(self):
        w,h=SIZE
        pixels=bytearray(b"\xff"*(w*h*4))
        for x,y,hexdata in SETTINGS_PATCHES:
            data=bytes.fromhex(hexdata)
            self.assertEqual(len(data),108)
            k=0
            for dy in OFFSETS:
                for dx in OFFSETS:
                    i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                    pixels[i:i+3]=data[k:k+3]
                    k+=3
        return pixels

    def test_exact_sample_and_non_home(self):
        p=self.reference()
        self.assertEqual(settings_scores(*SIZE,p),[0.0]*4)
        self.assertTrue(matches_settings(settings_scores(*SIZE,p)))
        self.assertFalse(matches_home(home_scores(*SIZE,p)))

    def test_reject_blank_wrong_size_and_missing_anchor(self):
        w,h=SIZE
        for color in (0,255):
            self.assertFalse(matches_settings(settings_scores(w,h,bytes([color])*(w*h*4))))
        self.assertIsNone(settings_scores(1,1,b"1234"))
        p=self.reference()
        x,y,_=SETTINGS_PATCHES[2]
        for dy in OFFSETS:
            for dx in OFFSETS:
                i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                p[i:i+3]=b"\x00"*3
        self.assertFalse(matches_settings(settings_scores(w,h,p)))

    def test_touch_wire_and_bounds(self):
        for phase in (0,2):
            m,f,p,x,y=struct.unpack("<IIIff",touch_packet(.5,.245,phase))
            self.assertEqual((m,f,p),(TOUCH,0,phase))
            self.assertAlmostEqual(x,.5)
            self.assertAlmostEqual(y,.245)
        for args in ((0,.5,0),(.5,1,2),(.5,.5,3)):
            with self.assertRaises(AssertionError):
                touch_packet(*args)

class InventoryTests(unittest.TestCase):
    def test_original_bundle_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            app=root/"Applications"/"AppStore.app"
            app.mkdir(parents=True)
            data={"CFBundleIdentifier":"com.apple.AppStore","CFBundleExecutable":"AppStore"}
            (app/"Info.plist").write_bytes(plistlib.dumps(data))
            (app/"AppStore").write_bytes(b"fixture")
            self.assertEqual(inventory(root)["com.apple.AppStore"]["executable"],"/Applications/AppStore.app/AppStore")
            self.assertTrue(inventory(root)["com.apple.AppStore"]["binary_present"])
            (app/"AppStore").unlink()
            self.assertFalse(inventory(root)["com.apple.AppStore"]["binary_present"])
            (app/"AppStore").symlink_to("/etc/passwd")
            self.assertFalse(inventory(root)["com.apple.AppStore"]["binary_present"])
            data["CFBundleExecutable"]="../outside"
            (app/"Info.plist").write_bytes(plistlib.dumps(data))
            with self.assertRaises(ValueError):
                inventory(root)

if __name__=="__main__":
    unittest.main()
