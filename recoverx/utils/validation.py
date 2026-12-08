"""
Small, dependency-free validation helpers shared by every model.
Each raises ValueError with a message that names the field and the problem,
so a failed test tells you exactly what was wrong.
"""
from datetime import datetime, timezone


def require_non_empty_str(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"'{field_name}' must be a non-empty string, got: {value!r}")
    return value


def require_positive_number(value: float, field_name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"'{field_name}' must be a positive number, got: {value!r}")
    return value


def require_non_negative_number(value: float, field_name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        raise ValueError(f"'{field_name}' must be zero or a positive number, got: {value!r}")
    return value


def require_non_negative_int(value: int, field_name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"'{field_name}' must be a non-negative integer, got: {value!r}")
    return value


def require_one_of(value: str, allowed: set, field_name: str) -> str:
    if value not in allowed:
        raise ValueError(f"'{field_name}' must be one of {sorted(allowed)}, got: {value!r}")
    return value


def require_range(value: float, low: float, high: float, field_name: str) -> float:
    if value is not None and not (low <= value <= high):
        raise ValueError(f"'{field_name}' must be between {low} and {high}, got: {value!r}")
    return value


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
