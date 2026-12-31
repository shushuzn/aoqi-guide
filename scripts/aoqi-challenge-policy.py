#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全局挑战同阵刷关策略（所有挑战包装共用）。

统一约束同阵刷关次数下限与失败后的必经流程，禁止各挑战脚本自行维护阈值或用
参数低于下限绕过同阵刷关。
"""
from __future__ import annotations

from typing import Any

SCHEMA = "aoqi-challenge-policy/1"
SAME_LINEUP_MIN_TRIES = 10
SAME_LINEUP_DEFAULT_TRIES = SAME_LINEUP_MIN_TRIES
SAME_LINEUP_MAX_TRIES = 100
RETRY_EXHAUSTED_NEXT_STEP = (
    "同阵刷关次数已满，必须先只读查询官方通用挑战攻略，再走回退/校准/求解，"
    "不得未查攻略直接换阵或停止"
)


def validate_same_lineup_tries(
    value: Any,
    *,
    flag: str = "--same-lineup-tries",
    maximum: int | None = None,
) -> str | None:
    """校验同阵刷关参数，合法返回 None，否则返回完整错误文案。"""
    try:
        tries = int(value)
    except (TypeError, ValueError):
        return f"错误：{flag} 必须为整数"
    if tries < SAME_LINEUP_MIN_TRIES:
        message = (
            f"错误：{flag} 不得低于 {SAME_LINEUP_MIN_TRIES}"
            f"（同阵刷关至少 {SAME_LINEUP_MIN_TRIES} 次）"
        )
        if maximum is not None:
            message += f"且不超过 {maximum}"
        return message
    if maximum is not None and tries > maximum:
        return f"错误：{flag} 不得超过 {maximum}"
    return None


def require_same_lineup_tries(
    value: Any,
    *,
    flag: str = "--same-lineup-tries",
    maximum: int | None = None,
) -> int:
    """校验并返回整数；低于下限或超过上限时抛出 ValueError。"""
    error = validate_same_lineup_tries(value, flag=flag, maximum=maximum)
    if error:
        raise ValueError(error)
    return int(value)


def exhaustion_message(prefix: str, attempts: int) -> str:
    """生成同阵刷满仍失败后的统一错误文案。"""
    return f"{prefix}同阵连续 {attempts} 次挑战失败；{RETRY_EXHAUSTED_NEXT_STEP}"
