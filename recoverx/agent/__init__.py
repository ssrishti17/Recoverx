"""
Phase 15 — AI Diagnosis / Reasoning Agent package.

Re-exports the public entry point (`run_agent`) and result models, mirroring
the `__init__.py` convention already used by `recoverx.risk_engine`,
`recoverx.diagnosis`, `recoverx.decision`, etc.
"""
from recoverx.agent.engine import run_agent
from recoverx.agent.models import AgentResult, AlternativeAction

__all__ = ["run_agent", "AgentResult", "AlternativeAction"]
