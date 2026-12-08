"""Record of Payment Links created and their webhook-confirmed status.

By default this is in memory only (reset on restart, like the rest of the API
layer). Setting RECOVERX_DB_PATH makes it write-through to a small SQLite file
so a link's PAID status and the webhook events already processed survive a
restart. Only these two things are persisted: Razorpay is the source of truth
for the payment, and this is what lets a late webhook still find its link.

Persistence needs a disk that survives restarts (a Docker volume, or a paid
persistent disk on a host). On free hosting with an ephemeral filesystem the
file is lost whenever the instance is replaced.
"""
import json
import os
import sqlite3
from typing import Any, Optional

DB_ENV = "RECOVERX_DB_PATH"


def _connect() -> Optional[sqlite3.Connection]:
    path = os.getenv(DB_ENV, "").strip()
    if not path:
        return None
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS payment_links (transaction_id TEXT PRIMARY KEY, record TEXT NOT NULL)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS webhook_events (event_id TEXT PRIMARY KEY)")
    return conn


class PaymentLinkStore:
    """dict-like: store[txn_id], store.get(txn_id), store[txn_id] = record, store.save(txn_id), store.clear()."""

    def __init__(self) -> None:
        self._mem: dict[str, dict[str, Any]] = {}

    def get(self, transaction_id: str) -> Optional[dict[str, Any]]:
        if transaction_id in self._mem:
            return self._mem[transaction_id]
        conn = _connect()
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT record FROM payment_links WHERE transaction_id = ?", (transaction_id,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        record = json.loads(row[0])
        self._mem[transaction_id] = record
        return record

    def __getitem__(self, transaction_id: str) -> dict[str, Any]:
        record = self.get(transaction_id)
        if record is None:
            raise KeyError(transaction_id)
        return record

    def __setitem__(self, transaction_id: str, record: dict[str, Any]) -> None:
        self._mem[transaction_id] = record
        self.save(transaction_id)

    def save(self, transaction_id: str) -> None:
        """Write the in-memory record through to SQLite (call after mutating it)."""
        conn = _connect()
        if conn is None:
            return
        try:
            with conn:
                conn.execute(
                    "INSERT INTO payment_links (transaction_id, record) VALUES (?, ?) "
                    "ON CONFLICT(transaction_id) DO UPDATE SET record = excluded.record",
                    (transaction_id, json.dumps(self._mem[transaction_id])),
                )
        finally:
            conn.close()

    def clear(self) -> None:
        """Forget in-memory records. Also empties the SQLite table when persistence is on."""
        self._mem.clear()
        conn = _connect()
        if conn is not None:
            try:
                with conn:
                    conn.execute("DELETE FROM payment_links")
            finally:
                conn.close()


class SeenWebhookEvents:
    """set-like: `id in events`, events.add(id), events.clear()."""

    def __init__(self) -> None:
        self._mem: set[str] = set()

    def __contains__(self, event_id: str) -> bool:
        if event_id in self._mem:
            return True
        conn = _connect()
        if conn is None:
            return False
        try:
            found = conn.execute("SELECT 1 FROM webhook_events WHERE event_id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
        if found:
            self._mem.add(event_id)
        return bool(found)

    def add(self, event_id: str) -> None:
        self._mem.add(event_id)
        conn = _connect()
        if conn is None:
            return
        try:
            with conn:
                conn.execute("INSERT OR IGNORE INTO webhook_events (event_id) VALUES (?)", (event_id,))
        finally:
            conn.close()

    def clear(self) -> None:
        self._mem.clear()
        conn = _connect()
        if conn is not None:
            try:
                with conn:
                    conn.execute("DELETE FROM webhook_events")
            finally:
                conn.close()


PAYMENT_LINKS = PaymentLinkStore()
SEEN_WEBHOOK_EVENTS = SeenWebhookEvents()
