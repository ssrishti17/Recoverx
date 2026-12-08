"""
Shared in-memory store for analyzed pipeline results.

Extracted in Phase 11 from routes/recovery.py (where it originated in Phase 7)
so the new analytics route can read it without importing another router's
private module-level variables. Same store, same process-lifetime-only
tradeoff as always — not a new persistence layer, not SQLite-backed, exactly
as documented since Phase 7: Phase 1's schema has no columns for a full
pipeline result, and we've deliberately not forced this in.
"""
from typing import Optional

from recoverx.models.customer import Customer
from recoverx.models.transaction import Transaction
from recoverx.api.pipeline import PipelineResult

RECENT_RESULTS: dict[str, PipelineResult] = {}
RECENT_CONTEXT: dict[str, tuple[Transaction, Optional[Customer]]] = {}
