# -*- coding: utf-8 -*-
"""公共宽松解析 helper：整数、布尔与时间戳格式统一，不被各模块重复定义。"""
from __future__ import annotations

import datetime as dt
from typing import Any


def to_int(value: Any, default: int | None = None) -> int | None:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except Exception:
        return default


def to_int_reject_bool(value: Any, default: int | None = None) -> int | None:
    if isinstance(value, bool):
        return default
    if value is None or value == "":
        return default
    try:
        return int(value)
    except Exception:
        return default


def to_int_via_float(value: Any, default: int | None = None) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def to_int_exact(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def to_bool_optional(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no", ""):
        return False
    return None


def to_bool(value: Any) -> bool:
    return to_bool_optional(value) is True


def to_bool_strict_zero_one(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    return default


def now_utc_iso() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
