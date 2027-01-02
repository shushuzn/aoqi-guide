"""星轮点亮、闪耀与突破核心。

由 `aoqi.cultivation.cultivate` 兼容导出；共享读写/材料预取依赖 `aoqi.cultivation.cultivate_support`。
"""
from __future__ import annotations

import time

from aoqi.core import write_utils as WRITE_UTILS

from .cultivate_equipment import equipment_material_entries
from .cultivate_support import (
    _batch_read_pet_after,
    _call_ok,
    call_xt_write,
    finish_after_write,
    init_write_fields,
    read_materials,
    read_pet,
    read_plan_materials,
    record_write_status,
)

STARWHEEL_LIGHT_CMD = "2_42_1"
STARWHEEL_TWINKLE_CMD = "2_42_2"
STARWHEEL_BREAKTHROUGH_CMD = "2_42_5"
_TRACE_DEFINE_CACHE: dict[int, dict] = {}


def parse_pet_astrolabe_state(pet: dict) -> dict:
    """解析 petAstrolabeStr：链之间用 | 分隔，链内星迹用 # 分隔，字段为 defineId:lighted[:twinkled]。"""
    raw = pet.get("petAstrolabeStr")
    if raw is None or str(raw).strip() == "":
        return {"chains": [], "lightedCount": 0, "slotCount": 0}
    text = str(raw).strip()
    chains = []
    for chain_index, chain_text in enumerate(text.split("|")):
        slots = []
        if chain_text.strip():
            for slot_text in chain_text.split("#"):
                parts = slot_text.split(":")
                if len(parts) < 2:
                    raise ValueError(f"星轮状态字符串格式异常：{raw}")
                slots.append({
                    "defineId": int(parts[0]),
                    "isLighted": bool(int(parts[1])),
                    "isTwinkled": bool(int(parts[2])) if len(parts) > 2 else False,
                })
        chains.append({"index": chain_index, "slots": slots})
    slot_count = sum(len(c["slots"]) for c in chains)
    lighted_count = sum(1 for c in chains for s in c["slots"] if s["isLighted"])
    return {"chains": chains, "lightedCount": lighted_count, "slotCount": slot_count}


def find_starwheel_target(state: dict, chain_index: int | None) -> tuple[dict | None, int | None, dict | None, str]:
    """定位下一条待点亮星迹；未指定链时按链顺序取第一条仍有未点亮星迹的链。"""
    chains = state.get("chains") or []
    if not chains:
        return None, None, None, "精灵未开启星轮或缺少 petAstrolabeStr"
    if chain_index is not None:
        chain = next((c for c in chains if int(c.get("index") if c.get("index") is not None else -1) == int(chain_index)), None)
        if chain is None:
            return None, None, None, f"星轮链 {chain_index} 不存在"
        for slot_index, slot in enumerate(chain.get("slots") or []):
            if not slot.get("isLighted"):
                return chain, slot_index, slot, ""
        return None, None, None, f"星轮链 {chain_index} 已全部点亮"
    for chain in chains:
        for slot_index, slot in enumerate(chain.get("slots") or []):
            if not slot.get("isLighted"):
                return chain, slot_index, slot, ""
    return None, None, None, "星轮所有星迹已全部点亮"


def parse_light_up_cost(define: dict) -> list[tuple[int, int, int]]:
    materials = define.get("lightUpCostMaterials")
    if materials is None:
        materials = [x for x in str(define.get("lightUpCost") or "").split("#") if x]
    out = []
    for raw in materials or []:
        parts = str(raw).split(":")
        if len(parts) != 3:
            raise ValueError(f"星迹点亮消耗格式异常：{raw}")
        out.append((int(parts[0]), int(parts[1]), int(parts[2])))
    return out


def read_trace_define(client, define_id: int, timeout_ms: int = 20000) -> dict:
    did = int(define_id)
    if did in _TRACE_DEFINE_CACHE:
        return _TRACE_DEFINE_CACHE[did]
    res = _call_ok(client, "AstrolabeService", "getTraceDefine", did, timeout_ms=timeout_ms)
    value = res.get("value")
    if not isinstance(value, dict):
        raise RuntimeError(f"无法读取星迹 {define_id} 的定义")
    _TRACE_DEFINE_CACHE[did] = value
    return value


def make_starwheel_plan(pet: dict, chain_index: int | None, material_balances: dict,
                        trace_defines: dict, material_names: dict | None = None) -> dict:
    errors = []
    try:
        state = parse_pet_astrolabe_state(pet)
    except ValueError as exc:
        state = {"chains": [], "lightedCount": 0, "slotCount": 0}
        errors.append(str(exc))
    chain, slot_index, slot, target_error = find_starwheel_target(state, chain_index)
    if target_error:
        errors.append(target_error)
    define_id = int((slot or {}).get("defineId") or 0)
    define = (trace_defines or {}).get(define_id) or (trace_defines or {}).get(str(define_id)) or {}
    materials = []
    if slot is not None and not define:
        errors.append(f"缺少星迹 {define_id} 的定义")
    elif slot is not None:
        for mtype, mid, need in parse_light_up_cost(define):
            key = f"{mtype}:{mid}"
            balance = int((material_balances or {}).get(key) or 0)
            name = str((material_names or {}).get(key) or "")
            sufficient = balance >= need
            materials.append({
                "key": key,
                "type": mtype,
                "id": mid,
                "name": name,
                "need": need,
                "balanceBefore": balance,
                "balanceAfter": balance - need,
                "sufficient": sufficient,
            })
            if not sufficient:
                errors.append(f"{name or key}不足：需要 {need}，当前 {balance}")
    return {
        "operation": "starwheel",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "chainIndex": int(chain.get("index")) if chain is not None else (int(chain_index) if chain_index is not None else None),
        "chainSlotIndex": slot_index,
        "traceDefineId": define_id if slot is not None else None,
        "traceName": str(define.get("name") or ""),
        "traceBasicBuff": str(define.get("basicBuff") or ""),
        "traceBattlePower": int(define.get("battlePower") or 0),
        "traceTwinkleBuff": str(define.get("twinkleBuff") or ""),
        "lightedCountBefore": int(state.get("lightedCount") or 0),
        "slotCount": int(state.get("slotCount") or 0),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors,
        "errors": errors,
    }


def starwheel_reject_reason(params: dict) -> str:
    dollar = params.get("$")
    if dollar and not WRITE_UTILS.is_nonfatal_dollar(dollar):
        return f"星轮点亮被服务端拒绝（errors={params.get('$')}）"
    r = params.get("r")
    if r not in (None, 1, "1"):
        return f"星轮点亮被服务端拒绝（r={r}）"
    return ""


def parse_starwheel_chains(raw: str | None) -> list[int]:
    if not raw or not str(raw).strip():
        return []
    out = []
    for tok in str(raw).replace(" ", ",").split(","):
        t = tok.strip()
        if not t:
            continue
        if not t.isdigit():
            raise ValueError(f"星轮闪耀链编号格式异常：{t}")
        val = int(t)
        if val not in out:
            out.append(val)
    return out


def starwheel_twinkle_meta(pet: dict) -> dict:
    """提取每条链的资深星迹（可闪耀）状态与闪耀上限。"""
    try:
        state = parse_pet_astrolabe_state(pet)
    except ValueError:
        state = {"chains": []}
    raw_chains = {int(c.get("index") if c.get("index") is not None else i): c
                  for i, c in enumerate(state.get("chains") or [])}
    astro = pet.get("petAstrolabe") if isinstance(pet.get("petAstrolabe"), dict) else {}
    nested = astro.get("chains") or astro.get("_chains") or []
    senior = {}
    for i, chain in enumerate(nested):
        if not isinstance(chain, dict):
            continue
        ci_val = chain.get("index") if chain.get("index") is not None else chain.get("_index")
        ci = int(ci_val if ci_val is not None else i)
        raw_slots = (raw_chains.get(ci) or {}).get("slots") or []
        chain_slots = chain.get("slots") or chain.get("_slots") or []
        for j, trace in enumerate(chain_slots):
            if not isinstance(trace, dict):
                continue
            pos = trace.get("pos") if isinstance(trace.get("pos"), dict) else {}
            lt = pos.get("locatedType") if isinstance(pos.get("locatedType"), dict) else {}
            if not lt:
                lt = pos.get("_locatedType") if isinstance(pos.get("_locatedType"), dict) else {}
            loc_id = lt.get("id") if lt.get("id") is not None else lt.get("_id")
            is_senior = bool(lt.get("isSenior")) or (loc_id is not None and int(loc_id) == 2)
            if not is_senior:
                continue
            raw = raw_slots[j] if j < len(raw_slots) else {}
            t_def = trace.get("defineId") if trace.get("defineId") is not None else trace.get("_defineId")
            t_light = trace.get("isLighted") if trace.get("isLighted") is not None else trace.get("_isLighted")
            t_tw = trace.get("isTwinkled") if trace.get("isTwinkled") is not None else trace.get("_isTwinkled")
            senior[ci] = {
                "chainIndex": ci,
                "slotIndex": j,
                "defineId": int(t_def if t_def is not None else (raw.get("defineId") or 0)),
                "isLighted": bool(t_light if t_light is not None else raw.get("isLighted")),
                "isTwinkled": bool(t_tw if t_tw is not None else raw.get("isTwinkled")),
                "isSenior": True,
            }
    # 真实账号序列化后的 petAstrolabe 可能不含 locatedType，只保留原始槽位；
    # 星轮链结构里每条多槽链的最后一个槽位即资深星迹。
    for ci, chain in raw_chains.items():
        slots = chain.get("slots") or []
        if ci not in senior and len(slots) >= 2:
            j = len(slots) - 1
            raw = slots[j]
            senior[ci] = {
                "chainIndex": ci,
                "slotIndex": j,
                "defineId": int(raw.get("defineId") or 0),
                "isLighted": bool(raw.get("isLighted")),
                "isTwinkled": bool(raw.get("isTwinkled")),
                "isSenior": True,
            }
    max_count = pet.get("astrolabeMaxTwinkleCounts")
    if max_count is None:
        max_count = (pet.get("dictData") or {}).get("astrolabeTwinkleCounts")
    twinkled = sorted(ci for ci, meta in senior.items() if meta.get("isTwinkled"))
    return {"senior": senior, "maxCount": int(max_count or 0), "twinkledChains": twinkled,
            "hasStructure": bool(nested) or bool(raw_chains)}


def make_starwheel_breakthrough_plan(pet: dict, material_balances: dict,
                                     material_names: dict | None = None) -> dict:
    errors = []
    state = parse_pet_astrolabe_state(pet)
    if pet.get("hasAstrolabeBreakthrough"):
        errors.append("星轮已经突破")
    if not pet.get("isCanAstrolabeBreakthrough"):
        errors.append("当前精灵不支持星轮突破")
    unlighted = [s.get("defineId") for c in state.get("chains") or []
                 for s in c.get("slots") or [] if not s.get("isLighted")]
    if unlighted:
        errors.append(f"需要激活所有非专属星迹后方可进行星轮突破（未点亮 {len(unlighted)} 条）")
    costs = (pet.get("dictData") or {}).get("astrolabeBreakCosts") or []
    cost_items = []
    if isinstance(costs, list):
        cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs if x]})
    elif isinstance(costs, str):
        cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs.split("#") if x]})
    materials, mat_errors = equipment_material_entries(cost_items, material_balances, material_names)
    return {
        "operation": "starwheel",
        "starwheelAction": "breakthrough",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "hasAstrolabeBreakthroughBefore": bool(pet.get("hasAstrolabeBreakthrough")),
        "isCanAstrolabeBreakthrough": bool(pet.get("isCanAstrolabeBreakthrough")),
        "unlightedCount": len(unlighted),
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": materials,
        "feasible": not errors and not mat_errors,
        "errors": errors + mat_errors,
    }


def make_starwheel_twinkle_plan(pet: dict, chains: list[int], material_balances: dict | None = None,
                                material_names: dict | None = None) -> dict:
    errors = []
    meta = starwheel_twinkle_meta(pet)
    senior = meta["senior"]
    selected = sorted({int(x) for x in (chains or [])})
    if not selected:
        errors.append("需要 --starwheel-twinkle-chains 指定要闪耀的星轮链（逗号分隔）")
    if not meta["hasStructure"]:
        errors.append("精灵缺少星轮星迹结构 petAstrolabe")
    max_count = int(meta["maxCount"])
    if max_count <= 0:
        errors.append("精灵缺少星轮闪耀上限")
    elif len(selected) > max_count:
        errors.append(f"闪耀数量超过上限：选择 {len(selected)}，上限 {max_count}")
    twinkle_items = []
    for ci in selected:
        info = senior.get(ci)
        if info is None:
            errors.append(f"星轮链 {ci} 没有可闪耀的资深星迹")
            continue
        if not info.get("isLighted"):
            errors.append(f"星轮链 {ci} 的资深星迹尚未点亮，不能闪耀")
        twinkle_items.append({
            "chainIndex": ci,
            "defineId": int(info.get("defineId") or 0),
            "isLighted": bool(info.get("isLighted")),
            "isTwinkled": bool(info.get("isTwinkled")),
        })
    if selected and not errors and sorted(meta["twinkledChains"]) == selected:
        errors.append("所选星轮链已处于闪耀状态，无需重复设置")
    return {
        "operation": "starwheel",
        "starwheelAction": "twinkle",
        "petId": int(pet.get("id") or 0),
        "raceId": int(pet.get("raceId") or 0),
        "name": str(pet.get("name") or ""),
        "twinkleChains": selected,
        "twinkleItems": twinkle_items,
        "twinkledChainsBefore": meta["twinkledChains"],
        "maxTwinkleCount": max_count,
        "battlePowerBefore": int(pet.get("battlePower") or 0),
        "materials": [],
        "feasible": not errors,
        "errors": errors,
    }


def run_starwheel_twinkle_task(client, pet_id: int, chains_raw: str | None, apply: bool,
                               settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    try:
        chains = parse_starwheel_chains(chains_raw)
    except ValueError as exc:
        out["errors"].append(str(exc))
        return out
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    plan = make_starwheel_twinkle_plan(pet_before, chains)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    payload = {"pi": int(pet_id), "pos": ",".join(str(x) for x in plan["twinkleChains"])}
    params = call_xt_write(client, None, STARWHEEL_TWINKLE_CMD, payload, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮闪耀失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("闪耀后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    meta_after = starwheel_twinkle_meta(pet_after)
    after_chains = meta_after["twinkledChains"]
    out["after"] = {
        "twinkledChains": after_chains,
        "maxTwinkleCounts": int(meta_after["maxCount"]),
        "senior": sorted(meta_after["senior"].values(),
                         key=lambda x: int(x.get("chainIndex") or 0)),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starWheelPower": int(pet_after.get("curStarWheelPower") or 0),
    }
    out["delta"] = {
        "twinkledChains": sorted(set(after_chains) - set(plan["twinkledChainsBefore"])),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
    }
    if sorted(after_chains) != sorted(plan["twinkleChains"]):
        out["errors"].append(
            f"星轮闪耀回读不一致：期望 {plan['twinkleChains']}，实际 {after_chains}")
    return finish_after_write(out, status)


def run_starwheel_breakthrough_task(client, pet_id: int, apply: bool,
                                    settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    costs = (pet_before.get("dictData") or {}).get("astrolabeBreakCosts") or []
    cost_items = parse_light_up_cost({"lightUpCostMaterials": [x for x in costs if x]}) if isinstance(costs, list) else []
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_starwheel_breakthrough_plan(pet_before, balances, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out
    params = call_xt_write(client, None, STARWHEEL_BREAKTHROUGH_CMD, {"pi": int(pet_id)}, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮突破失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("突破后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("突破后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    after_mats = []
    mat_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_mats.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        mat_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "hasAstrolabeBreakthrough": bool(pet_after.get("hasAstrolabeBreakthrough")),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "starWheelPower": int(pet_after.get("curStarWheelPower") or 0),
        "materials": after_mats,
    }
    out["delta"] = {
        "hasAstrolabeBreakthrough": int(bool(pet_after.get("hasAstrolabeBreakthrough"))) - int(bool(pet_before.get("hasAstrolabeBreakthrough"))),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": mat_deltas,
    }
    if not pet_after.get("hasAstrolabeBreakthrough"):
        out["errors"].append("星轮突破后回读 hasAstrolabeBreakthrough 仍为 false")
    return finish_after_write(out, status)


def run_starwheel_task(client, pet_id: int, chain_index: int | None, apply: bool,
                       settle_seconds: float = 1.0, timeout_ms: int = 20000) -> dict:
    out = init_write_fields({"ok": False, "applied": False, "petId": int(pet_id), "plan": None,
                             "after": None, "delta": None, "errors": []})
    pet_before = read_pet(client, pet_id, timeout_ms=timeout_ms)
    if pet_before is None:
        out["errors"].append(f"背包中找不到精灵 id={pet_id}")
        return out
    try:
        state_before = parse_pet_astrolabe_state(pet_before)
    except ValueError as exc:
        state_before = {"chains": [], "lightedCount": 0, "slotCount": 0}
        out["errors"].append(str(exc))
        out["plan"] = make_starwheel_plan(pet_before, chain_index, {}, {})
        return out
    chain, slot_index, slot, target_error = find_starwheel_target(state_before, chain_index)
    if target_error:
        out["plan"] = make_starwheel_plan(pet_before, chain_index, {}, {})
        out["errors"].extend(out["plan"].get("errors") or [target_error])
        return out

    define_id = int(slot.get("defineId") or 0)
    define = read_trace_define(client, define_id, timeout_ms=timeout_ms)
    cost_items = parse_light_up_cost(define)
    cost_specs = [(mtype, mid) for mtype, mid, _need in cost_items]
    balances, names = read_materials(client, cost_specs, timeout_ms=timeout_ms)
    plan = make_starwheel_plan(pet_before, chain_index, balances, {define_id: define}, names)
    out["plan"] = plan
    if not plan["feasible"]:
        out["errors"].extend(plan["errors"])
        return out
    if not apply:
        out["ok"] = True
        return out

    params = call_xt_write(client, None, STARWHEEL_LIGHT_CMD,
                           {"pi": int(pet_id), "i": int(plan["chainIndex"])}, timeout_ms=timeout_ms)
    status = record_write_status(out, params, require_r=True)
    if status["definiteFail"]:
        out["errors"].append(starwheel_reject_reason(params) or f"星轮点亮失败（{status['error']}）")
        return out
    out["applied"] = True
    if settle_seconds > 0:
        time.sleep(settle_seconds)
    batch_after = _batch_read_pet_after(client, pet_id, plan["materials"], timeout_ms=timeout_ms)
    if batch_after is not None:
        pet_after, after_balances = batch_after
    else:
        pet_after = read_pet(client, pet_id, timeout_ms=timeout_ms)
        if pet_after is None:
            out["errors"].append("点亮后回读不到精灵")
            return finish_after_write(out, status, verified=False)
        after_balances = read_plan_materials(client, plan["materials"], timeout_ms=timeout_ms)
    if pet_after is None:
        out["errors"].append("点亮后回读不到精灵")
        return finish_after_write(out, status, verified=False)
    state_after = parse_pet_astrolabe_state(pet_after)
    meta_after = starwheel_twinkle_meta(pet_after)
    chain_after = next((c for c in state_after["chains"] if c["index"] == plan["chainIndex"]), None)
    slots_after = (chain_after or {}).get("slots") or []
    target_after = slots_after[plan["chainSlotIndex"]] if plan["chainSlotIndex"] < len(slots_after) else {}
    after_materials = []
    material_deltas = {}
    for mat in plan["materials"]:
        qty_after = int(after_balances.get(mat["key"]) or 0)
        after_materials.append({"key": mat["key"], "name": mat["name"], "balance": int(qty_after)})
        material_deltas[mat["key"]] = int(qty_after) - int(mat["balanceBefore"])
        if int(qty_after) > int(mat["balanceBefore"]) - int(mat["need"]):
            out["errors"].append(
                f"{mat['name'] or mat['key']}未按预期扣减：before={mat['balanceBefore']}, after={qty_after}")
    out["after"] = {
        "lightedCount": int(state_after["lightedCount"]),
        "slotCount": int(state_after["slotCount"]),
        "chainSlots": slots_after,
        "maxTwinkleCounts": int(meta_after["maxCount"]),
        "twinkledChains": meta_after["twinkledChains"],
        "senior": sorted(meta_after["senior"].values(),
                         key=lambda x: int(x.get("chainIndex") or 0)),
        "battlePower": int(pet_after.get("battlePower") or 0),
        "materials": after_materials,
    }
    out["delta"] = {
        "lightedCount": int(state_after["lightedCount"]) - int(state_before["lightedCount"]),
        "battlePower": out["after"]["battlePower"] - int(plan["battlePowerBefore"]),
        "materials": material_deltas,
    }
    if not target_after or not target_after.get("isLighted"):
        out["errors"].append(
            f"星迹回读未点亮：chain={plan['chainIndex']}, slot={plan['chainSlotIndex']}")
    elif int(target_after.get("defineId") or 0) != int(plan["traceDefineId"]):
        out["errors"].append(
            f"星迹回读不一致：期望 define={plan['traceDefineId']}，实际 {target_after.get('defineId')}")
    if out["delta"]["lightedCount"] != 1:
        out["errors"].append(
            f"已点亮星迹数量未按预期 +1：delta={out['delta']['lightedCount']}")
    return finish_after_write(out, status)
