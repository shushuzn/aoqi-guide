"""源兽神觉升星/升阶核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写/材料预取依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import time

from aoqi.core import write_utils as WRITE_UTILS

from .cultivate_support import (
    _call_ok,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    read_materials,
    read_pet,
    read_plan_materials,
    read_source_inventory,
    record_write_status,
)

SOURCE_STAR_UPGRADE_CMD = "2_44_1"
SOURCE_STAGE_UPGRADE_CMD = "2_44_2"


def source_slot_snapshot(pet: dict) -> dict | None:
    se = pet.get("petSacredEquipment") or {}
    slots = se.get("slots") or []
    if not slots:
        return None
    s = slots[0] or {}
    info = s.get("sacredEquipmentInfo") or {}
    return {
        "defineId": int(s.get("defineId") or info.get("defineId") or 0),
        "name": str(s.get("equipmentName") or info.get("name") or ""),
        "sourceId": str(info.get("sourceId") or ""),
        "starLevel": int(s.get("starLevel") or 0),
        "stageLevel": int(s.get("stageLevel") or 0),
        "maxStarLevel": int(s.get("maxStarLevel") or info.get("maxStarLevel") or 0),
        "maxStageLevel": int(s.get("maxStageLevel") or info.get("maxStageLevel") or 0),
        "starUpgradePlanId": int(s.get("starUpgradePlanId") or 0),
        "stageUpgradePlanId": int(s.get("stageUpgradePlanId") or 0),
    }


def parse_source_material(raw: str) -> tuple[int, int, int, int | None]:
    """解析源兽升级消耗串：普通材料 type:id:num；源兽材料 type:id:level:num。"""
    parts = str(raw).split(":")
    if len(parts) == 3:
        return int(parts[0]), int(parts[1]), int(parts[2]), None
    if len(parts) == 4 and int(parts[0]) == 24:
        return 24, int(parts[1]), int(parts[3]), int(parts[2])
    raise ValueError(f"源兽升级消耗格式异常：{raw}")


def aggregate_source_cost(cost_materials: list[str]) -> list[dict]:
    out = {}
    order = []
    for raw in cost_materials or []:
        mtype, mid, num, reserve = parse_source_material(raw)
        key = f"{mtype}:{mid}"
        if key not in out:
            out[key] = {"key": key, "type": mtype, "id": mid, "need": 0, "reserveLevels": []}
            order.append(key)
        out[key]["need"] += num
        if reserve is not None and reserve not in out[key]["reserveLevels"]:
            out[key]["reserveLevels"].append(reserve)
    return [out[k] for k in order]


def compute_source_target(slot: dict, part: str, mode: str) -> tuple[int, str]:
    if part not in ("star", "stage"):
        return 0, f"不支持的源兽操作：{part}"
    if part == "star":
        cur, max_level, label = int(slot.get("starLevel") or 0), int(slot.get("maxStarLevel") or 0), "星级"
    else:
        cur, max_level, label = int(slot.get("stageLevel") or 0), int(slot.get("maxStageLevel") or 0), "阶数"
    if max_level <= 0:
        return cur, "源兽缺少等级上限"
    if cur >= max_level:
        return cur, f"源兽{label}已满：{cur}/{max_level}"
    return (max_level if mode == "max" else min(cur + 1, max_level)), ""


def make_source_plan(pet: dict, part: str, mode: str, cost_materials: list[str],
                     material_balances: dict, material_names: dict | None = None,
                     inventory: list[dict] | None = None) -> dict:
    errors = []
    slot = source_slot_snapshot(pet)
    target = 0
    if slot is None:
        errors.append("精灵未装备源兽或未开启源兽神觉")
    elif part not in ("star", "stage"):
        errors.append(f"不支持的源兽操作：{part}")
    else:
        target, target_error = compute_source_target(slot, part, mode)
        if target_error:
            errors.append(target_error)
    materials = []
    source_ids = []
    if slot is not None and part in ("star", "stage") and target > 0 and not errors:
        for spec in aggregate_source_cost(cost_materials):
            mtype, mid, need = int(spec["type"]), int(spec["id"]), int(spec["need"])
            key = spec["key"]
            name = str((material_names or {}).get(key) or "")
            entry = {
                "key": key,
                "type": mtype,
                "id": mid,
                "name": name,
                "need": need,
                "balanceBefore": 0,
                "balanceAfter": 0,
                "sufficient": False,
            }
            if mtype == 24:
                available_items = sorted(
                    [it for it in (inventory or []) if int(it.get("defineId") or 0) == mid],
                    key=lambda it: (int(it.get("level") or 0), int(it.get("id") or 0)),
                )
                balance = len(available_items)
                selected = available_items[:need]
                selected_ids = [int(it.get("id") or 0) for it in selected]
                source_ids.extend(f"{mid}:{int(it.get('level') or 0)}" for it in selected)
                entry["balanceBefore"] = balance
                entry["balanceAfter"] = balance - need
                entry["sufficient"] = balance >= need
                entry["sourceItemIds"] = selected_ids
                if not entry["sufficient"]:
                    errors.append(f"{name or key}不足：需要 {need} 个，当前 {balance} 个")
            else:
                balance = int((material_balances or {}).get(key) or 0)
                entry["balanceBefore"] = balance
                entry["balanceAfter"] = balance - need
                entry["sufficient"] = balance >= need
                if not entry["sufficient"]:
                    errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
            materials.append(entry)
        if not materials and target > int(slot.get("starLevel" if part == "star" else "stageLevel") or 0):
            errors.append("精灵缺少源兽升级材料配置")
    return {
        "operation": "source",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "part": part,
        "mode": mode,
        "sourceDefineId": int((slot or {}).get("defineId") or 0),
        "sourceName": str((slot or {}).get("name") or ""),
        "sourceId": str((slot or {}).get("sourceId") or ""),
        "starLevelBefore": int((slot or {}).get("starLevel") or 0),
        "stageLevelBefore": int((slot or {}).get("stageLevel") or 0),
        "maxStarLevel": int((slot or {}).get("maxStarLevel") or 0),
        "maxStageLevel": int((slot or {}).get("maxStageLevel") or 0),
        "targetLevel": int(target),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "sourceIds": source_ids,
        "feasible": not errors,
        "errors": errors,
    }


def read_source_cost_materials(client, slot: dict, part: str, target: int,
                               timeout_ms: int = 20000) -> list[str]:
    out = []
    if part == "star":
        for level in range(int(slot.get("starLevel") or 0), int(target)):
            res = _call_ok(client, "SacredEquipmentService", "getStarUpgradeMaterial",
                           int(slot.get("starUpgradePlanId") or 0), level, timeout_ms=timeout_ms)
            value = res.get("value") or []
            out.extend(str(x) for x in value if x)
    else:
        for level in range(int(slot.get("stageLevel") or 0), int(target)):
            res = _call_ok(client, "SacredEquipmentService", "getStageUpgradeMaterial",
                           int(slot.get("defineId") or 0), int(slot.get("stageUpgradePlanId") or 0),
                           level, timeout_ms=timeout_ms)
            value = res.get("value") or []
            out.extend(str(x) for x in value if x)
    return out


def source_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"源兽升级被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"源兽升级被服务端拒绝（r={r}）"
    return ""


def run_source_task(client, pet_id: int, part: str, mode: str, apply: bool,
                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    slot = source_slot_snapshot(pet_before)
    if slot is None:
        out["plan"] = make_source_plan(pet_before, part, mode, [], {}, {}, [])
        out["errors"].extend(out["plan"].get("errors") or ["精灵未装备源兽或未开启源兽神觉"])
        return out
    target, target_error = compute_source_target(slot, part, mode)
    if target_error:
        out["plan"] = make_source_plan(pet_before, part, mode, [], {}, {}, [])
        out["errors"].extend(out["plan"].get("errors") or [target_error])
        return out
    cost_materials = read_source_cost_materials(client, slot, part, target, timeout_ms=timeout_ms)
    specs = aggregate_source_cost(cost_materials)
    source_define_ids = sorted({int(sp["id"]) for sp in specs if int(sp["type"]) == 24})
    inventory = read_source_inventory(client, source_define_ids, timeout_ms=timeout_ms) if source_define_ids else []
    balances, names = read_materials(client, specs, timeout_ms=timeout_ms,
                                     inventory=inventory if source_define_ids else None)
    plan = make_source_plan(pet_before, part, mode, cost_materials, balances, names, inventory)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    if part == "star":
        cmd = SOURCE_STAR_UPGRADE_CMD
        payload = {"petId": int(pet_id), "type": 1 if mode == "max" else 0, "toLevel": 0}
    else:
        cmd = SOURCE_STAGE_UPGRADE_CMD
        full = int(plan["targetLevel"]) >= int(plan["maxStageLevel"])
        payload = {
            "petId": int(pet_id),
            "type": 1 if full else 2,
            "sourceIds": plan["sourceIds"],
            "toLevel": 0 if full else int(plan["targetLevel"]),
        }
    params = call_xt_write(client, None, cmd, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(source_reject_reason(params) or f"源兽升级失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("升级后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    slot_after = source_slot_snapshot(pet_after) or {}
    remaining_ids = sorted({int(m.get("id") or 0) for m in plan["materials"] if int(m.get("type") or 0) == 24})
    inventory_after = read_source_inventory(client, remaining_ids, timeout_ms=timeout_ms) if remaining_ids else []

    after_materials = []
    material_deltas = {}
    after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms,
                                         inventory=inventory_after)
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "sourceName": str(slot_after.get("name") or ""),
        "starLevel": int(slot_after.get("starLevel") or 0),
        "stageLevel": int(slot_after.get("stageLevel") or 0),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "starLevel": out["after"]["starLevel"] - int(plan["starLevelBefore"]),
        "stageLevel": out["after"]["stageLevel"] - int(plan["stageLevelBefore"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    actual_level = out["after"]["starLevel"] if part == "star" else out["after"]["stageLevel"]
    if actual_level != int(plan["targetLevel"]):
        label = "星级" if part == "star" else "阶数"
        out["errors"].append(
            f"源兽{label}回读不一致：期望 {plan['targetLevel']}，实际 {actual_level}")
    return finish_after_write(out, status)
