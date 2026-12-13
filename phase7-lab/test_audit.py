import plistlib
import tempfile
import unittest
from pathlib import Path
from audit import CACHE, DISABLED, inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.original = Path(str(CACHE) + ".orig")
        self.akd = {"Label": "com.apple.akd", "MachServices": {"example": True}}
        self.store = {"Label": "com.apple.appstored"}
        self.save(self.original, {"LaunchDaemons": {"a": self.akd, "s": self.store}})
        self.save(CACHE, {"LaunchDaemons": {"a": self.akd}})
        self.save(DISABLED, {})

    def save(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(plistlib.dumps(value, fmt=plistlib.FMT_BINARY))

    def status(self, group, label):
        return inventory(self.root)["groups"][group][label]["state"]

    def test_registered_is_not_pass(self):
        r = inventory(self.root)
        self.assertEqual(r["native_acceptance"], "not-run")
        self.assertEqual(self.status("account", "com.apple.akd"), "registered-not-runtime-verified")

    def test_pruned(self):
        self.assertEqual(self.status("store", "com.apple.appstored"), "pruned")

    def test_missing_original(self):
        self.assertEqual(self.status("cloud", "com.apple.cloudd"), "not-in-original-cache")

    def test_disabled_map(self):
        self.save(DISABLED, {"com.apple.akd": True})
        self.assertEqual(self.status("account", "com.apple.akd"), "disabled")

    def test_disabled_job(self):
        self.save(CACHE, {"LaunchDaemons": {"a": dict(self.akd, Disabled=True)}})
        self.assertEqual(self.status("account", "com.apple.akd"), "disabled")

    def test_explicit_false(self):
        self.save(DISABLED, {"com.apple.akd": False})
        self.assertEqual(self.status("account", "com.apple.akd"), "registered-not-runtime-verified")

    def test_absent_disabled_map(self):
        (self.root / DISABLED).unlink()
        self.assertFalse(inventory(self.root)["disabled_map_present"])

    def test_duplicate_label(self):
        self.save(CACHE, {"LaunchDaemons": {"a": self.akd, "b": self.akd}})
        r = inventory(self.root)
        self.assertFalse(r["inventory_complete"])
        self.assertEqual(self.status("account", "com.apple.akd"), "ambiguous-duplicate-label")
        self.assertEqual(r["groups"]["account"]["com.apple.akd"]["prepared_count"], 2)

    def test_unrelated_duplicate(self):
        j = {"Label": "com.example.unrelated"}
        self.save(CACHE, {"LaunchDaemons": {"a": self.akd, "b": j, "c": j}})
        r = inventory(self.root)
        self.assertFalse(r["inventory_complete"])
        self.assertEqual(self.status("account", "com.apple.akd"), "registered-not-runtime-verified")
        self.assertEqual(r["inventory_issues"]["prepared"][0]["count"], 2)

    def test_missing_label(self):
        self.save(self.original, {"LaunchDaemons": {"a": self.akd, "b": {"Program": "/test"}}})
        r = inventory(self.root)
        self.assertFalse(r["inventory_complete"])
        self.assertEqual(r["inventory_issues"]["original"], [{"key": "b", "issue": "missing-job-label"}])

    def test_original_duplicate(self):
        self.save(self.original, {"LaunchDaemons": {"a": self.akd, "b": self.akd}})
        self.assertEqual(self.status("account", "com.apple.akd"), "ambiguous-duplicate-label")

    def test_invalid_job_entry(self):
        self.save(CACHE, {"LaunchDaemons": {"a": self.akd, "b": "invalid"}})
        r = inventory(self.root)
        self.assertEqual(r["inventory_issues"]["prepared"], [{"key": "b", "issue": "invalid-job-entry"}])
        self.assertFalse(r["inventory_complete"])

    def test_invalid_disabled_value(self):
        self.save(DISABLED, {"com.apple.akd": "false"})
        with self.assertRaises(ValueError):
            inventory(self.root)

    def test_invalid_mach_services(self):
        self.save(CACHE, {"LaunchDaemons": {"a": dict(self.akd, MachServices=[])}})
        with self.assertRaises(ValueError):
            inventory(self.root)

    def test_missing_cache_is_error(self):
        (self.root / CACHE).unlink()
        with self.assertRaises(OSError):
            inventory(self.root)

    def test_invalid_cache_shape(self):
        self.save(CACHE, {})
        with self.assertRaises(ValueError):
            inventory(self.root)


if __name__ == "__main__":
    unittest.main()
