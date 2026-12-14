import unittest
from panel_service_keyboard import FORM_PATCHES,form_scores,matches_form,bottom_digest,SIZE,OFFSETS,resume_phase

class EmptyFormTests(unittest.TestCase):
    def test_exact_and_reject_blank(self):
        w,h=SIZE
        pixels=bytearray(b"\xff"*(w*h*4))
        for x,y,hx in FORM_PATCHES:
            expected=bytes.fromhex(hx)
            self.assertEqual(len(expected),108)
            k=0
            for dy in OFFSETS:
                for dx in OFFSETS:
                    i=4*(round((y+dy*.0075)*h)*w+round((x+dx*.012)*w))
                    pixels[i:i+3]=expected[k:k+3]
                    k+=3
        self.assertEqual(form_scores(w,h,pixels),[0.0]*3)
        self.assertTrue(matches_form(form_scores(w,h,pixels)))
        for v in (0,255):
            self.assertFalse(matches_form(form_scores(w,h,bytes([v])*(w*h*4))))
        self.assertIsNone(form_scores(1,1,b"1234"))
    def test_late_launch_during_retry(self):
        self.assertEqual(resume_phase(0,1,{"pid":9936},True),1)
        self.assertEqual(resume_phase(0,1,{"pid":9936},False),0)
        self.assertEqual(resume_phase(0,1,{"pid":0},True),0)
        self.assertEqual(resume_phase(0,0,{"pid":9936},True),0)
        self.assertEqual(resume_phase(0,1,None,True),0)
        self.assertEqual(resume_phase(2,1,{"pid":9936},True),2)
    def test_bottom_region(self):
        w,h=SIZE
        p=bytearray(w*h*4)
        baseline=bottom_digest(w,h,p)
        p[0]=1
        self.assertEqual(bottom_digest(w,h,p),baseline)
        p[-1]=1
        self.assertNotEqual(bottom_digest(w,h,p),baseline)

if __name__=="__main__":
    unittest.main()
