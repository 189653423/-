import unittest
from check_local_services import PATTERNS,check
class EvidenceTests(unittest.TestCase):
    def test_strict_files(self):
        lines=["local-mode=files",*PATTERNS["files"],"local-finished=1"]
        self.assertTrue(check("files","\n".join(lines))["passed"])
        for i in range(len(lines)):
            self.assertFalse(check("files","\n".join(lines[:i]+lines[i+1:]))["passed"])
        self.assertFalse(check("files","\n".join(lines+["local-failed=cleanup domain=NSCocoaErrorDomain code=1"]))["passed"])
        self.assertFalse(check("files","\n".join(lines+lines))["passed"])
    def test_status_not_data(self):
        for mode,lines in {
            "contacts":["contacts-authorization-status=0"],
            "photos":["photos-readwrite-status=2","photos-addonly-status=0"],
            "provider":["provider-caller-domain-count=0"]
        }.items():
            text="\n".join(["local-mode="+mode,*lines,"local-finished=1"])
            self.assertTrue(check(mode,text)["passed"])
            self.assertFalse(check(mode,text.replace("local-finished=1","local-failed=denied domain=NSCocoaErrorDomain code=1"))["passed"])
        self.assertFalse(check("contacts","local-mode=contacts\ncontacts-authorization-status=9\nlocal-finished=1")["passed"])
if __name__=="__main__":
    unittest.main()
