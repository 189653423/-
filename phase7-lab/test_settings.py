import hashlib
import tempfile
import unittest
from pathlib import Path
from check_settings import evaluate, MARKERS, PATH
from stage_settings import prepare, LABEL
from stage_accounts_api import TARGETS, CACHE, DISABLED, write, read


def evidence():
    jobs = {label: {"executable": "/usr/libexec/" + label} for label in TARGETS}
    m = {"bundle": "com.apple.Preferences", "executable": PATH,
         "candidate_url": "prefs:root=APPLE_ACCOUNT", "prepared_binary_sha256": "a" * 64,
         "account_jobs": jobs}
    boot = ["offline namespace verified", "exec " + PATH + ": dyld test"]
    boot += ["exec " + j["executable"] + ": dyld test" for j in jobs.values()]
    return m, boot, list(MARKERS), ["Preferences pid=123 guest-executable=1 guest-netns=1"]


class EvidenceTests(unittest.TestCase):
    def test_complete_scope(self):
        report = evaluate(*evidence())
        self.assertTrue(report["passed"])
        self.assertFalse(report["screen_render_verified"])
        self.assertFalse(report["login_verified"])

    def test_each_marker_required(self):
        for i in range(len(MARKERS)):
            m, boot, probe, proc = evidence()
            with self.subTest(i=i):
                self.assertFalse(evaluate(m, boot, probe[:i] + probe[i+1:], proc)["passed"])

    def test_denial_and_duplicate(self):
        for line in ("settings-failed=route-rejected", MARKERS[0]):
            m, boot, probe, proc = evidence()
            self.assertFalse(evaluate(m, boot, probe+[line], proc)["passed"])

    def test_missing_native_evidence(self):
        for i in range(len(evidence()[1])):
            m, boot, probe, proc = evidence()
            self.assertFalse(evaluate(m, boot[:i]+boot[i+1:], probe, proc)["passed"])

    def test_host_or_missing_process_rejected(self):
        for proc in ([], ["Preferences pid=123 guest-executable=0 guest-netns=1"],
                     ["Preferences pid=123 guest-executable=1 guest-netns=0"]):
            m, boot, probe, _ = evidence()
            self.assertFalse(evaluate(m, boot, probe, proc)["passed"])


class StageTests(unittest.TestCase):
    def test_stock_ui_jobs_and_native_binary_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            app = root / "Applications/Preferences.app"
            app.mkdir(parents=True)
            binary = app / "Preferences"
            binary.write_bytes(b"fixture")
            write(app / "Info.plist", {"CFBundleIdentifier": "com.apple.Preferences",
                                      "CFBundleExecutable": "Preferences"})
            (root / CACHE).parent.mkdir(parents=True)
            (root / DISABLED).parent.mkdir(parents=True)
            ui = {"Label": "com.apple.SpringBoard", "RunAtLoad": True, "KeepAlive": True}
            installer = {"Label": "dev.idroid.installd", "RunAtLoad": True}
            prepared = {"sb": ui, "installer": installer,
                        "native": {"Label": "com.apple.mobile.installd",
                                   "ProgramArguments": ["/usr/libexec/installd"]}}
            original = {label: {"Label": label, "ProgramArguments": ["/usr/libexec/" + label],
                                "UserName": "mobile", "MachServices": {label: True}}
                        for label in TARGETS}
            write(root / CACHE, {"LaunchDaemons": prepared})
            write(root / (str(CACHE) + ".orig"), {"LaunchDaemons": original})
            write(root / DISABLED, {})
            report = prepare(root)
            jobs = read(root / CACHE)["LaunchDaemons"]
            self.assertEqual(jobs["sb"], ui)
            self.assertEqual(jobs["installer"], dict(installer, StandardOutPath="/private/var/tmp/phase7-home.log", StandardErrorPath="/private/var/tmp/phase7-home.log"))
            self.assertTrue(jobs["native"]["RunAtLoad"])
            self.assertEqual(jobs["/System/Library/LaunchDaemons/" + LABEL + ".plist"]["UserName"], "mobile")
            self.assertEqual(report["prepared_binary_sha256"], hashlib.sha256(b"fixture").hexdigest())
            self.assertEqual(binary.read_bytes(), b"fixture")


if __name__ == "__main__":
    unittest.main()
