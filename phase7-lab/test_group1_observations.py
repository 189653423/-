import base64,unittest
from group1_observations import SIZE,OFFSETS,BROWSE,TEXT_A,TEXT_ABC,TEXT_EMPTY,browse_location,typed_text,StableObservation

def fixture(refs):
    w,h=SIZE
    p=bytearray(b"\xff"*(w*h*4))
    for x,y,dx,dy,data in refs:
        expected=base64.b64decode(data,validate=True)
        if len(expected)!=108:raise ValueError("invalid reference")
        k=0
        for oy in OFFSETS:
            for ox in OFFSETS:
                i=4*(round((y+oy*dy)*h)*w+round((x+ox*dx)*w))
                p[i:i+3]=expected[k:k+3];k+=3
    return (w,h,1,p,"fixture")

class ObservationsTests(unittest.TestCase):
    def test_exact_and_reject_wrong_browse(self):
        self.assertEqual(browse_location(fixture(BROWSE)),((.36,.328),[0.0]*6))
        for ref in (TEXT_A,TEXT_ABC,TEXT_EMPTY):
            self.assertIsNone(browse_location(fixture(ref)))
        self.assertIsNone(browse_location(fixture(())))
    def test_exact_text_not_arbitrary_changes(self):
        for ref,text in ((TEXT_A,"a"),(TEXT_ABC,"abc"),(TEXT_EMPTY,"")):
            self.assertEqual(typed_text(fixture(ref)),text)
        self.assertIsNone(typed_text(fixture(BROWSE)))
        self.assertIsNone(typed_text(fixture(())))
    def test_late_valid_frame_and_pid_reset(self):
        s=StableObservation()
        for t in (0,12,30):
            self.assertFalse(s.update(t,123,False,3))
        self.assertFalse(s.update(31,123,True,3))
        self.assertFalse(s.update(33,123,True,3))
        self.assertFalse(s.update(34,124,True,3))
        self.assertTrue(s.update(37,124,True,3))
        self.assertFalse(s.update(38,None,False,3))
        self.assertFalse(s.update(39,124,True,3))
        self.assertTrue(s.update(42,124,True,3))
if __name__=="__main__":unittest.main()
