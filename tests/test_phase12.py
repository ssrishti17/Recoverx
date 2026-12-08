"""
Phase 12 tests. Pure Python, no framework dependency. Run with:

    python3 -m unittest tests.test_phase12 -v
"""
import ast
import copy
import inspect
import unittest

from recoverx.models import Customer, Transaction
from recoverx.whatif import compare_strategies, WhatIfOption
from recoverx.whatif import engine as whatif_engine
from recoverx.decision.engine import RETRY_PAYMENT, ESCALATE_TO_HUMAN


def make_case(customer_id, amount, failure_reason, retry_count=0, successes=8, failures=1, opted_out=False):
    customer = Customer(customer_id=customer_id, previous_successes=successes, previous_failures=failures, opted_out=opted_out)
    txn = Transaction(
        transaction_id=f"TXN-{customer_id}", customer_id=customer_id, amount=amount,
        payment_method="card", status="failed", failure_reason=failure_reason, retry_count=retry_count,
    )
    return txn, customer


class TestPhase12WhatIf(unittest.TestCase):
    def test_returns_multiple_strategies_for_a_normal_case(self) -> None:
        txn, customer = make_case("C1", 4999, "temporary_bank_failure")
        options = compare_strategies(txn, customer)
        self.assertGreater(len(options), 1)
        self.assertTrue(all(isinstance(o, WhatIfOption) for o in options))

    def test_options_ranked_by_expected_net_recovery_descending(self) -> None:
        txn, customer = make_case("C2", 4999, "temporary_bank_failure")
        options = compare_strategies(txn, customer)
        net_values = [o.expected_net_recovery for o in options]
        self.assertEqual(net_values, sorted(net_values, reverse=True))

    def test_already_successful_transaction_has_nothing_to_compare(self) -> None:
        customer = Customer(customer_id="C3", previous_successes=5, previous_failures=0)
        txn = Transaction(transaction_id="TXN-C3", customer_id="C3", amount=1000, payment_method="card", status="success")
        options = compare_strategies(txn, customer)
        self.assertEqual(options, [])

    def test_each_option_includes_policy_feasibility(self) -> None:
        txn, customer = make_case("C4", 4999, "temporary_bank_failure")
        options = compare_strategies(txn, customer)
        for option in options:
            self.assertIn(option.policy_decision, {"ALLOW", "BLOCK", "MODIFY", "ESCALATE"})
            self.assertIsInstance(option.policy_allowed, bool)
            self.assertTrue(option.policy_final_action)

    def test_high_value_transaction_shows_escalation_required_for_automated_actions(self) -> None:
        txn, customer = make_case("C5", 80000, "temporary_bank_failure")
        options = compare_strategies(txn, customer)
        retry_option = next(o for o in options if o.action == RETRY_PAYMENT)
        self.assertEqual(retry_option.policy_decision, "ESCALATE")
        self.assertFalse(retry_option.policy_allowed)

    def test_opted_out_customer_shows_contact_actions_blocked(self) -> None:
        txn, customer = make_case("C6", 3000, "customer_abandoned", opted_out=True)
        options = compare_strategies(txn, customer)
        from recoverx.decision.engine import SEND_REMINDER, OFFER_LIMITED_INCENTIVE
        for option in options:
            if option.action in {SEND_REMINDER, OFFER_LIMITED_INCENTIVE}:
                self.assertFalse(option.policy_allowed)

    def test_retry_at_limit_excludes_retry_payment_from_comparison(self) -> None:
        txn, customer = make_case("C7", 3000, "temporary_bank_failure", retry_count=3)
        options = compare_strategies(txn, customer)
        actions = {o.action for o in options}
        self.assertNotIn(RETRY_PAYMENT, actions)

    def test_does_not_execute_or_simulate_anything(self) -> None:
        # mechanical proof: the whatif engine never imports the Simulator
        tree = ast.parse(inspect.getsource(whatif_engine))
        imported_modules = set()
        imported_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
                imported_names.update(alias.name for alias in node.names)
        self.assertNotIn("recoverx.simulator.simulator", imported_modules)
        self.assertNotIn("simulate", imported_names)

    def test_does_not_access_database(self) -> None:
        tree = ast.parse(inspect.getsource(whatif_engine))
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertNotIn("sqlite3", imported_modules)
        self.assertFalse(any(m.startswith("recoverx.database") for m in imported_modules))

    def test_does_not_mutate_inputs(self) -> None:
        txn, customer = make_case("C8", 4999, "temporary_bank_failure")
        txn_before = copy.deepcopy(txn)
        customer_before = copy.deepcopy(customer)
        compare_strategies(txn, customer)
        self.assertEqual(txn, txn_before)
        self.assertEqual(customer, customer_before)

    def test_deterministic_same_input_twice(self) -> None:
        txn, customer = make_case("C9", 4999, "temporary_bank_failure")
        options_a = compare_strategies(txn, customer)
        options_b = compare_strategies(txn, customer)
        self.assertEqual([o.action for o in options_a], [o.action for o in options_b])
        self.assertEqual(
            [o.expected_net_recovery for o in options_a],
            [o.expected_net_recovery for o in options_b],
        )

    def test_missing_customer_handled_safely(self) -> None:
        txn = Transaction(
            transaction_id="TXN-C10", customer_id="CUST-GHOST", amount=3000,
            payment_method="card", status="failed", failure_reason="temporary_bank_failure",
        )
        options = compare_strategies(txn, customer=None)
        self.assertGreater(len(options), 0)

    def test_escalate_to_human_always_present_as_a_fallback_option(self) -> None:
        txn, customer = make_case("C11", 4999, "temporary_bank_failure")
        options = compare_strategies(txn, customer)
        actions = {o.action for o in options}
        self.assertIn(ESCALATE_TO_HUMAN, actions)

    def test_unknown_failure_reason_still_produces_comparable_options(self) -> None:
        txn, customer = make_case("C12", 3000, "a_reason_never_seen_before")
        options = compare_strategies(txn, customer)
        self.assertGreater(len(options), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
