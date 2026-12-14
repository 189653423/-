import unittest
from panel_service_manual import SHEET_PATCHES,sheet_scores,matches_sheet,SIZE,OFFSETS

class ManualSheetTests(unittest.TestCase):
    def test_exact_and_negative(self):
        w,h=SIZE
        pixels=bytearray(b"\xff"*(w*h*4))
        for x,y,hx in SHEET_PATCHES:
            expected=bytes.fromhex(hx)
            self.assertEqual(len(expected),108)
            k=0
            for dy in OFFSETS:
                for dx in OFFSETS:
                    i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                    pixels[i:i+3]=expected[k:k+3]
                    k+=3
        self.assertEqual(sheet_scores(w,h,pixels),[0.0]*4)
        self.assertTrue(matches_sheet(sheet_scores(w,h,pixels)))
        for v in (0,255):
            self.assertFalse(matches_sheet(sheet_scores(w,h,bytes([v])*(w*h*4))))
        self.assertIsNone(sheet_scores(1,1,b"1234"))

if __name__=="__main__":
    unittest.main()
