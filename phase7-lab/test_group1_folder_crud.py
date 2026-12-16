import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from group1_folder_crud import lines_from_tsv,unique,empty_local,matching_dirs,FolderJourney,name_for_test
W,H=1170,2532
HEADER="level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
def row(n,label,y=400,confidence=95):
    return "".join(f"5\t1\t1\t{n}\t{60+i*110}\t{y}\t100\t30\t{confidence}\t{word}\n" for i,word in enumerate(label.split()))
def frame(n):
    return (W,H,n,b"",str(n))
class FolderTests(unittest.TestCase):
    def test_exact_unique_bounded_controls(self):
        lines=lines_from_tsv(HEADER+row(1,"New Folder")+row(2,"Delete All")+row(3,"Delete",1000,25),W,H)
        self.assertIsNotNone(unique(lines,"new folder",.07,.75))
        self.assertIsNone(unique(lines,"delete"))
        self.assertIsNone(unique(lines,"new folder",.3,.7))
        self.assertIsNone(unique(lines+lines,"new folder"))
    def test_empty_listing_not_loading_or_existing_item(self):
        title=HEADER+row(1,"On My iPhone",370)
        empty=title+row(2,"On My iPhone is Empty",1200)
        self.assertTrue(empty_local(empty,W,H))
        self.assertFalse(empty_local(title+row(2,"Fitness",1200),W,H))
        self.assertFalse(empty_local(empty+row(3,"Loading",1400),W,H))
    def test_fixture_scan_does_not_follow_links(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mobile=root/"private/var/mobile";mobile.mkdir(parents=True)
            external=root/"outside";external.mkdir()
            (external/"idrdabcdef").mkdir()
            (mobile/"alias").symlink_to(external,target_is_directory=True)
            self.assertEqual(matching_dirs(root,"idrdabcdef"),[])
            own=mobile/"Idrdabcdef";own.mkdir()
            found=matching_dirs(root,"idrdabcdef")
            self.assertEqual(len(found),1)
            self.assertEqual(found[0]["path"],"private/var/mobile/Idrdabcdef")
            with self.assertRaises(ValueError):matching_dirs(root,"../bad")
    def test_state_machine_only_acts_on_expected_native_labels(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mobile=root/"private/var/mobile";mobile.mkdir(parents=True)
            save,tap,key,long_press=Mock(),Mock(),Mock(),Mock()
            keyboard=Mock(return_value=True)
            sock=Mock();name="idrdabcdef"
            raw=HEADER+row(1,"On My iPhone",370)+row(2,"On My iPhone is Empty",1200)
            with patch("group1_folder_crud.name_for_test",return_value=name),patch("group1_folder_crud.png",return_value=b"frame"),patch("group1_folder_crud.subprocess.run") as ocr,patch("group1_folder_crud.time.monotonic",return_value=0) as clock:
                j=FolderJourney(root,root,10,frame(1),raw,save,tap,key,long_press,keyboard)
                j.begin(sock,frame(1))
                def step(seq,tsv,now):
                    clock.return_value=now;ocr.return_value.stdout=tsv.encode();j.update(sock,frame(seq),10)
                step(2,HEADER+row(1,"Delete All"),3)
                self.assertEqual(tap.call_count,1)
                step(3,HEADER+row(1,"New Folder"),9)
                self.assertEqual(j.phase,"name")
                step(4,HEADER+row(1,"untitled folder"),12)
                self.assertEqual(key.call_count,len(name))
                step(5,HEADER+row(1,name)+row(2,"Done",100),15)
                self.assertEqual(j.phase,"created")
                keyboard.return_value=False
                visible=HEADER+row(1,"On My iPhone",370)+row(2,name,800)
                step(6,visible,18)
                self.assertEqual(long_press.call_count,0)
                path=mobile/name;path.mkdir()
                step(7,visible,24)
                self.assertEqual(long_press.call_count,1)
                step(8,HEADER+row(1,name,700)+row(2,"Delete",1400),27)
                self.assertEqual(j.phase,"deleted")
                step(9,raw,30)
                self.assertFalse(j.done)
                path.rmdir()
                step(10,raw,36)
                self.assertTrue(j.done)
    def test_synthetic_name(self):
        self.assertRegex(name_for_test(),r"^idrd[a-z]{6}$")
if __name__=="__main__":unittest.main()
