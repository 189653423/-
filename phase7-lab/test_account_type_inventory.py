import plistlib
import tempfile
import unittest
from pathlib import Path
from account_type_inventory import inventory, ROOTS


class InventoryTests(unittest.TestCase):
    def test_static_resources_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            resources = root / ROOTS[0]
            resources.mkdir(parents=True)
            data = {"types": [{"id": "com.apple.account.iCloud"}, {"id": "com.apple.account.IMAP"}],
                    "other": "not-an-account-type"}
            (resources / "Types.plist").write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
            (resources / "Invalid.plist").write_text("<plist><dict>")
            private = root / "private/var/mobile/Library/Accounts"
            private.mkdir(parents=True)
            sensitive = private / "private.plist"
            sensitive.write_bytes(plistlib.dumps({"id": "com.apple.account.private"}))
            (resources / "linked.plist").symlink_to(sensitive)
            report = inventory(root)
            self.assertTrue(report["icloud_exact_identifier_present"])
            self.assertEqual(report["identifiers"], ["com.apple.account.IMAP", "com.apple.account.iCloud"])
            self.assertEqual(len(report["resources"]), 2)
            self.assertEqual(len(report["errors"]), 1)

    def test_absence_is_not_fabricated(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = inventory(Path(tmp))
            self.assertFalse(report["icloud_exact_identifier_present"])
            self.assertEqual(report["identifiers"], [])
            self.assertFalse(any(report["directories"].values()))


if __name__ == "__main__":
    unittest.main()
