"""
Phase 1 tests. Run with:

    python3 -m unittest tests.test_phase1 -v

Each test uses a fresh in-memory SQLite database (recoverx.database.get_test_database)
so tests never touch disk and never leak state into each other.
"""
import unittest

from recoverx.database import get_test_database
from recoverx.models import Customer, Transaction, RecoveryCase, RecoveryAction, AuditLog


class TestPhase1Foundation(unittest.TestCase):
    def setUp(self) -> None:
        self.db = get_test_database()

    def tearDown(self) -> None:
        self.db.close()

    def test_01_customer_can_be_created(self) -> None:
        customer = Customer(customer_id="CUST-001", segment="regular")
        self.assertIsNone(customer.id)  # not yet persisted
        self.assertEqual(customer.customer_id, "CUST-001")
        self.assertEqual(customer.previous_successes, 0)
        self.assertFalse(customer.opted_out)

    def test_02_transaction_can_be_created(self) -> None:
        txn = Transaction(
            transaction_id="TXN-001",
            customer_id="CUST-001",
            amount=4999,
            payment_method="card",
            status="failed",
            failure_reason="temporary_bank_failure",
        )
        self.assertEqual(txn.transaction_id, "TXN-001")
        self.assertEqual(txn.amount, 4999)
        self.assertEqual(txn.currency, "INR")  # default applied
        self.assertTrue(txn.is_simulated)  # default applied

    def test_03_recovery_case_can_be_created(self) -> None:
        case = RecoveryCase(
            case_id="CASE-001",
            transaction_id="TXN-001",
            case_type="payment_failure",
        )
        self.assertEqual(case.status, "DETECTED")  # default status
        self.assertEqual(case.actual_recovery, 0.0)

    def test_04_recovery_action_can_be_created(self) -> None:
        action = RecoveryAction(
            case_id="CASE-001",
            action_type="RETRY_PAYMENT",
            reason="Temporary failure — safe to retry automatically",
        )
        self.assertEqual(action.status, "pending")  # default status
        self.assertEqual(action.action_type, "RETRY_PAYMENT")

    def test_05_audit_log_can_be_created(self) -> None:
        log = AuditLog(
            case_id="CASE-001",
            event_type="case_detected",
            actor="system",
            new_state="DETECTED",
        )
        self.assertEqual(log.actor, "system")
        self.assertEqual(log.metadata, {})  # default applied

    def test_06_objects_can_be_persisted_and_retrieved(self) -> None:
        customer = Customer(customer_id="CUST-006", segment="regular")
        self.db.insert_customer(customer)
        self.assertIsNotNone(customer.id)  # id assigned after insert

        fetched = self.db.get_customer("CUST-006")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.customer_id, "CUST-006")
        self.assertEqual(fetched.segment, "regular")

    def test_07_invalid_data_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Customer(customer_id="")  # empty business key is invalid

        with self.assertRaises(ValueError):
            Transaction(
                transaction_id="TXN-BAD",
                customer_id="CUST-001",
                amount=-500,  # negative amount is invalid
                payment_method="card",
                status="success",
            )

        with self.assertRaises(ValueError):
            Transaction(
                transaction_id="TXN-BAD-2",
                customer_id="CUST-001",
                amount=100,
                payment_method="card",
                status="failed",
                failure_reason=None,  # failed status requires a reason
            )

        with self.assertRaises(ValueError):
            RecoveryCase(
                case_id="CASE-BAD",
                transaction_id="TXN-001",
                case_type="not_a_real_case_type",  # invalid enum value
            )

    def test_08_transaction_with_4999_amount_persists_correctly(self) -> None:
        customer = Customer(customer_id="CUST-008", segment="regular")
        self.db.insert_customer(customer)

        txn = Transaction(
            transaction_id="TXN-008",
            customer_id="CUST-008",
            amount=4999,
            payment_method="upi",
            status="failed",
            failure_reason="temporary_bank_failure",
        )
        self.db.insert_transaction(txn)

        fetched = self.db.get_transaction("TXN-008")
        self.assertEqual(fetched.amount, 4999)
        self.assertIsInstance(fetched.amount, float)  # SQLite REAL column round-trips as float

    def test_09_transaction_is_associated_with_correct_customer(self) -> None:
        c1 = Customer(customer_id="CUST-009A", segment="regular")
        c2 = Customer(customer_id="CUST-009B", segment="high_value")
        self.db.insert_customer(c1)
        self.db.insert_customer(c2)

        txn = Transaction(
            transaction_id="TXN-009",
            customer_id="CUST-009B",
            amount=1200,
            payment_method="card",
            status="failed",
            failure_reason="expired_payment_method",
        )
        self.db.insert_transaction(txn)

        fetched = self.db.get_transaction("TXN-009")
        self.assertEqual(fetched.customer_id, "CUST-009B")
        self.assertNotEqual(fetched.customer_id, "CUST-009A")

        # a transaction cannot reference a customer that doesn't exist
        with self.assertRaises(ValueError):
            ghost_txn = Transaction(
                transaction_id="TXN-GHOST",
                customer_id="CUST-DOES-NOT-EXIST",
                amount=500,
                payment_method="card",
                status="failed",
                failure_reason="temporary_bank_failure",
            )
            self.db.insert_transaction(ghost_txn)

    def test_10_recovery_case_references_correct_transaction(self) -> None:
        customer = Customer(customer_id="CUST-010", segment="regular")
        self.db.insert_customer(customer)

        txn = Transaction(
            transaction_id="TXN-010",
            customer_id="CUST-010",
            amount=2500,
            payment_method="netbanking",
            status="failed",
            failure_reason="temporary_bank_failure",
        )
        self.db.insert_transaction(txn)

        case = RecoveryCase(
            case_id="CASE-010",
            transaction_id="TXN-010",
            case_type="payment_failure",
            risk_score=87,
            recovery_probability=0.72,
            expected_recovery=1800,
        )
        self.db.insert_recovery_case(case)

        fetched_case = self.db.get_recovery_case("CASE-010")
        self.assertEqual(fetched_case.transaction_id, "TXN-010")

        linked_txn = self.db.get_transaction(fetched_case.transaction_id)
        self.assertEqual(linked_txn.transaction_id, "TXN-010")
        self.assertEqual(linked_txn.amount, 2500)

        # a case cannot reference a transaction that doesn't exist
        with self.assertRaises(ValueError):
            ghost_case = RecoveryCase(
                case_id="CASE-GHOST",
                transaction_id="TXN-DOES-NOT-EXIST",
                case_type="payment_failure",
            )
            self.db.insert_recovery_case(ghost_case)


if __name__ == "__main__":
    unittest.main(verbosity=2)
