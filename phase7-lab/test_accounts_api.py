import unittest
from check_accounts_api import evaluate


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


if __name__ == "__main__":
    unittest.main()
