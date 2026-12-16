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

    def prepare_local(self):
        native=self.root/"usr/local/bin/local-services"
        native.touch()
        coordinator=self.root/"usr/sbin/filecoordinationd"
        coordinator.parent.mkdir(parents=True)
        coordinator.touch()
        stock={"Label":"com.apple.filecoordinationd","ProgramArguments":["/usr/sbin/filecoordinationd"],
               "UserName":"mobile","MachServices":{"com.apple.filecoordination":True}}
        jobs=dict(self.stock, coordinator=stock)
        write(self.root/CACHE,{"LaunchDaemons":jobs})
        write(self.root/(str(CACHE)+".orig"),{"LaunchDaemons":jobs})
        return stock

    def test_local_scope_preserves_coordinator_identity(self):
        stock=self.prepare_local()
        stage(self.root,True)
        jobs=read(self.root/CACHE)["LaunchDaemons"]
        self.assertEqual(jobs["coordinator"],dict(stock,RunAtLoad=True))
        job=jobs["/System/Library/LaunchDaemons/dev.idroid.phase7.headless-files.plist"]
        self.assertEqual(job["ProgramArguments"],["/usr/local/bin/local-services","files","--headless-files"])
        self.assertEqual(job["UserName"],"mobile")
        self.assertEqual(jobs["stock"],self.stock["stock"])

    def test_missing_local_binary_never_commits_partial_stage(self):
        self.prepare_local()
        (self.root/"usr/local/bin/local-services").unlink()
        saved=(self.root/CACHE).read_bytes()
        with self.assertRaises(ValueError):stage(self.root,True)
        self.assertEqual(saved,(self.root/CACHE).read_bytes())

    def test_headless_acceptance_requires_native_evidence(self):
        from check_headless_files import evaluate
        probe="\n".join(("diagnostic-headless-files=1","local-mode=files","foundation-atomic-roundtrips=16",
                         "foundation-rename-enumeration=pass","foundation-coordinated-roundtrips=8",
                         "foundation-delete=pass","vnode-native-kevent=pass","local-finished=1"))
        boot="offline namespace verified\nexec /usr/local/bin/local-services: dyld fixture\nexec /usr/sbin/filecoordinationd: dyld fixture"
        self.assertTrue(evaluate(probe,boot)["passed"])
        for marker in probe.splitlines():
            self.assertFalse(evaluate(probe.replace(marker,""),boot)["passed"],marker)
        for marker in boot.splitlines():
            self.assertFalse(evaluate(probe,boot.replace(marker,""))["passed"],marker)
        self.assertFalse(evaluate(probe+"\nvnode-native-failed=write",boot)["passed"])

if __name__=="__main__":unittest.main()
