import plistlib
import tempfile
import unittest
from pathlib import Path
from stage_headless_fileport import stage
from group1_stage import FILEPORT_JOB,FILEPORT_SERVICE
from stage_account import CACHE,read,write

class HeadlessStageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/CACHE).parent.mkdir(parents=True)
        self.stock={"stock":{"Label":"stock","UserName":"mobile","MachServices":{"stock.service":True}}}
        write(self.root/CACHE,{"LaunchDaemons":self.stock})
        self.probe=self.root/"usr/local/bin/fileport-capability-probe"
        self.probe.parent.mkdir(parents=True)
        self.probe.touch()
    def test_exact_native_identity_and_no_stock_changes(self):
        stage(self.root)
        jobs=read(self.root/CACHE)["LaunchDaemons"]
        self.assertEqual(jobs.pop(FILEPORT_JOB),{
            "Label":"dev.idroid.phase7.group1.fileport","UserName":"mobile",
            "RunAtLoad":True,"ProcessType":"Background",
            "ProgramArguments":["/usr/local/bin/fileport-capability-probe"],
            "StandardOutPath":"/private/var/tmp/phase7-fileport-capability.log",
            "StandardErrorPath":"/private/var/tmp/phase7-fileport-capability.log",
            "MachServices":{FILEPORT_SERVICE:True}})
        self.assertEqual(jobs,self.stock)
    def test_duplicate_rejected_without_write(self):
        stage(self.root)
        saved=(self.root/CACHE).read_bytes()
        with self.assertRaises(ValueError):stage(self.root)
        self.assertEqual(saved,(self.root/CACHE).read_bytes())
    def test_service_collision_rejected(self):
        self.stock["stock"]["MachServices"][FILEPORT_SERVICE]=True
        write(self.root/CACHE,{"LaunchDaemons":self.stock})
        saved=(self.root/CACHE).read_bytes()
        with self.assertRaises(ValueError):stage(self.root)
        self.assertEqual(saved,(self.root/CACHE).read_bytes())
    def test_missing_probe_rejected(self):
        self.probe.unlink()
        with self.assertRaises(ValueError):stage(self.root)
    def test_external_probe_rejected(self):
        self.probe.unlink()
        self.probe.symlink_to("/etc/hosts")
        with self.assertRaises(ValueError):stage(self.root)

if __name__=="__main__":unittest.main()
