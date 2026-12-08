"""
Phase 1 persistence layer.

Deliberately plain sqlite3 (stdlib) — no ORM yet. This proves the domain models
and the relationships between them work before any framework is introduced.
Foreign keys reference *business* keys (customer_id, transaction_id, case_id),
matching how the model layer links objects to each other.
"""
import json
import sqlite3
from pathlib import Path
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.models.recovery_case import RecoveryCase
from recoverx.models.recovery_action import RecoveryAction
from recoverx.models.audit_log import AuditLog

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT UNIQUE NOT NULL,
    segment TEXT NOT NULL,
    previous_successes INTEGER NOT NULL,
    previous_failures INTEGER NOT NULL,
    opted_out INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id TEXT UNIQUE NOT NULL,
    customer_id TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT NOT NULL,
    payment_method TEXT NOT NULL,
    status TEXT NOT NULL,
    failure_reason TEXT,
    retry_count INTEGER NOT NULL,
    is_simulated INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE IF NOT EXISTS recovery_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT UNIQUE NOT NULL,
    transaction_id TEXT NOT NULL,
    case_type TEXT NOT NULL,
    status TEXT NOT NULL,
    risk_score REAL,
    recovery_probability REAL,
    expected_recovery REAL,
    actual_recovery REAL NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (transaction_id) REFERENCES transactions (transaction_id)
);

CREATE TABLE IF NOT EXISTS recovery_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    expected_recovery REAL NOT NULL,
    actual_recovery REAL NOT NULL,
    executed_at TEXT,
    FOREIGN KEY (case_id) REFERENCES recovery_cases (case_id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    previous_state TEXT,
    new_state TEXT,
    actor TEXT NOT NULL,
    reason TEXT,
    metadata TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES recovery_cases (case_id)
);
"""


class Database:
    """Thin, explicit wrapper around sqlite3. One connection per Database instance."""

    def __init__(self, path: str = "recoverx.db"):
        self.path = path
        self.conn = sqlite3.connect(self.path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- Customer ----------

    def insert_customer(self, customer: Customer) -> int:
        cur = self.conn.execute(
            """INSERT INTO customers
               (customer_id, segment, previous_successes, previous_failures, opted_out, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                customer.customer_id,
                customer.segment,
                customer.previous_successes,
                customer.previous_failures,
                int(customer.opted_out),
                customer.created_at,
            ),
        )
        self.conn.commit()
        customer.id = cur.lastrowid
        return cur.lastrowid

    def get_customer(self, customer_id: str) -> Optional[Customer]:
        row = self.conn.execute(
            "SELECT * FROM customers WHERE customer_id = ?", (customer_id,)
        ).fetchone()
        if row is None:
            return None
        return Customer(
            id=row["id"],
            customer_id=row["customer_id"],
            segment=row["segment"],
            previous_successes=row["previous_successes"],
            previous_failures=row["previous_failures"],
            opted_out=bool(row["opted_out"]),
            created_at=row["created_at"],
        )

    # ---------- Transaction ----------

    def insert_transaction(self, transaction: Transaction) -> int:
        if self.get_customer(transaction.customer_id) is None:
            raise ValueError(
                f"Cannot create transaction: customer_id "
                f"{transaction.customer_id!r} does not exist"
            )
        cur = self.conn.execute(
            """INSERT INTO transactions
               (transaction_id, customer_id, amount, currency, payment_method, status,
                failure_reason, retry_count, is_simulated, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                transaction.transaction_id,
                transaction.customer_id,
                transaction.amount,
                transaction.currency,
                transaction.payment_method,
                transaction.status,
                transaction.failure_reason,
                transaction.retry_count,
                int(transaction.is_simulated),
                transaction.created_at,
            ),
        )
        self.conn.commit()
        transaction.id = cur.lastrowid
        return cur.lastrowid

    def get_transaction(self, transaction_id: str) -> Optional[Transaction]:
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id,)
        ).fetchone()
        if row is None:
            return None
        return Transaction(
            id=row["id"],
            transaction_id=row["transaction_id"],
            customer_id=row["customer_id"],
            amount=row["amount"],
            currency=row["currency"],
            payment_method=row["payment_method"],
            status=row["status"],
            failure_reason=row["failure_reason"],
            retry_count=row["retry_count"],
            is_simulated=bool(row["is_simulated"]),
            created_at=row["created_at"],
        )

    def get_transactions_for_customer(self, customer_id: str) -> list[Transaction]:
        rows = self.conn.execute(
            "SELECT * FROM transactions WHERE customer_id = ?", (customer_id,)
        ).fetchall()
        return [
            Transaction(
                id=r["id"],
                transaction_id=r["transaction_id"],
                customer_id=r["customer_id"],
                amount=r["amount"],
                currency=r["currency"],
                payment_method=r["payment_method"],
                status=r["status"],
                failure_reason=r["failure_reason"],
                retry_count=r["retry_count"],
                is_simulated=bool(r["is_simulated"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    # ---------- RecoveryCase ----------

    def insert_recovery_case(self, case: RecoveryCase) -> int:
        if self.get_transaction(case.transaction_id) is None:
            raise ValueError(
                f"Cannot create recovery case: transaction_id "
                f"{case.transaction_id!r} does not exist"
            )
        cur = self.conn.execute(
            """INSERT INTO recovery_cases
               (case_id, transaction_id, case_type, status, risk_score, recovery_probability,
                expected_recovery, actual_recovery, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                case.case_id,
                case.transaction_id,
                case.case_type,
                case.status,
                case.risk_score,
                case.recovery_probability,
                case.expected_recovery,
                case.actual_recovery,
                case.created_at,
                case.updated_at,
            ),
        )
        self.conn.commit()
        case.id = cur.lastrowid
        return cur.lastrowid

    def get_recovery_case(self, case_id: str) -> Optional[RecoveryCase]:
        row = self.conn.execute(
            "SELECT * FROM recovery_cases WHERE case_id = ?", (case_id,)
        ).fetchone()
        if row is None:
            return None
        return RecoveryCase(
            id=row["id"],
            case_id=row["case_id"],
            transaction_id=row["transaction_id"],
            case_type=row["case_type"],
            status=row["status"],
            risk_score=row["risk_score"],
            recovery_probability=row["recovery_probability"],
            expected_recovery=row["expected_recovery"],
            actual_recovery=row["actual_recovery"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ---------- RecoveryAction ----------

    def insert_recovery_action(self, action: RecoveryAction) -> int:
        if self.get_recovery_case(action.case_id) is None:
            raise ValueError(
                f"Cannot create recovery action: case_id {action.case_id!r} does not exist"
            )
        cur = self.conn.execute(
            """INSERT INTO recovery_actions
               (case_id, action_type, status, reason, expected_recovery, actual_recovery, executed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                action.case_id,
                action.action_type,
                action.status,
                action.reason,
                action.expected_recovery,
                action.actual_recovery,
                action.executed_at,
            ),
        )
        self.conn.commit()
        action.id = cur.lastrowid
        return cur.lastrowid

    def get_recovery_actions_for_case(self, case_id: str) -> list[RecoveryAction]:
        rows = self.conn.execute(
            "SELECT * FROM recovery_actions WHERE case_id = ?", (case_id,)
        ).fetchall()
        return [
            RecoveryAction(
                id=r["id"],
                case_id=r["case_id"],
                action_type=r["action_type"],
                status=r["status"],
                reason=r["reason"],
                expected_recovery=r["expected_recovery"],
                actual_recovery=r["actual_recovery"],
                executed_at=r["executed_at"],
            )
            for r in rows
        ]

    # ---------- AuditLog ----------

    def insert_audit_log(self, log: AuditLog) -> int:
        if self.get_recovery_case(log.case_id) is None:
            raise ValueError(
                f"Cannot create audit log: case_id {log.case_id!r} does not exist"
            )
        cur = self.conn.execute(
            """INSERT INTO audit_logs
               (case_id, event_type, previous_state, new_state, actor, reason, metadata, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                log.case_id,
                log.event_type,
                log.previous_state,
                log.new_state,
                log.actor,
                log.reason,
                json.dumps(log.metadata),
                log.created_at,
            ),
        )
        self.conn.commit()
        log.id = cur.lastrowid
        return cur.lastrowid

    def get_audit_logs_for_case(self, case_id: str) -> list[AuditLog]:
        rows = self.conn.execute(
            "SELECT * FROM audit_logs WHERE case_id = ? ORDER BY id ASC", (case_id,)
        ).fetchall()
        return [
            AuditLog(
                id=r["id"],
                case_id=r["case_id"],
                event_type=r["event_type"],
                previous_state=r["previous_state"],
                new_state=r["new_state"],
                actor=r["actor"],
                reason=r["reason"],
                metadata=json.loads(r["metadata"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]


def get_test_database() -> Database:
    """In-memory SQLite database — used by the test suite so tests never touch disk."""
    return Database(path=":memory:")
