"""
Schemas package. Deliberately does NOT eagerly import recovery.py at package
level, since that module requires `pydantic` — importing recoverx.api.schemas
itself must stay side-effect-free so the pure-Python parts of Phase 7
(recoverx.api.pipeline) remain importable without pydantic installed.
Import from recoverx.api.schemas.recovery directly where pydantic is available.
"""
