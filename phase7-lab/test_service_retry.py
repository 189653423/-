import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from panel_service_retry import fresh_live,stable_pid

class LiveGuardTests(unittest.TestCase):
    def test_missing_stale_dead_and_changed_pid(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertIsNone(fresh_live(p))
            live=p/"live.json"
            stable=p/"settings-stable.json"
            live.write_text(json.dumps({"pid":42}))
            stable.write_text(json.dumps({"pid":42,"samples":35}))
            self.assertEqual(stable_pid(p),42)
            for value in (0,43):
                live.write_text(json.dumps({"pid":value}))
                self.assertIsNone(stable_pid(p))
            live.write_text(json.dumps({"pid":42}))
            stable.write_text(json.dumps({"pid":42,"samples":34}))
            self.assertIsNone(stable_pid(p))
            stable.write_text(json.dumps({"pid":42,"samples":35}))
            os.utime(live,(time.time()-10,time.time()-10))
            self.assertIsNone(fresh_live(p))
            self.assertIsNone(stable_pid(p))
            live.write_text("invalid")
            self.assertIsNone(fresh_live(p))

if __name__=="__main__":
    unittest.main()
