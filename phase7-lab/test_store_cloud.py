import copy,tempfile,unittest
from pathlib import Path
from stage_store_cloud import TARGETS,JOB,PROBE,prepare_jobs
from check_store_cloud import check

class StoreCloudTests(unittest.TestCase):
    def fixture(self,root):
        original={}
        for labels in TARGETS.values():
            for i,label in enumerate(labels):
                exe="/usr/libexec/"+label.split(".")[-1]
                path=root/exe.lstrip("/")
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(b"synthetic executable fixture")
                original[label]={"Label":label,"ProgramArguments":[exe,"--original"],
                    "MachServices":{"service."+label:True},"UserName":"mobile",
                    "EnvironmentVariables":{"ORIGINAL":"1"},"KeepAlive":True,
                    "LaunchEvents":{"x":{"y":True}}}
        return original
    def test_exact_original_identity_and_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);original=self.fixture(root)
            keep={"Label":"unrelated","UserName":"root","RunAtLoad":True}
            prepared={"unrelated":keep}
            disabled={label:True for label in original}
            before=copy.deepcopy((original,prepared,disabled))
            jobs,flags,manifest=prepare_jobs(root,original,prepared,disabled,["store","cloud"])
            self.assertEqual((original,prepared,disabled),before)
            self.assertEqual(jobs["unrelated"],keep)
            self.assertEqual(set(manifest),set(original))
            self.assertFalse(flags)
            for label,job in original.items():
                expected=copy.deepcopy(job)
                expected.pop("KeepAlive");expected.pop("LaunchEvents")
                expected["RunAtLoad"]=True
                self.assertEqual(jobs[label],expected)
            self.assertTrue(any(v.get("Label")==JOB and v["ProgramArguments"]==[PROBE] for v in jobs.values()))
            boot="\n".join(f'exec {v["executable"]}: dyld 0x1000' for v in manifest.values())+"\nexec "+PROBE+": dyld 0x1000"
            log="\n".join(f'store-cloud-lookup {label} {v["machService"]} kr=0 port-valid=1' for label,v in manifest.items())+"\nstore-cloud-lookups=6/6\nstore-cloud-finished=1"
            self.assertTrue(check(manifest,boot,log,"all")["passed"])
            self.assertFalse(check(manifest,boot,log.replace("kr=0 port-valid=1","kr=5 port-valid=0",1),"all")["passed"])
            self.assertFalse(check(manifest,boot.split("\n",1)[1],log,"all")["passed"])
            self.assertFalse(check(manifest,boot,log.replace("store-cloud-finished=1",""),"all")["passed"])
    def test_fail_closed_missing_duplicate_and_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);original=self.fixture(root)
            label=TARGETS["store"][0]
            bad=copy.deepcopy(original);bad.pop(label)
            with self.assertRaises(ValueError):prepare_jobs(root,bad,{}, {},["store"])
            bad=copy.deepcopy(original);bad["duplicate"]=bad[label]
            with self.assertRaises(ValueError):prepare_jobs(root,bad,{}, {},["store"])
            with self.assertRaises(ValueError):prepare_jobs(root,original,{}, {},["store","store"])
            p=root/original[label]["ProgramArguments"][0].lstrip("/")
            p.unlink();p.symlink_to("/etc/passwd")
            with self.assertRaises(ValueError):prepare_jobs(root,original,{}, {},["store"])

if __name__=="__main__":unittest.main()
