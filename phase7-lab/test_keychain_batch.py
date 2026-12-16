#!/usr/bin/env python3
import unittest
from check_keychain_batch import evaluate

class KeychainEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.logs={
          "seed":"absent status=-25300 expected=-25300\nadd status=0 expected=0\nduplicate status=-25299 expected=-25299\nread-initial status=0 expected=0\nupdate status=0 expected=0\nread-updated status=0 expected=0\ndone",
          "cross":"other-own-add status=0 expected=0\nother-own-read status=0 expected=0\nother-own-delete status=0 expected=0\nforeign-read status=-25300 no-data=1\nforeign-add status=-34018 expected=-34018\nforeign-update status=-34018\nforeign-delete status=-25300\ndone",
          "verify":"reboot-read status=0 expected=0\ndelete status=0 expected=0\ndeleted status=-25300 expected=-25300\ndone"}
        self.seed="offline namespace verified\nexec /usr/local/bin/phase7-key-owner: dyld fixture\nexec /usr/local/bin/phase7-key-other: dyld fixture"
        self.verify="offline namespace verified\nexec /usr/local/bin/phase7-key-owner: dyld fixture"
    def test_complete(self):
        self.assertTrue(evaluate(self.logs,self.seed,self.verify)["passed"])
    def test_each_marker_required(self):
        for mode,log in self.logs.items():
            for i,line in enumerate(log.splitlines()):
                changed=dict(self.logs)
                changed[mode]="\n".join(l for j,l in enumerate(log.splitlines()) if j!=i)
                self.assertFalse(evaluate(changed,self.seed,self.verify)["passed"],(mode,line))
    def test_unauthorized_mutation_not_accepted(self):
        for op in ("foreign-update status=-34018","foreign-delete status=-25300"):
            changed=dict(self.logs)
            changed["cross"]=changed["cross"].replace(op,op.split("=")[0]+"=0")
            self.assertFalse(evaluate(changed,self.seed,self.verify)["passed"])
    def test_failed_or_duplicate_marker(self):
        for extra in ("\nfailed","\ndone","\nforeign-delete status=0"):
            changed=dict(self.logs)
            changed["cross"]+=extra
            self.assertFalse(evaluate(changed,self.seed,self.verify)["passed"])
    def test_actual_execution_and_offline_required(self):
        self.assertFalse(evaluate(self.logs,"",self.verify)["passed"])
        self.assertFalse(evaluate(self.logs,self.seed,"")["passed"])
        self.assertFalse(evaluate(self.logs,self.seed.replace("offline namespace verified",""),self.verify)["passed"])
if __name__=="__main__":unittest.main()
