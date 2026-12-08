import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from baseline_safety_audit import audit  # noqa: E402


class TestBaselineAudit(unittest.TestCase):
    def test_audit_is_deterministic_and_internally_consistent(self):
        a, b = audit(300, 42), audit(300, 42)
        self.assertEqual(a, b)
        self.assertEqual(sum(a["policy_verdicts_on_baseline_retries"].values()), a["baseline_retries"])
        share = a["share_of_baseline_recovery_needing_human_approval_or_blocked"]
        self.assertTrue(0.0 <= share <= 1.0)


if __name__ == "__main__":
    unittest.main()
