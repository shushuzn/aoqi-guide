"""逐梦之途编队契约校验与写后结果评估。

由 `aoqi.newbie.newbietraining` 兼容导出，供设置编队写前校验与写后回读使用。
"""
from __future__ import annotations

import os
from typing import Any

from aoqi.core import write_utils as WRITE_UTILS

from .newbietraining_config import MAX_FORMATION_ACTIVE_SLOTS, ConfigError


def formation_ps_diff(requested: str, actual: Any) -> dict[str, Any] | None:
    """比较请求阵型与回读阵型，返回按 1 基槽位编号的差异；回读缺失或格式异常返回 None。"""
    if not isinstance(actual, str):
        return None
    try:
        req_parts = [int(x) for x in str(requested or "").split("#")]
        act_parts = [int(x) for x in actual.split("#")]
    except (TypeError, ValueError):
        return None
    if len(req_parts) != 9 or len(act_parts) != 9:
        return None
    changed: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    unexpected: list[dict[str, Any]] = []
    for idx, (req, act) in enumerate(zip(req_parts, act_parts)):
        if req == act:
            continue
        item = {"slot": idx + 1, "requested": req, "actual": act}
        changed.append(item)
        if req != 0 and act == 0:
            dropped.append(item)
        elif req == 0 and act != 0:
            unexpected.append(item)
    return {"changed": changed, "dropped": dropped, "unexpected": unexpected}


def load_owned_pets(path: str) -> list[dict[str, Any]]:
    """读取仓库外 aoqi-owned.json 的 pets 列表；文件缺失时返回空列表，损坏直接报错。"""
    if not os.path.exists(path):
        return []
    try:
        data = WRITE_UTILS.load_json_file(path, label="拥有精灵快照")
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    if isinstance(data, dict):
        pets = data.get("pets")
    elif isinstance(data, list):
        pets = data
    else:
        raise ConfigError(f"拥有精灵快照必须是对象或数组：{path}")
    if not isinstance(pets, list):
        raise ConfigError(f"拥有精灵快照缺少 pets 列表：{path}")
    try:
        return WRITE_UTILS.require_object_list(pets, label="拥有精灵快照 pets", source=path)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc


def validate_formation_contracts(ps: str, owned_pets: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """校验阵型有效位数量与契约兽：九宫格 9 槽最多 7 只上阵，契约兽必须与召唤师同时上阵。"""
    try:
        parts = [int(x) for x in str(ps or "").split("#")]
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}") from exc
    if len(parts) != 9:
        raise ConfigError(f"阵型串格式应为 9 段数字：{ps!r}")
    active = [pid for pid in parts if pid > 0]
    if len(active) > MAX_FORMATION_ACTIVE_SLOTS:
        raise ConfigError(
            f"阵型最多只能上阵 {MAX_FORMATION_ACTIVE_SLOTS} 只精灵（9 槽中最多 7 个有效位，服务端只接收 7 只），"
            f"当前 {len(active)} 只：{ps!r}"
        )
    by_id: dict[int, dict[str, Any]] = {}
    for pet in owned_pets or []:
        try:
            pid = int(pet.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            by_id[pid] = pet
    on_field = set(active)
    contracts: list[tuple[int, int, int, str]] = []
    for slot, pid in enumerate(parts, start=1):
        if pid <= 0:
            continue
        pet = by_id.get(pid)
        if not pet:
            continue
        try:
            owner = int(pet.get("summonerId") or pet.get("_summonerId") or 0)
        except (TypeError, ValueError):
            owner = 0
        if owner > 0:
            contracts.append((slot, pid, owner, str(pet.get("name") or "")))
    if not contracts:
        return []
    errors: list[str] = []
    for slot, pid, owner, contract_name in contracts:
        owner_pet = by_id.get(owner)
        owner_name = str(owner_pet.get("name") or "") if owner_pet else ""
        owner_label = f"实例 {owner}" + (f"（{owner_name}）" if owner_name else "")
        if owner not in on_field:
            errors.append(
                f"契约兽实例 {pid}（{contract_name}）的召唤师{owner_label}必须同时上阵，当前阵型缺少召唤师"
            )
    if errors:
        raise ConfigError("阵型契约兽校验失败：" + "；".join(errors))
    return [
        {"slot": slot, "contractId": pid, "summonerId": owner}
        for slot, pid, owner, _name in contracts
    ]


def evaluate_formation_write(requested_ps: str, response: Any) -> dict[str, Any]:
    """分类阵型写响应并结合服务端回读阵型判定是否生效。"""
    res = response if isinstance(response, dict) else None
    actual_ps = res.get("svc_ps") if res else None
    matched = res is not None and isinstance(actual_ps, str) and str(actual_ps) == str(requested_ps)
    stats = {
        "writeAttempted": 1,
        "writeOk": 0,
        "ambiguousWrite": 0,
        "ambiguousConfirmedWrite": 0,
        "ambiguousPendingWrite": 0,
        "verifiedByReadback": False,
        "warnings": [],
    }
    if res and res.get("ok") and matched:
        return {**stats, "ok": True, "writeOk": 1, "verifiedByReadback": True,
                "errors": [], "diff": None}
    if res and res.get("timeout") and matched:
        msg = "写响应不确定（timeout），但写后回读已确认成功"
        return {
            **stats,
            "ok": True,
            "ambiguousWrite": 1,
            "ambiguousConfirmedWrite": 1,
            "ambiguousPendingWrite": 0,
            "verifiedByReadback": True,
            "warnings": [msg],
            "errors": [],
            "diff": None,
        }
    timeout = bool(res and (res.get("timeout") or res.get("__timeout")))
    if timeout:
        stats["ambiguousWrite"] = 1
        stats["ambiguousPendingWrite"] = 1
    diff = formation_ps_diff(requested_ps, actual_ps)
    errors: list[str] = []
    err = (res or {}).get("error") if res else "empty response"
    if timeout and not err:
        err = "timeout"
    errors.append(f"阵型写入失败：{err or 'unknown'}")
    if diff and diff.get("dropped"):
        parts = "、".join(f"槽位{x['slot']}的{x['requested']}" for x in diff["dropped"])
        errors.append(f"服务端回读丢弃：{parts}")
    if diff and diff.get("unexpected"):
        parts = "、".join(f"槽位{x['slot']}的{x['actual']}" for x in diff["unexpected"])
        errors.append(f"服务端回读多出：{parts}")
    if diff and diff.get("changed"):
        errors.append("当前账号阵型已与请求不一致（可能已部分变更），挑战前必须恢复并重新校验有效阵容")
    return {**stats, "ok": False, "errors": errors, "diff": diff}


def build_set_formation_result(
    requested_ps: str,
    response: Any,
    *,
    hero_skill: int | None = None,
    psychics_skill: int | None = None,
    affix_attribute_id: int | None = None,
    transform_target: int | None = None,
) -> dict[str, Any]:
    """整理 set-formation 回读结果；不一致时保留差异并提示当前阵型可能已部分变更。"""
    res = response if isinstance(response, dict) else None
    actual_ps = res.get("svc_ps") if res else None
    ev = evaluate_formation_write(requested_ps, response)
    ok = bool(ev["ok"])
    return {
        "ok": ok,
        "applied": True,
        "before": None,
        "after": {"r": 1 if ok else None, "ps": actual_ps},
        "response": response,
        "errors": ev["errors"],
        "ps": requested_ps,
        "formationDiff": ev["diff"],
        "heroSkill": hero_skill,
        "psychicsSkill": psychics_skill,
        "affixAttributeId": affix_attribute_id,
        "transformTarget": transform_target,
        "writeAttempted": ev["writeAttempted"],
        "writeOk": ev["writeOk"],
        "ambiguousWrite": ev["ambiguousWrite"],
        "ambiguousConfirmedWrite": ev["ambiguousConfirmedWrite"],
        "ambiguousPendingWrite": ev["ambiguousPendingWrite"],
        "verifiedByReadback": ev["verifiedByReadback"],
        "warnings": ev["warnings"],
    }
