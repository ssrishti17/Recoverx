"""
Phase 15 tests — Agent Activity / Audit Timeline. Pure Python, no framework
dependency. Run with:

    python3 -m unittest tests.test_phase15_audit -v
"""
import unittest

from recoverx.models.audit_log import AuditLog
from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.api.agent_pipeline import run_agent_recovery_pipeline


class TestPhase15AuditTimelineStructure(unittest.TestCase):
    def test_timeline_entries_are_audit_log_instances(self) -> None:
        """Reuses the existing (Phase 1) AuditLog model — no parallel/
        duplicated audit shape is introduced."""
        customer = Customer(customer_id="C1", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-1", customer_id="C1", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertGreater(len(result.audit_timeline), 0)
        for event in result.audit_timeline:
            self.assertIsInstance(event, AuditLog)
            self.assertEqual(event.case_id, txn.transaction_id)

    def test_every_event_has_required_fields(self) -> None:
        customer = Customer(customer_id="C2", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-2", customer_id="C2", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        for event in result.audit_timeline:
            self.assertTrue(event.event_type)
            self.assertTrue(event.actor)
            self.assertTrue(event.reason)
            self.assertIsInstance(event.metadata, dict)
            self.assertTrue(event.created_at)


class TestPhase15AuditTimelineCoversAllStages(unittest.TestCase):
    def test_successful_recovery_covers_every_major_stage(self) -> None:
        customer = Customer(customer_id="C3", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-3", customer_id="C3", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        event_types = [e.event_type for e in result.audit_timeline]
        for expected in ("DETECT", "RISK_ASSESSED", "AI_DIAGNOSIS", "DECISION", "POLICY", "GUARDRAIL_CHECK", "ACTION", "VERIFY", "MEASURE", "AUDIT"):
            self.assertIn(expected, event_types)

    def test_blocked_case_records_stop_and_omits_verify_measure(self) -> None:
        customer = Customer(customer_id="C4", opted_out=True)
        txn = Transaction(
            transaction_id="TXN-4", customer_id="C4", amount=1500, payment_method="upi",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertTrue(result.guardrails.stopped)
        event_types = [e.event_type for e in result.audit_timeline]
        self.assertIn("PIPELINE", event_types)
        self.assertNotIn("VERIFY", event_types)
        self.assertNotIn("MEASURE", event_types)
        pipeline_event = next(e for e in result.audit_timeline if e.event_type == "PIPELINE")
        self.assertIn("CUSTOMER_OPTED_OUT", pipeline_event.reason)

    def test_successful_recovery_records_measured_amount(self) -> None:
        customer = Customer(customer_id="C5", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-5", customer_id="C5", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        self.assertGreater(result.simulation.simulated_recovery_amount, 0)
        measure_event = next(e for e in result.audit_timeline if e.event_type == "MEASURE")
        self.assertEqual(
            measure_event.metadata["simulated_recovery_amount"], result.simulation.simulated_recovery_amount
        )
        self.assertEqual(measure_event.new_state, "RECOVERED")

    def test_events_are_ordered_with_consistent_state_transitions(self) -> None:
        customer = Customer(customer_id="C6", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-6", customer_id="C6", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        timeline = result.audit_timeline
        self.assertIsNone(timeline[0].previous_state)
        for earlier, later in zip(timeline, timeline[1:]):
            self.assertEqual(later.previous_state, earlier.new_state)

    def test_every_new_state_is_a_recognized_recovery_case_status(self) -> None:
        """Reuses `RecoveryCase.ALLOWED_STATUSES` (Phase 1) — no parallel
        state vocabulary is invented for Phase 15."""
        from recoverx.models.recovery_case import ALLOWED_STATUSES

        customer = Customer(customer_id="C7", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-7", customer_id="C7", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result = run_agent_recovery_pipeline(txn, customer)
        for event in result.audit_timeline:
            self.assertIn(event.new_state, ALLOWED_STATUSES)


class TestPhase15AuditTimelineDeterminism(unittest.TestCase):
    def test_same_input_produces_same_event_sequence(self) -> None:
        customer = Customer(customer_id="C8", previous_successes=8, previous_failures=1)
        txn = Transaction(
            transaction_id="TXN-8", customer_id="C8", amount=4999, payment_method="card",
            status="failed", failure_reason="temporary_bank_failure",
        )
        result_a = run_agent_recovery_pipeline(txn, customer)
        result_b = run_agent_recovery_pipeline(txn, customer)
        types_a = [e.event_type for e in result_a.audit_timeline]
        types_b = [e.event_type for e in result_b.audit_timeline]
        self.assertEqual(types_a, types_b)
        reasons_a = [e.reason for e in result_a.audit_timeline]
        reasons_b = [e.reason for e in result_b.audit_timeline]
        self.assertEqual(reasons_a, reasons_b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
