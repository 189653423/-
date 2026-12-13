import unittest
from check_accounts_api import evaluate, evaluate_split


GOOD = [
    "accounts-step=known-type",
    "known-type error-domain=none error-code=0",
    "known-type-match=1",
    "accounts-step=missing-account",
    "missing-account error-domain=none error-code=0",
    "missing-account-empty=1",
    "accounts-step=enumeration",
    "enumeration error-domain=none error-code=0",
    "enumeration-count=0",
    "accounts-api-checks=3/3",
    "accounts-probe-finished",
]


class EvidenceTests(unittest.TestCase):
    def test_complete(self):
        self.assertTrue(evaluate(GOOD)["passed"])

    def test_empty(self):
        self.assertFalse(evaluate([])["passed"])

    def test_missing_each_required_marker(self):
        for i in range(len(GOOD)):
            with self.subTest(i=i):
                self.assertFalse(evaluate(GOOD[:i] + GOOD[i+1:])["passed"])

    def test_missing_account_denial(self):
        denied = [line if line != GOOD[4] else "missing-account error-domain=ACErrorDomain error-code=7" for line in GOOD]
        self.assertFalse(evaluate(denied)["passed"])

    def test_duplicate(self):
        self.assertFalse(evaluate(GOOD[:-1]+[GOOD[2], GOOD[-1]])["passed"])

    def test_out_of_order(self):
        self.assertFalse(evaluate([GOOD[1],GOOD[0]]+GOOD[2:])["passed"])

    def test_explicit_error(self):
        self.assertFalse(evaluate(GOOD[:-1]+["accounts-failed=denied", GOOD[-1]])["passed"])

    def test_trailing_output(self):
        self.assertFalse(evaluate(GOOD+["unexpected exit"])["passed"])

    def test_empty_only(self):
        self.assertFalse(evaluate(["enumeration-count=0","accounts-probe-finished"])["passed"])


def split_good():
    return {
        "known-type": ["accounts-step=known-type", "known-type error-domain=none error-code=0",
                       "known-type-result-class=ACAccountType", "known-type-match=1", "accounts-probe-finished"],
        "missing-account": ["accounts-step=missing-account", "missing-account error-domain=none error-code=0",
                            "missing-account-result-class=nil", "missing-account-empty=1", "accounts-probe-finished"],
        "enumeration": ["accounts-step=enumeration", "enumeration error-domain=none error-code=0",
                        "enumeration-result-class=__NSArray0", "enumeration-count=0", "accounts-probe-finished"],
    }


class SplitEvidenceTests(unittest.TestCase):
    def test_all(self):
        self.assertTrue(evaluate_split(split_good())["passed"])

    def test_hang_does_not_hide_other_operations(self):
        logs = split_good()
        logs["known-type"] = ["accounts-step=known-type"]
        result = evaluate_split(logs)
        self.assertFalse(result["passed"])
        self.assertEqual(result["checks"], 2)
        self.assertFalse(result["operations"]["known-type"]["finished"])

    def test_each_marker_required(self):
        for mode, lines in split_good().items():
            for i in range(len(lines)):
                logs = split_good()
                logs[mode] = lines[:i] + lines[i+1:]
                with self.subTest(mode=mode, marker=i):
                    self.assertFalse(evaluate_split(logs)["passed"])

    def test_nil_type_rejected(self):
        logs = split_good()
        logs["known-type"][2] = "known-type-result-class=nil"
        self.assertFalse(evaluate_split(logs)["passed"])

    def test_denial_rejected(self):
        logs = split_good()
        logs["missing-account"][1] = "missing-account error-domain=ACErrorDomain error-code=7"
        self.assertFalse(evaluate_split(logs)["passed"])

    def test_duplicate_and_wrong_mode_rejected(self):
        for bad in ("known-type-match=1", "accounts-step=enumeration", "known-type-result-class=ACAccountType"):
            logs = split_good()
            logs["known-type"].insert(-1, bad)
            self.assertFalse(evaluate_split(logs)["passed"])

    def test_old_log_cannot_fill_missing_operation(self):
        logs = split_good()
        logs["known-type"] = logs["enumeration"]
        self.assertFalse(evaluate_split(logs)["passed"])


if __name__ == "__main__":
    unittest.main()
