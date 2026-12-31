#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全局挑战同阵刷关策略（所有挑战包装共用）。

统一约束同阵刷关次数下限与失败后的必经流程，禁止各挑战脚本自行维护阈值或用
参数低于下限绕过同阵刷关。
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_write_utils", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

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


ATTEMPT_LEDGER_SCHEMA = "aoqi-challenge-attempts/1"
KNOWN_INFEASIBLE_NEXT_STEP = (
    "该阵容已在此关卡刷满同阵次数仍失败（已验证不可行），禁止原样重复尝试；"
    "必须更换未验证阵容，或先只读查询官方通用挑战攻略再回退/校准/求解"
)


def challenge_lineup_key(formation: Any) -> str | None:
    """由状态中的阵型宠物实例 id 生成稳定阵容签名（与站位顺序无关）。"""
    pets = formation.get("pets") if isinstance(formation, dict) else None
    if not isinstance(pets, list):
        return None
    ids: list[int] = []
    for pet in pets:
        if not isinstance(pet, dict):
            continue
        try:
            pid = int(pet.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            ids.append(pid)
    if not ids:
        return None
    return "-".join(str(x) for x in sorted(set(ids)))


def _empty_attempt_ledger() -> dict[str, Any]:
    return {"schema": ATTEMPT_LEDGER_SCHEMA, "entries": []}


def load_attempt_ledger(path: str) -> dict[str, Any]:
    """严格读取仓库外挑战失败台账；缺失返回空台账，损坏或结构非法 fail-closed 报错。"""
    if not path or not os.path.exists(path):
        return _empty_attempt_ledger()
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ValueError(f"挑战尝试台账不是合法 JSON：{path}：{exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != ATTEMPT_LEDGER_SCHEMA:
        raise ValueError(f"挑战尝试台账 schema 非法：{path}")
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise ValueError(f"挑战尝试台账缺少 entries 列表：{path}")
    seen: set[str] = set()
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"挑战尝试台账第 {idx + 1} 条不是对象：{path}")
        key = entry.get("key")
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError(f"挑战尝试台账第 {idx + 1} 条 key 非法或重复：{path}")
        seen.add(key)
        for field in ("activity", "towerId", "floor", "lineupKey", "attempts", "exhausted"):
            if field not in entry:
                raise ValueError(f"挑战尝试台账第 {idx + 1} 条缺少 {field}：{path}")
        if not isinstance(entry.get("exhausted"), bool):
            raise ValueError(f"挑战尝试台账第 {idx + 1} 条 exhausted 必须为布尔：{path}")
    return data


def lineup_ledger_key(activity: str, tower_id: int, floor: int, lineup_key: str) -> str:
    return f"{activity}:{int(tower_id)}:{int(floor)}:{lineup_key}"


def find_exhausted_lineup(
    ledger: dict[str, Any], *, activity: str, tower_id: int, floor: int, lineup_key: str | None,
) -> dict[str, Any] | None:
    if not lineup_key:
        return None
    key = lineup_ledger_key(activity, tower_id, floor, lineup_key)
    for entry in ledger.get("entries") or []:
        if isinstance(entry, dict) and entry.get("key") == key and entry.get("exhausted") is True:
            return entry
    return None


def record_exhausted_lineup(
    path: str, *, activity: str, tower_id: int, floor: int, lineup_key: str,
    attempts: int, tower_name: str = "",
) -> dict[str, Any]:
    """把已刷满仍败的阵容写入仓库外台账；同键覆盖更新，原子落盘。"""
    if not path:
        raise ValueError("缺少挑战尝试台账路径")
    ledger = load_attempt_ledger(path)
    key = lineup_ledger_key(activity, tower_id, floor, lineup_key)
    entry = {
        "key": key,
        "activity": activity,
        "towerId": int(tower_id),
        "towerName": tower_name,
        "floor": int(floor),
        "lineupKey": lineup_key,
        "attempts": int(attempts),
        "exhausted": True,
        "updatedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    entries = [e for e in (ledger.get("entries") or []) if isinstance(e, dict) and e.get("key") != key]
    entries.append(entry)
    ledger["entries"] = entries
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    _load_write_utils().atomic_write_json(path, ledger, indent=2)
    return entry
