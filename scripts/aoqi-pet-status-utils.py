#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拥有精灵状态口径公共工具（只读）。

统一区分「背包可用 / 仓库已拥有需取回 / 未拥有 / 歧义待核对」等状态，避免把
`bag=vip` 的仓库精灵误报成未拥有或不能用。所有函数只处理传入的快照数据，不连接游戏。
"""
from __future__ import annotations

from typing import Any

PACK_READY = "pack_ready"
WAREHOUSE_NEEDS_RETRIEVE = "warehouse_needs_retrieve"
OWNED_NOT_DEPLOYABLE = "owned_not_deployable"
OWNED_RELATIVE_ONLY = "owned_relative_only"
NOT_OWNED_EXACT = "not_owned_exact"
AMBIGUOUS_NAME = "ambiguous_name"
UNVERIFIED = "unverified"

STATUS_MESSAGES = {
    PACK_READY: "已拥有且在背包，可直接上阵",
    WAREHOUSE_NEEDS_RETRIEVE: "已拥有但在仓库；先在游戏内取回背包后即可上阵，不是未拥有或不能用",
    OWNED_NOT_DEPLOYABLE: "已拥有该形态，但当前快照没有可单独上阵实例（可能是契约兽或缺少实例 id），需按契约配对或重新扫描核对",
    OWNED_RELATIVE_ONLY: "仅拥有同进化链其它形态，需先取得或切换为目标形态",
    NOT_OWNED_EXACT: "当前拥有快照未找到该官方形态；需核对获取方式或前置，不能据此断言形态不对",
    AMBIGUOUS_NAME: "名称匹配多个官方形态，先按官方 raceId 或完整官方名核对，暂不下拥有结论",
    UNVERIFIED: "未按官方 raceId 或完整官方名核对，暂不下拥有结论",
}


def bag_of(pet: dict[str, Any]) -> str:
    """读取精灵所在位置；缺失 bag 时按背包处理（与现有缓存默认一致）。"""
    return str(pet.get("bag") or "pack")


def instance_brief(pet: dict[str, Any]) -> dict[str, Any]:
    """输出可汇报的实例摘要，保留 bag 供区分背包/仓库。"""
    out: dict[str, Any] = {
        "id": pet.get("id"),
        "raceId": pet.get("raceId"),
        "name": pet.get("name"),
        "bag": bag_of(pet),
    }
    for key in ("level", "power"):
        if pet.get(key) is not None:
            out[key] = pet.get(key)
    return out


def status_result(status: str, instances: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """构造统一状态字段；ownedExact 仅在已核对到精确形态时为布尔，否则为 None。"""
    rows = [p for p in (instances or []) if isinstance(p, dict)]
    pack_ids = [p.get("id") for p in rows if bag_of(p) == "pack" and p.get("id") is not None]
    warehouse_ids = [p.get("id") for p in rows if bag_of(p) == "vip" and p.get("id") is not None]
    known = status not in (AMBIGUOUS_NAME, UNVERIFIED)
    owned = bool(rows) if known else None
    return {
        "availability": status,
        "availabilityMessage": STATUS_MESSAGES.get(status, status),
        "ownedExact": owned,
        "ownedInPack": bool(pack_ids) if known else None,
        "ownedInWarehouse": bool(warehouse_ids) if known else None,
        "warehouseNeedsRetrieve": status == WAREHOUSE_NEEDS_RETRIEVE,
        "formationUsableAfterRetrieve": bool(pack_ids or warehouse_ids) if known else None,
        "packInstanceIds": pack_ids if known else [],
        "warehouseInstanceIds": warehouse_ids if known else [],
        "instances": [instance_brief(p) for p in rows] if known else [],
    }


def classify_instances(instances: list[dict[str, Any]]) -> dict[str, Any]:
    """按目标精确形态的拥有实例列表分类，覆盖背包/仓库/不可单独上阵/未拥有四态。"""
    rows = [p for p in (instances or []) if isinstance(p, dict)]
    if not rows:
        return status_result(NOT_OWNED_EXACT, [])
    pack_ids = [p.get("id") for p in rows if bag_of(p) == "pack" and p.get("id") is not None]
    warehouse_ids = [p.get("id") for p in rows if bag_of(p) == "vip" and p.get("id") is not None]
    if pack_ids:
        status = PACK_READY
    elif warehouse_ids:
        status = WAREHOUSE_NEEDS_RETRIEVE
    else:
        status = OWNED_NOT_DEPLOYABLE
    return status_result(status, rows)


def find_owned_instances(
    owned_pets: list[dict[str, Any]],
    *,
    race_id: int | None = None,
    official_name: str | None = None,
    sid: int | None = None,
) -> list[dict[str, Any]]:
    """按 raceId 优先、其次完整官方名（再次 sid）查找精确形态实例。"""
    rows = [p for p in (owned_pets or []) if isinstance(p, dict)]
    if race_id is not None:
        return [p for p in rows if str(p.get("raceId") or "").strip() == str(race_id)]
    if official_name:
        target = " ".join(str(official_name).split())
        matched = [p for p in rows if " ".join(str(p.get("name") or "").split()) == target]
        if matched:
            return matched
        if sid is not None:
            return [p for p in rows if str(p.get("sid") or "").strip() == str(sid)]
        return []
    if sid is not None:
        return [p for p in rows if str(p.get("sid") or "").strip() == str(sid)]
    return []
