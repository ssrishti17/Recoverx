"""
Shared in-memory store for Phase 15 agent-pipeline results.

Deliberately a NEW, separate module from `recoverx/api/store.py` (Phase 11)
rather than adding to it — that store's shape (`PipelineResult`) is a
different, already-tested type from this phase's `AgentPipelineResult`, and
Phase 15 must not modify any Phase 1-14 file unnecessarily. Same
process-lifetime-only tradeoff as the existing store, documented the same
way: no persistence, no SQLite, gone on restart.
"""
from recoverx.api.agent_pipeline import AgentPipelineResult

AGENT_RECENT_RESULTS: dict[str, AgentPipelineResult] = {}
