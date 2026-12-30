#!/usr/bin/env python3
"""按帕累托前沿自动培养精灵，直到各项材料不足或培养完成。

流程：只读采集当前培养状态 → 计算帕累托前沿 → 按前沿顺序逐只尝试可执行培养项
（等级 / 星神槽 / 星轮点亮、闪耀与突破 / 源兽神觉升星与升阶 / 元魂升级与觉醒 /
专精选择与升级 / 装备升星与突破），每次写入都复用 `aoqi-cultivate.py` 的预览阻断与
回读校验；某项被材料或条件阻断后停止该项并继续下一项，直到前沿精灵都无可行动作或
达到动作上限。默认只读，只有显式 `--apply` 才真正写入；结果只写仓库外。

装备自动培养只执行升星与突破，不自动吸收仓库源兽、不自动替换装备，避免消耗需要
用户决定的仓库素材。金币天赋为随机重随，可能降低当前天赋战力并持续消耗金币；默认
目标天赋值固定为 900，排在确定性培养项之后执行，且仅在每次重随严格提升天赋战力时
继续，出现回退或持平立即停止并把原因写入跨轮阻断缓存。
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_cultivate_pareto_auto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto-auto.json")
DEFAULT_BLOCKED_CACHE = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-blocked-cache.json")
DEFAULT_BLOCKED_CACHE_TTL_HOURS = 24.0
BLOCK_BASE_ORDER = ("levelup", "stargod", "starwheel", "source", "badge", "proficient", "equipment")
DEFAULT_ERAS = "灵初,神运"
DEFAULT_TALENT_TARGET = 900


def load_mod(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POLICY = load_mod("aoqi_cultivation_policy_for_auto", "aoqi-cultivation-policy.py")


class CultivationInterrupted(Exception):
    """用户终止信号在当前动作边界触发，用于保留已完成动作的结果。"""


def write_json_atomic(path: str, data: dict) -> None:
    """原子写结果 JSON，避免进程被终止时留下半截文件。"""
    WRITE_UTILS.atomic_write_json(path, data, indent=1)


def compact_result(op: str, pet_id: int, res: dict) -> dict:
    plan = res.get("plan") or {}
    after = res.get("after") or {}
    entry = {
        "op": op,
        "petId": pet_id,
        "ok": bool(res.get("ok")),
        "applied": bool(res.get("applied")),
        "errors": list(res.get("errors") or []),
        "planSummary": {
            k: plan.get(k) for k in (
                "targetLevel", "goldCost", "slot", "chain", "targetStage",
                "badgeAction", "proficientId", "proficientName", "action", "mode",
                "starwheelAction", "twinkleChains", "targetEquipment", "materials",
            ) if k in plan
        },
        "delta": res.get("delta"),
        "afterBattlePower": after.get("battlePower") or after.get("power"),
        "afterTalentPower": after.get("talentPower"),
        "afterMaxTalentPower": after.get("maxTalentPower"),
    }
    if isinstance(after.get("senior"), list):
        entry["afterSenior"] = after["senior"]
        entry["afterMaxTwinkleCounts"] = after.get("maxTwinkleCounts")
    return entry


def choose_proficient_id(candidates: dict) -> int:
    """优先官方推荐专精；推荐不在可选列表时退回可选列表中最小可用编号。"""
    raw_suit = (candidates or {}).get("suitProficient")
    if isinstance(raw_suit, str):
        suit = [int(x) for x in raw_suit.split(",") if x.strip().isdigit()]
    elif isinstance(raw_suit, list):
        suit = []
        for x in raw_suit:
            try:
                if int(x or 0) > 0:
                    suit.append(int(x))
            except (TypeError, ValueError):
                continue
    else:
        suit = []
    suit = sorted(set(suit))
    rec = int((candidates or {}).get("recProficient") or 0)
    if rec > 0 and rec in suit:
        return rec
    return suit[0] if suit else 0


def choose_twinkle_chains(meta: dict) -> list[int] | None:
    """在已点亮且未闪耀的资深星迹里补足闪耀链，保留原有已闪耀链。"""
    if not (meta or {}).get("hasStructure"):
        return None
    max_count = int((meta or {}).get("maxCount") or 0)
    if max_count <= 0:
        return None
    existing = sorted({int(x) for x in (meta or {}).get("twinkledChains") or []})
    senior = (meta or {}).get("senior") or {}
    eligible = sorted(
        int(ci) for ci, info in senior.items()
        if isinstance(info, dict) and info.get("isLighted") and not info.get("isTwinkled")
        and int(ci) not in existing
    )
    if not eligible or len(existing) >= max_count:
        return None
    slots_left = max_count - len(existing)
    desired = sorted(existing + eligible[:slots_left])
    if desired == existing:
        return None
    return desired


def snapshot_twinkle_meta(raw_ast: dict) -> dict | None:
    """从培养扫描快照构造星轮闪耀元信息；旧快照缺少 senior 字段时返回 None 回退实时读取。"""
    raw_senior = raw_ast.get("senior")
    if not isinstance(raw_senior, list):
        return None
    senior = {}
    for item in raw_senior:
        if not isinstance(item, dict):
            continue
        try:
            ci = int(item.get("chainIndex"))
        except (TypeError, ValueError):
            continue
        senior[ci] = {
            "chainIndex": ci,
            "slotIndex": int(item.get("slotIndex") or 0),
            "defineId": int(item.get("defineId") or 0),
            "isLighted": bool(item.get("isLighted")),
            "isTwinkled": bool(item.get("isTwinkled")),
            "isSenior": True,
        }
    twinkled = sorted(ci for ci, meta in senior.items() if meta.get("isTwinkled"))
    return {
        "hasStructure": bool(raw_ast.get("chains")),
        "maxCount": int(raw_ast.get("maxTwinkleCounts") or 0),
        "twinkledChains": twinkled,
        "senior": senior,
    }


def _compatible_equipment_candidates(eq_info: dict) -> list[dict]:
    out = []
    for cand in (eq_info or {}).get("candidates") or []:
        if not isinstance(cand, dict) or int(cand.get("defineId") or 0) <= 0:
            continue
        etype = cand.get("equipmentType")
        if etype is not None and int(etype or 0) != 0:
            continue
        if cand.get("count") is not None and int(cand.get("count") or 0) <= 0:
            continue
        out.append(cand)
    return out


def _equipment_targets_from_snapshot(raw_pet: dict) -> list[dict]:
    empty_slots = _empty_equipment_slots(raw_pet)
    candidates = _compatible_equipment_candidates(raw_pet.get("equipment") or {})
    ordered = []
    for cand in candidates:
        did = int(cand.get("defineId") or 0)
        lv = int(cand.get("maxLevel") or ((cand.get("levels") or [0])[0]) or 0)
        if did > 0 and lv > 0:
            ordered.append((lv, did, cand))
    ordered.sort(key=lambda x: (-x[0], x[1]))
    used = set()
    out = []
    for slot in sorted(empty_slots):
        pick = None
        for lv, did, cand in ordered:
            if did in used:
                continue
            pick = (lv, did, cand)
            break
        if not pick:
            break
        lv, did, cand = pick
        used.add(did)
        out.append({"slot": slot, "defineId": did, "level": lv,
                    "name": str(cand.get("name") or ""),
                    "equipmentType": int(cand.get("equipmentType") or 0)})
    return out


def _action_priority_score(action: dict) -> float:
    return POLICY.action_priority_score(action)


def allocate_action_caps(frontier: list[dict], max_actions: int) -> dict[int, int]:
    """按可行动动作数与最高优先级收益分给前沿精灵分配动作上限。

    每个有可行动作的精灵先保底 1 个；剩余预算按
    `动作数 × (1 + min(1, 该精灵最高 priorityScore))` 的比例分配，最大余数补齐。
    """
    active = []
    for rec in frontier or []:
        actions = [
            a for a in (rec.get("priorityActions") or rec.get("nextActions") or [])
            if isinstance(a, dict) and a.get("feasible", True) is not False
        ]
        pid = int(rec.get("petId") or 0)
        if pid <= 0 or not actions:
            continue
        best = max((_action_priority_score(a) for a in actions), default=0.0)
        weight = max(1, len(actions)) * (1.0 + min(1.0, best))
        active.append((pid, weight))
    if len(active) <= 1 or max_actions <= 0:
        return {}
    caps = {pid: 1 for pid, _ in active}
    remaining = max_actions - len(active)
    if remaining <= 0:
        return caps
    total = sum(w for _, w in active)
    raw = {pid: remaining * weight / total for pid, weight in active}
    for pid, _ in active:
        caps[pid] += int(raw[pid])
    left = remaining - sum(int(raw[pid]) for pid, _ in active)
    order = sorted(active, key=lambda x: (-(raw[x[0]] - int(raw[x[0]])), -x[1], x[0]))
    for i in range(left):
        caps[order[i % len(order)][0]] += 1
    return caps


def _balance_value(balances: dict | None, key: str, item_id: int | None = None):
    if not isinstance(balances, dict):
        return None
    if item_id is not None:
        items = balances.get("items")
        if not isinstance(items, dict):
            return None
        for k in (str(item_id), item_id):
            if k in items:
                return int(items.get(k) or 0)
        return None
    if key not in balances or balances.get(key) is None:
        return None
    try:
        return int(balances.get(key) or 0)
    except (TypeError, ValueError):
        return None


def _material_balance(balances: dict | None, mtype: int, mid: int):
    mtype, mid = int(mtype), int(mid)
    if mtype == 8:
        if mid == 1:
            return _balance_value(balances, "gold")
        if mid == 2:
            return _balance_value(balances, "diamond")
        if mid == 33:
            return _balance_value(balances, "goldBean")
        return None
    if mtype == 4:
        return _balance_value(balances, "", item_id=mid)
    if mtype == 24:
        items = (balances or {}).get("sourceItems") if isinstance(balances, dict) else None
        if isinstance(items, dict) and str(mid) in items:
            try:
                return int(items.get(str(mid)) or 0)
            except (TypeError, ValueError):
                return None
    return None


def _next_starwheel_slot_define_id(raw_ast: dict | None) -> int:
    if not isinstance(raw_ast, dict):
        return 0
    for chain in raw_ast.get("chains") or []:
        if not isinstance(chain, dict):
            continue
        for slot in chain.get("slots") or []:
            if not isinstance(slot, dict) or slot.get("isLighted"):
                continue
            did = int(slot.get("defineId") or 0)
            if did > 0:
                return did
    return 0


def _mark_next_starwheel_slot_lighted(raw_ast: dict) -> None:
    changed = False
    chains = []
    for chain in raw_ast.get("chains") or []:
        if not isinstance(chain, dict):
            chains.append(chain)
            continue
        chain_copy = dict(chain)
        slots = []
        for slot in chain.get("slots") or []:
            if not changed and isinstance(slot, dict) and not slot.get("isLighted"):
                slot_copy = dict(slot)
                slot_copy["isLighted"] = True
                slots.append(slot_copy)
                changed = True
            else:
                slots.append(slot)
        chain_copy["slots"] = slots
        chains.append(chain_copy)
    if changed:
        raw_ast["chains"] = chains


def _starwheel_preflight_reason(raw_ast: dict | None, balances: dict | None, cult,
                                client, timeout_ms: int) -> str | None:
    """按下一未点亮星迹的真实点亮消耗做库存预检；配置不可得时返回 None。"""
    did = _next_starwheel_slot_define_id(raw_ast)
    if did <= 0:
        return None
    reader = getattr(cult, "read_trace_define", None)
    parser = getattr(cult, "parse_light_up_cost", None)
    if not callable(reader) or not callable(parser):
        return None
    try:
        define = reader(client, did, timeout_ms=timeout_ms)
        if not isinstance(define, dict) or not define:
            return f"星轮预检读取失败：星迹 {did} 定义不存在或格式非法"
        items = parser(define)
    except Exception as exc:
        return f"星轮预检读取/解析失败（星迹 {did}）：{type(exc).__name__}: {exc}"
    shortages = []
    for mtype, mid, need in items or []:
        need_i = int(need or 0)
        if need_i <= 0:
            continue
        bal = _material_balance(balances, mtype, mid)
        if bal is not None and bal < need_i:
            shortages.append(
                f"星迹 {did} 材料 {int(mtype)}:{int(mid)} 不足：需要 {need_i}，当前 {bal}")
    return "；".join(shortages) or None


def _source_preflight_reason(slot: dict | None, part: str, balances: dict | None,
                             cult) -> str | None:
    """按扫描快照中的下一级源兽升级消耗预检库存。"""
    if not isinstance(slot, dict):
        return None
    raw_costs = slot.get("nextStarCost" if part == "star" else "nextStageCost")
    if not isinstance(raw_costs, list) or not raw_costs:
        return None
    parser = getattr(cult, "parse_source_material", None)
    if not callable(parser):
        return None
    totals: dict[tuple[int, int], int] = {}
    for raw in raw_costs:
        try:
            mtype, mid, num, _reserve = parser(str(raw))
            mtype, mid, need = int(mtype), int(mid), int(num)
        except Exception as exc:
            return f"源兽预检解析失败（{part} 消耗 {raw!r}）：{type(exc).__name__}: {exc}"
        if need <= 0:
            continue
        key = (mtype, mid)
        totals[key] = totals.get(key, 0) + need
    if not totals:
        return None
    shortages = []
    for (mtype, mid), need in sorted(totals.items()):
        bal = _material_balance(balances, mtype, mid)
        if bal is not None and bal < need:
            shortages.append(
                f"源兽升级材料 {mtype}:{mid} 不足：需要 {need}，当前 {bal}")
    return "；".join(shortages) or None


def _badge_activate_preflight_reason(slot_data: dict | None, balances: dict | None,
                                     cult) -> str | None:
    """按扫描到的元魂觉醒消耗串预检库存。"""
    if not isinstance(slot_data, dict):
        return None
    excl = slot_data.get("exclusive")
    if not isinstance(excl, dict):
        return None
    raw = str(excl.get("materialStrToActivate") or "")
    if not raw:
        return None
    parser = getattr(cult, "parse_badge_cost_strings", None)
    if not callable(parser):
        return None
    try:
        items = parser(raw)
    except Exception as exc:
        return f"元魂觉醒预检解析失败（消耗 {raw!r}）：{type(exc).__name__}: {exc}"
    shortages = []
    for mtype, mid, need in items or []:
        need_i = int(need or 0)
        if need_i <= 0:
            continue
        bal = _material_balance(balances, mtype, mid)
        if bal is not None and bal < need_i:
            shortages.append(
                f"元魂觉醒材料 {int(mtype)}:{int(mid)} 不足：需要 {need_i}，当前 {bal}")
    return "；".join(shortages) or None


def _badge_upgrade_preflight_reason(slot_data: dict | None, balances: dict | None,
                                     cult) -> str | None:
    """按扫描到的元魂下一级升级消耗串预检库存。"""
    if not isinstance(slot_data, dict):
        return None
    raw = str(slot_data.get("nextUpgradeMaterial") or "")
    if not raw:
        return None
    parser = getattr(cult, "parse_badge_cost_strings", None)
    if not callable(parser):
        return None
    try:
        items = parser(raw)
    except Exception as exc:
        return f"元魂升级预检解析失败（消耗 {raw!r}）：{type(exc).__name__}: {exc}"
    shortages = []
    for mtype, mid, need in items or []:
        need_i = int(need or 0)
        if need_i <= 0:
            continue
        bal = _material_balance(balances, mtype, mid)
        if bal is not None and bal < need_i:
            shortages.append(
                f"元魂升级材料 {int(mtype)}:{int(mid)} 不足：需要 {need_i}，当前 {bal}")
    return "；".join(shortages) or None


def _equipment_level_preflight_reason(slot_data: dict | None, balances: dict | None,
                                      cult, client, timeout_ms: int) -> str | None:
    """按装备升星配置与当前经验/余额预检下一级升星是否可执行。"""
    equip = (slot_data or {}).get("equipment") if isinstance(slot_data, dict) else None
    if not isinstance(equip, dict):
        return None
    did = int(equip.get("defineId") or equip.get("id") or 0)
    level = int(equip.get("level") or 0)
    if did <= 0 or level <= 0:
        return None
    reader = getattr(cult, "read_equipment_level_rows", None)
    if not callable(reader):
        return None
    try:
        rows = reader(client, did)
    except Exception as exc:
        return f"装备升星预检读取失败（源兽 {did}）：{type(exc).__name__}: {exc}"
    if not isinstance(rows, list) or not rows:
        return f"装备升星预检读取失败：源兽 {did} 星级配置为空"
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            return f"装备升星预检读取失败：源兽 {did} 星级配置第 {index} 项不是对象"
    try:
        levels = [int(r.get("level") or 0) for r in rows]
    except (TypeError, ValueError) as exc:
        return f"装备升星预检解析失败（源兽 {did}）：{type(exc).__name__}: {exc}"
    if not levels:
        return f"装备升星预检读取失败：源兽 {did} 星级配置为空"
    max_level = max(levels)
    if level >= max_level:
        return f"源兽已满星：{level}/{max_level}"
    next_row = next((r for r in rows if int(r.get("level") or 0) == level + 1), None)
    if next_row is None:
        return f"装备升星预检配置缺失：源兽 {did} 缺少 {level + 1} 星配置"
    if equip.get("curExp") is not None:
        try:
            cur_exp = int(equip.get("curExp") or 0)
            required = int(next_row.get("totalExp") or 0)
        except (TypeError, ValueError) as exc:
            return f"装备升星预检解析失败（源兽 {did} 经验配置）：{type(exc).__name__}: {exc}"
        if cur_exp < required:
            return f"源兽经验未满：{cur_exp}/{required}，跳过升星"
    raw_cost = str(next_row.get("costGoldBeen") or "")
    if not raw_cost:
        return None
    parser = getattr(cult, "parse_proficient_cost_strings", None)
    if not callable(parser):
        return None
    try:
        items = parser(raw_cost)
    except Exception as exc:
        return f"装备升星预检解析失败（消耗 {raw_cost!r}）：{type(exc).__name__}: {exc}"
    shortages = []
    for mtype, mid, need in items or []:
        need_i = int(need or 0)
        if need_i <= 0:
            continue
        bal = _material_balance(balances, mtype, mid)
        if bal is not None and bal < need_i:
            shortages.append(
                f"源兽升星材料 {int(mtype)}:{int(mid)} 不足：需要 {need_i}，当前 {bal}")
    return "；".join(shortages) or None


def _equipment_breakthrough_preflight_reason(slot_data: dict | None, balances: dict | None,
                                             cult, client, timeout_ms: int) -> str | None:
    """按装备静态定义预检突破目标与突破石消耗。"""
    equip = (slot_data or {}).get("equipment") if isinstance(slot_data, dict) else None
    if not isinstance(equip, dict):
        return None
    did = int(equip.get("defineId") or equip.get("id") or 0)
    if did <= 0:
        return None
    reader = getattr(cult, "read_equipment_static_info", None)
    if not callable(reader):
        return None
    try:
        info = reader(client, did, timeout_ms=timeout_ms)
    except Exception as exc:
        return f"装备突破预检读取失败（源兽 {did}）：{type(exc).__name__}: {exc}"
    if not isinstance(info, dict) or not info:
        return f"装备突破预检读取失败：源兽 {did} 突破配置为空"
    if int(info.get("idAfterBreak") or 0) <= 0:
        return f"源兽 {did} 无突破目标"
    stone_cost = int(info.get("breakCostStoneNum") or 0)
    if stone_cost <= 0:
        return None
    bal = _material_balance(balances, 4, 1350)
    if bal is not None and bal < stone_cost:
        return f"装备突破石不足：需要 {stone_cost}，当前 {bal}"
    return None


def _stargod_level_cost(cult, level: int, max_level: int) -> tuple[int, int]:
    costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or POLICY.STARGOD_SLOT_UPGRADE_COST
    if level < 0 or level >= max_level or level >= len(costs):
        return 0, 0
    step = int(costs[level])
    full = sum(int(costs[i]) for i in range(level, min(max_level, len(costs))))
    return step, full


def _apply_balance_delta(balances: dict | None, delta: dict | None) -> None:
    """按动作 delta 扣减同轮内的本地余额快照，避免后续槽位/循环继续按旧余额探测。"""
    if not isinstance(balances, dict) or not isinstance(delta, dict):
        return
    field_by_money = {1: "gold", 2: "diamond", 33: "goldBean"}

    def add_item(mid: int, change: int) -> None:
        items = balances.get("items")
        if isinstance(items, dict) and items.get(str(mid)) is not None:
            items[str(mid)] = max(0, int(items[str(mid)]) + int(change))

    mats = delta.get("materials")
    if isinstance(mats, dict):
        for key, change in mats.items():
            try:
                mtype, mid = (int(x) for x in str(key).split(":", 1))
                val = int(change)
            except (TypeError, ValueError):
                continue
            if mtype == 8:
                field = field_by_money.get(mid)
                if field and balances.get(field) is not None:
                    balances[field] = max(0, int(balances[field]) + val)
            elif mtype == 4:
                add_item(mid, val)
            elif mtype == 24:
                source_items = balances.get("sourceItems")
                if isinstance(source_items, dict) and source_items.get(str(mid)) is not None:
                    source_items[str(mid)] = max(0, int(source_items[str(mid)]) + val)
    if delta.get("starItemBalance") is not None:
        add_item(90, int(delta["starItemBalance"]))
    if delta.get("goldBalance") is not None and balances.get("gold") is not None:
        balances["gold"] = max(0, int(balances["gold"]) + int(delta["goldBalance"]))


def _talent_gold_cost(level) -> int:
    return POLICY.talent_gold_cost(level)


def _stargod_slot_usable(slot: dict) -> bool:
    """只允许培养金色及以上星神（品质 >= STARGOD_MIN_USABLE_QUALITY）。"""
    return isinstance(slot, dict) and int(slot.get("quality") or 0) >= POLICY.STARGOD_MIN_USABLE_QUALITY


def _stargod_step_costs(raw_pet: dict, cult) -> dict[int, tuple[int, int, int]]:
    """返回金色及以上星神槽位 -> (当前等级, 下一级消耗, 升满消耗)，数据不足的槽位不放入。"""
    sg = (raw_pet or {}).get("stargod") or {}
    costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or POLICY.STARGOD_SLOT_UPGRADE_COST
    max_level = int(sg.get("maxLevel") or len(costs) or 8)
    out = {}
    for slot in sg.get("slots") or []:
        if not isinstance(slot, dict) or int(slot.get("state") or 0) != 1:
            continue
        if not _stargod_slot_usable(slot):
            continue
        idx = slot.get("index")
        level = int(slot.get("level") or 0)
        if idx is None or level <= 0 or level >= max_level:
            continue
        step = int(costs[level]) if 0 <= level < len(costs) else 0
        full = sum(int(costs[i]) for i in range(level, min(max_level, len(costs))))
        out[int(idx)] = (level, step, full)
    return out


def _equipment_slot_data(raw_pet: dict, slot: int) -> dict:
    raw_eq = raw_pet.get("equipment") or {}
    slots = raw_eq.get("slots") or []
    if 0 <= int(slot) < len(slots) and isinstance(slots[int(slot)], dict):
        return slots[int(slot)]
    return {}


def _active_equipment_slots(raw_pet: dict) -> list[int]:
    raw_eq = raw_pet.get("equipment") or {}
    out = []
    for idx, slot in enumerate(raw_eq.get("slots") or []):
        if not isinstance(slot, dict):
            continue
        if slot.get("equipment"):
            out.append(idx)
    return out


def _empty_equipment_slots(raw_pet: dict) -> list[int]:
    raw_eq = raw_pet.get("equipment") or {}
    if raw_eq.get("effective") is False:
        return []
    out = []
    for idx, slot in enumerate(raw_eq.get("slots") or []):
        if not isinstance(slot, dict) or slot.get("equipment"):
            continue
        if int(slot.get("slotState") or 0) == 0:
            continue
        out.append(idx)
    return out


PERMANENT_BLOCK_MARKERS = (
    "已满级", "已觉醒", "已满", "满星", "已突破", "已获得", "无觉醒效果",
    "已满阶", "已达上限", "已疲惫", "不能再进行", "不需要",
)
RESOURCE_BLOCK_MARKER = "不足"
CACHEABLE_BLOCK_MARKERS = (RESOURCE_BLOCK_MARKER,) + PERMANENT_BLOCK_MARKERS
TRANSIENT_ERROR_MARKERS = (
    "超时", "timeout", "异常", "回读不一致", "未就绪", "限频", "无响应",
    "找不到", "通信", "timeout",
)


def classify_block_error(errors) -> str | None:
    """把可缓存失败分为 permanent（已满级等状态）与 resource（材料不足）；不可缓存返回 None。

    超时、异常、回读不一致和“星迹未点亮”这类可能随本轮其他培养动作变化的阻断不缓存。
    """
    text = "；".join(str(x) for x in (errors or []) if x)
    if not text:
        return None
    if any(m in text for m in TRANSIENT_ERROR_MARKERS):
        return None
    if "星迹" in text:
        return None
    if RESOURCE_BLOCK_MARKER in text:
        return "resource"
    if any(m in text for m in PERMANENT_BLOCK_MARKERS):
        return "permanent"
    return None


def is_cacheable_block_error(errors) -> bool:
    """判断失败是否为“本次会话内不会自行恢复”的阻断，用于跨轮跳过重复探测。"""
    return classify_block_error(errors) is not None


def stargod_slots_from_snapshot(raw_pet: dict, cult) -> list[int] | None:
    """从培养快照直接取未满级、已解锁且为金色及以上的星神槽，避免重复调用实时槽位接口。

    返回 None 表示快照里没有星神槽数据（需要回退到实时读取）；返回 [] 表示
    没有可培养的金色及以上槽位，不需要再调用升级接口。
    """
    sg = (raw_pet or {}).get("stargod")
    if not isinstance(sg, dict) or not isinstance(sg.get("slots"), list):
        return None
    costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or POLICY.STARGOD_SLOT_UPGRADE_COST
    max_level = len(costs) if costs else 8
    out = []
    for slot in sg.get("slots") or []:
        if not isinstance(slot, dict):
            continue
        if int(slot.get("state") or 0) != 1:
            continue
        if not _stargod_slot_usable(slot):
            continue
        idx = slot.get("index")
        if idx is None:
            continue
        level = int(slot.get("level") or 0)
        if slot.get("defineId") is not None and int(slot.get("defineId") or 0) <= 0:
            continue
        if level <= 0:
            continue
        if slot.get("isMaxLevel") or level >= max_level:
            continue
        out.append(int(idx))
    return sorted(set(out))


def _block_scores(rec: dict) -> dict[str, float]:
    """汇总精灵各执行块的最高优先级分数；星轮三件合并到 starwheel 块。"""
    scores: dict[str, float] = {}
    actions = rec.get("priorityActions") or rec.get("nextActions") or []
    for action in actions:
        if not isinstance(action, dict) or action.get("feasible", True) is False:
            continue
        op = str(action.get("op") or "")
        if op in ("starwheel-breakthrough", "starwheel-twinkle"):
            block = "starwheel"
        else:
            block = op
        score = _action_priority_score(action)
        if block not in scores or score > scores[block]:
            scores[block] = score
    return scores


def _source_parts_in_priority_order(rec: dict) -> list[str]:
    """按源兽动作的加权 priorityScore 排序 star/stage 执行顺序，无 args 时保持兼容顺序。"""
    actions = rec.get("priorityActions") or rec.get("nextActions") or []
    ordered = sorted(
        ((idx, a) for idx, a in enumerate(actions)
         if isinstance(a, dict) and a.get("op") == "source"),
        key=lambda pair: POLICY.action_sort_key(pair[1]) + (pair[0],))
    parts: list[str] = []
    for _, action in ordered:
        args = action.get("args") or []
        part = None
        if isinstance(args, list) and "--source-part" in args:
            idx = args.index("--source-part")
            if idx + 1 < len(args) and args[idx + 1] in ("star", "stage"):
                part = args[idx + 1]
        if part and part not in parts:
            parts.append(part)
    for part in ("star", "stage"):
        if part not in parts:
            parts.append(part)
    return parts


def _arg_value(action: dict, flag: str):
    args = action.get("args") or []
    if isinstance(args, list) and flag in args:
        idx = args.index(flag)
        if idx + 1 < len(args):
            return args[idx + 1]
    return None


def _badge_actions_in_priority_order(rec: dict) -> list[tuple[int, str]]:
    """按加权 priorityScore 排序元魂 (slot, upgrade|activate) 动作；无显式动作时返回空列表走兼容遍历。"""
    actions = rec.get("priorityActions") or rec.get("nextActions") or []
    ordered = sorted(
        ((idx, a) for idx, a in enumerate(actions)
         if isinstance(a, dict) and a.get("op") == "badge"),
        key=lambda pair: POLICY.action_sort_key(pair[1]) + (pair[0],))
    out: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()
    for _, action in ordered:
        slot_raw = _arg_value(action, "--slot")
        badge_action = _arg_value(action, "--badge-action")
        try:
            slot = int(slot_raw)
        except (TypeError, ValueError):
            continue
        if badge_action not in ("upgrade", "activate") or (slot, badge_action) in seen:
            continue
        seen.add((slot, badge_action))
        out.append((slot, badge_action))
    return out


def _slot_action_scores(rec: dict, op: str, action_filter: str | None = None) -> dict[int, float]:
    out: dict[int, float] = {}
    for action in rec.get("priorityActions") or rec.get("nextActions") or []:
        if not isinstance(action, dict) or action.get("op") != op:
            continue
        args = action.get("args") or []
        if action_filter is not None and (not isinstance(args, list) or action_filter not in args):
            continue
        slot_raw = action.get("slot")
        if slot_raw is None:
            slot_raw = _arg_value(action, "--slot")
        try:
            slot = int(slot_raw)
        except (TypeError, ValueError):
            continue
        score = _action_priority_score(action)
        if slot not in out or score > out[slot]:
            out[slot] = score
    return out


def _stargod_slot_scores(rec: dict) -> dict[int, float]:
    out: dict[int, float] = {}
    for action in rec.get("priorityActions") or rec.get("nextActions") or []:
        if not isinstance(action, dict) or action.get("op") != "stargod":
            continue
        if action.get("slot") is None:
            continue
        args = action.get("args") or []
        if any(str(x) == "equip" for x in args):
            continue
        try:
            slot = int(action.get("slot"))
        except (TypeError, ValueError):
            continue
        score = _action_priority_score(action)
        if slot not in out or score > out[slot]:
            out[slot] = score
    return out


def _balance_hash(balances: dict | None) -> str:
    if not isinstance(balances, dict):
        return ""
    raw = json.dumps(balances, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def load_blocked_cache(path: str | None, ttl_hours: float = DEFAULT_BLOCKED_CACHE_TTL_HOURS,
                       now: float | None = None) -> tuple[dict[str, str], dict]:
    """读取仓库外持久阻断缓存，返回 (blocked_cache, meta)。文件缺失/损坏视为空缓存。"""
    if not path:
        return {}, {}
    now = time.time() if now is None else float(now)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh) or {}
    except (OSError, ValueError):
        return {}, {}
    if not isinstance(data, dict):
        return {}, {}
    schema = data.get("schema")
    if schema is not None and schema != "aoqi-cultivate-blocked-cache/2":
        return {}, {}
    entries = data.get("entries")
    if not isinstance(entries, dict):
        return {}, {}
    cache: dict[str, str] = {}
    meta: dict[str, str] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        try:
            saved = float(entry.get("savedAt") or 0.0)
        except (TypeError, ValueError):
            continue
        if saved != saved or saved in (float("inf"), float("-inf")):
            continue
        if ttl_hours > 0 and now - saved > ttl_hours * 3600.0:
            continue
        reason = str(entry.get("reason") or "")
        if not reason:
            continue
        kind = str(entry.get("kind") or "resource")
        if kind not in ("permanent", "resource"):
            kind = "resource"
        cache[str(key)] = reason
        meta[str(key)] = {"savedAt": saved, "balanceHash": str(entry.get("balanceHash") or ""),
                          "kind": kind}
    return cache, meta


def save_blocked_cache(path: str | None, cache: dict[str, str], meta: dict) -> None:
    if not path:
        return
    path = WRITE_UTILS.assert_outside_repo(path, label="阻断缓存路径", repo_root=REPO)
    entries = {}
    for key, reason in (cache or {}).items():
        m = (meta or {}).get(key) or {}
        entries[str(key)] = {
            "reason": str(reason),
            "savedAt": float(m.get("savedAt") or time.time()),
            "balanceHash": str(m.get("balanceHash") or ""),
            "kind": str(m.get("kind") or "resource"),
        }
    write_json_atomic(path, {"schema": "aoqi-cultivate-blocked-cache/2", "entries": entries})


def filter_blocked_cache(cache: dict[str, str], meta: dict, balance_hash: str,
                         ttl_hours: float = DEFAULT_BLOCKED_CACHE_TTL_HOURS,
                         now: float | None = None) -> dict[str, str]:
    """过期阻断项失效；资源阻断在扫描余额指纹变化时失效，永久阻断只受 TTL 约束。"""
    now = time.time() if now is None else float(now)
    out: dict[str, str] = {}
    cache = cache if isinstance(cache, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    for key, reason in cache.items():
        m = meta.get(key)
        if not isinstance(m, dict):
            continue
        try:
            saved = float(m.get("savedAt") or 0.0)
        except (TypeError, ValueError):
            continue
        if saved != saved or saved in (float("inf"), float("-inf")):
            continue
        if ttl_hours > 0 and saved > 0 and now - saved > ttl_hours * 3600.0:
            continue
        if str(m.get("kind") or "resource") != "permanent":
            old_hash = str(m.get("balanceHash") or "")
            if balance_hash and old_hash and old_hash != balance_hash:
                continue
        out[key] = reason
    return out


def _merge_scan_states(prev: dict | None, new: dict) -> dict:
    def load_pets(state: dict | None, label: str) -> list[dict]:
        if state is None:
            return []
        if not isinstance(state, dict):
            raise ValueError(f"{label} 必须是 JSON 对象")
        raw = state.get("pets")
        if raw is None:
            return []
        pets = WRITE_UTILS.require_object_list(raw, label="pets", source=label)
        for index, rec in enumerate(pets):
            pid = rec.get("id")
            if isinstance(pid, bool):
                raise ValueError(f"{label} pets 第 {index} 项 id 非法：{pid!r}")
            try:
                pid_int = int(pid)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{label} pets 第 {index} 项 id 非法：{pid!r}") from exc
            if pid_int <= 0:
                raise ValueError(f"{label} pets 第 {index} 项 id 必须为正整数：{pid!r}")
        return pets

    new_pets = load_pets(new, "new")
    prev_pets = load_pets(prev, "prev")
    if not prev_pets:
        return new
    merged = dict(prev)
    by_id = {}
    for rec in prev_pets:
        by_id[int(rec["id"])] = rec
    for rec in new_pets:
        by_id[int(rec["id"])] = rec
    merged["pets"] = list(by_id.values())
    for key in ("balances", "stargodCatalog", "collectedAt", "errs", "warehouseFailed"):
        if key in new:
            merged[key] = new[key]
    return merged


def _scan_js(scan, eras: list[str], pet_ids: list[int] | None = None) -> str:
    if pet_ids:
        try:
            return scan.build_scan_js(eras, 0, pet_ids)
        except TypeError:
            return scan.build_scan_js(eras, 0)
    return scan.build_scan_js(eras, 0)


def merge_stop_reasons(*groups) -> list[str]:
    out: list[str] = []
    for group in groups:
        for item in (group or []):
            if item and item not in out:
                out.append(str(item))
    return out


def run_auto(client, cult, pareto, state: dict, apply: bool = False,
             settle_seconds: float = 0.8, timeout_ms: int = 20000,
             max_actions: int = 150,
             talent_target: int | None = DEFAULT_TALENT_TARGET,
             max_loops_per_op: int = 20, log: list | None = None,
             blocked_cache: dict[str, str] | None = None,
             pet_ids: list[int] | None = None,
             priority_pet_ids: list[int] | None = None,
             blocked_kinds: dict[str, str] | None = None,
             pet_action_cap: int = 0,
             progress=None, should_stop=None, on_action=None,
             max_attempts: int = 0) -> dict:
    actions_log = log if log is not None else []
    if blocked_cache is None:
        blocked_cache = {}
    talent_target = DEFAULT_TALENT_TARGET if talent_target is None else int(talent_target)
    if talent_target <= 0:
        raise ValueError("talent_target 必须大于 0")
    if pet_action_cap < 0:
        raise ValueError("pet_action_cap 不能小于 0")
    result = pareto.analyze(state)
    if pet_ids:
        wanted = [int(x) for x in pet_ids]
        all_records = result.get("allRecords") or result.get("frontier") or []
        by_pid = {int(r.get("petId") or 0): r for r in all_records if isinstance(r, dict)}
        missing = [pid for pid in wanted if pid not in by_pid]
        if missing:
            raise ValueError(f"指定精灵不在培养分析记录中：{missing}")
        frontier = [by_pid[pid] for pid in wanted]
    else:
        frontier = result.get("priorityFrontier") or result.get("frontier") or []
    if priority_pet_ids:
        prio = {int(x): i for i, x in enumerate(priority_pet_ids)}
        ordered = sorted(enumerate(frontier),
                         key=lambda pair: (prio.get(int(pair[1].get("petId") or 0), len(prio)), pair[0]))
        frontier = [rec for _, rec in ordered]
    raw_pets = {
        int(p.get("id") or 0): p for p in state.get("pets") or []
        if isinstance(p, dict) and int(p.get("id") or 0) > 0
    }
    raw_balances = state.get("balances") if isinstance(state.get("balances"), dict) else {}
    balances = dict(raw_balances)
    if isinstance(raw_balances.get("items"), dict):
        balances["items"] = dict(raw_balances["items"])
    preflight_blocks: list[dict] = []
    preflight_skipped = 0
    pet_caps: dict[int, int] = {}
    active_frontier = sum(
        1 for r in frontier
        if any(isinstance(a, dict) and a.get("feasible", True) is not False
               for a in (r.get("nextActions") or []))
    )
    if pet_action_cap > 0:
        pet_caps = {int(r.get("petId") or 0): pet_action_cap for r in frontier
                    if int(r.get("petId") or 0) > 0}
    elif not pet_ids and active_frontier > 1 and max_actions > 0:
        pet_caps = allocate_action_caps(frontier, max_actions)
        if pet_caps and len(set(pet_caps.values())) == 1:
            pet_action_cap = next(iter(pet_caps.values()))
    stop_reasons: list[str] = []
    action_count = 0
    attempt_count = 0
    attempt_limit = int(max_attempts) if int(max_attempts or 0) > 0 else max(20, int(max_actions or 0) * 3)
    attempt_limit_recorded = False
    skipped_blocked = 0
    skipped_by_op: dict[str, int] = {}
    limit_recorded = False
    pet_start_count = 0
    active_pet_id = 0

    def pet_budget_reached() -> bool:
        cap = pet_action_cap
        if pet_caps and active_pet_id in pet_caps:
            cap = pet_caps[active_pet_id]
        return cap > 0 and action_count - pet_start_count >= cap

    def record_preflight(op: str, pet_id: int, reason: str) -> None:
        nonlocal preflight_skipped
        preflight_skipped += 1
        preflight_blocks.append({"op": op, "petId": pet_id, "reason": reason})

    def do(op, pet_id, fn, cache_key: str | None = None):
        nonlocal action_count, skipped_blocked, attempt_count, attempt_limit_recorded
        if should_stop and should_stop():
            raise CultivationInterrupted()
        if action_count >= max_actions or pet_budget_reached():
            return None
        if attempt_count >= attempt_limit:
            if not attempt_limit_recorded:
                stop_reasons.append(f"达到尝试上限 {attempt_limit}")
                attempt_limit_recorded = True
            return None
        key = cache_key or f"{op}:{pet_id}"
        if key in blocked_cache:
            skipped_blocked += 1
            skipped_by_op[op] = skipped_by_op.get(op, 0) + 1
            return {"op": op, "petId": pet_id, "ok": False, "applied": False,
                    "skipped": True, "reason": blocked_cache[key]}
        attempt_count += 1
        try:
            res = fn()
        except Exception as exc:  # 保持循环可继续，记录异常
            entry = {"op": op, "petId": pet_id, "ok": False, "applied": False,
                     "errors": [f"异常：{exc}"]}
            actions_log.append(entry)
            if progress:
                progress(entry)
            if on_action:
                on_action()
            return entry
        entry = compact_result(op, pet_id, res)
        actions_log.append(entry)
        if entry["applied"]:
            action_count += 1
            _apply_balance_delta(balances, entry.get("delta"))
        elif is_cacheable_block_error(entry.get("errors")):
            blocked_cache[key] = str((entry.get("errors") or [""])[0])[:200]
            if blocked_kinds is not None:
                kind = classify_block_error(entry.get("errors"))
                if kind:
                    blocked_kinds[key] = kind
        if progress:
            progress(entry)
        if on_action:
            on_action()
        return entry

    def reached_limit() -> bool:
        nonlocal limit_recorded, attempt_limit_recorded
        if action_count >= max_actions:
            if not limit_recorded:
                stop_reasons.append(f"达到动作上限 {max_actions}")
                limit_recorded = True
            return True
        if attempt_count >= attempt_limit:
            if not attempt_limit_recorded:
                stop_reasons.append(f"达到尝试上限 {attempt_limit}")
                attempt_limit_recorded = True
            return True
        return False

    interrupted = False
    try:
      for rec in frontier:
        if reached_limit():
            break
        if should_stop and should_stop():
            raise CultivationInterrupted()
        pet_start_count = action_count
        pid = int(rec["petId"])
        active_pet_id = pid
        raw_pet = raw_pets.get(pid) or {}
        ops = [a.get("op") for a in rec.get("nextActions") or []
               if isinstance(a, dict) and a.get("feasible", True) is not False]
        details = rec.get("details") or {}
        raw_ast = raw_pet.get("astrolabe") or {}
        can_try_breakthrough = (
            "starwheel-breakthrough" in ops
            or (bool(raw_ast.get("canBreakthrough")) and not bool(raw_ast.get("breakthrough")))
        )
        twinkle_max = int(raw_ast.get("maxTwinkleCounts") or 0)
        twinkle_done = twinkle_max > 0 and int(raw_ast.get("twinkledCount") or 0) >= twinkle_max
        sg_targets = details.get("stargodEquipTargets")
        if not isinstance(sg_targets, list):
            legacy = details.get("stargodEquipTarget")
            sg_targets = [legacy] if isinstance(legacy, dict) else []
        eq_targets = details.get("equipmentEquipTargets")
        if not isinstance(eq_targets, list):
            legacy_eq = details.get("equipmentEquipTarget")
            eq_targets = [legacy_eq] if isinstance(legacy_eq, dict) else []
        raw_prof = raw_pet.get("proficient") or {}
        prof_id = int(raw_prof.get("id") or 0)
        prof_max = int(raw_prof.get("maxPower") or 0)
        if prof_max <= 0:
            prof_max = int(((raw_pet.get("powerBreakdown") or {}).get("maxProficientPower")) or 0)
        block_scores = _block_scores(rec)
        scheduled = []
        if "levelup" in ops:
            scheduled.append("levelup")
        if "stargod" in ops or sg_targets:
            scheduled.append("stargod")
        if ("starwheel" in ops or can_try_breakthrough or "starwheel-twinkle" in ops
                or (int(raw_ast.get("chainCount") or 0) > 0 and not twinkle_done)):
            scheduled.append("starwheel")
        if "source" in ops:
            scheduled.append("source")
        if "badge" in ops:
            scheduled.append("badge")
        if "proficient" in ops or prof_id > 0 or prof_max > 0:
            scheduled.append("proficient")
        if "equipment" in ops or eq_targets or _active_equipment_slots(raw_pet):
            scheduled.append("equipment")
        scheduled.sort(key=lambda k: (-float(block_scores.get(k, 0.0) or 0.0),
                                      BLOCK_BASE_ORDER.index(k)))
        if "talent" in ops:
            scheduled.append("talent")
        for block in scheduled:
            if reached_limit():
                break
            if block == "levelup":
                done = False
                for mode in ("max", "ten", "one"):
                    for _ in range(max_loops_per_op):
                        e = do("levelup", pid, lambda m=mode: cult.run_task(
                            client, pid, m, apply=apply, settle_seconds=settle_seconds,
                            timeout_ms=timeout_ms, auto_convert_exp=True),
                            cache_key=f"levelup:{pid}:{mode}")
                        if e is None:
                            done = True; break
                        if e.get("skipped"):
                            if mode == "max":
                                done = True
                            break
                        if not e.get("applied"):
                            err_txt = "；".join(str(x) for x in (e.get("errors") or []))
                            if ("经验" in err_txt and "不足" in err_txt) or "已满级" in err_txt:
                                done = True
                            break
                        if mode == "max":
                            done = True; break
                    if done:
                        break
                if reached_limit():
                    break
            if block == "stargod":
                if hasattr(cult, "run_stargod_wear_task"):
                    for sg_target in sg_targets:
                        if not isinstance(sg_target, dict):
                            continue
                        did = int(sg_target.get("defineId") or 0)
                        slot_raw = sg_target.get("slot")
                        if did <= 0 or slot_raw is None or int(slot_raw) < 0:
                            continue
                        eq_slot = int(slot_raw)
                        e = do("stargod-equip", pid, lambda s=eq_slot, d=did: cult.run_stargod_wear_task(
                            client, pid, s, "equip", d, apply=apply,
                            settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"stargod-equip:{pid}:{eq_slot}:{did}")
                        if e is None:
                            break
                        if apply and e.get("applied"):
                            sg = raw_pet.get("stargod")
                            if not isinstance(sg, dict):
                                sg = {}
                                raw_pet["stargod"] = sg
                            slots_arr = sg.get("slots")
                            if not isinstance(slots_arr, list):
                                slots_arr = []
                                sg["slots"] = slots_arr
                            slot_obj = next((x for x in slots_arr if isinstance(x, dict)
                                             and int(x.get("index") or 0) == eq_slot), None)
                            if slot_obj is None:
                                slot_obj = {"index": eq_slot}
                                slots_arr.append(slot_obj)
                            slot_obj.update({"state": 1, "defineId": did, "level": 1,
                                             "quality": sg_target.get("quality"), "isMaxLevel": False})
                        if reached_limit():
                            break
                slots = stargod_slots_from_snapshot(raw_pet, cult)
                if slots is None:
                    try:
                        live_slots = cult.read_stargod_slots_live(client, pid, timeout_ms=timeout_ms)
                    except Exception as exc:
                        live_slots = []
                        record_preflight("stargod", pid,
                                         f"星神实时槽位读取失败：{type(exc).__name__}: {exc}")
                    if not isinstance(live_slots, list):
                        record_preflight("stargod", pid,
                                         f"星神实时槽位返回格式非法：{type(live_slots).__name__}")
                        live_slots = []
                    slots = sorted({int(s.get("index") or 0) for s in live_slots
                                    if isinstance(s, dict) and int(s.get("state") or 0) == 1
                                    and _stargod_slot_usable(s)})
                slot_costs = _stargod_step_costs(raw_pet, cult)
                slot_scores = _stargod_slot_scores(rec)
                ordered_slots = sorted(slots, key=lambda s: (-float(slot_scores.get(int(s), 0.0) or 0.0), int(s)))
                sg_meta = raw_pet.get("stargod") if isinstance(raw_pet.get("stargod"), dict) else {}
                default_costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or POLICY.STARGOD_SLOT_UPGRADE_COST
                max_level = int(sg_meta.get("maxLevel") or 0) or len(default_costs)
                for slot in ordered_slots:
                    level, step_cost, full_cost = slot_costs.get(slot, (0, 0, 0))
                    star_balance = _balance_value(balances, "", item_id=90)
                    if star_balance is not None and step_cost > 0 and star_balance < step_cost:
                        record_preflight("stargod", pid,
                                         f"微灵星元不足：槽 {slot} 升下一级需要 {step_cost}，当前 {star_balance}")
                        continue
                    if star_balance is None or full_cost <= star_balance:
                        e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                            client, pid, s, "max", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"stargod:{pid}:{slot}:max")
                        if e is None:
                            break
                        if e.get("applied"):
                            continue
                    for _ in range(max_loops_per_op):
                        star_balance = _balance_value(balances, "", item_id=90)
                        if star_balance is not None and step_cost > 0 and star_balance < step_cost:
                            record_preflight("stargod", pid,
                                             f"微灵星元不足：槽 {slot} 升下一级需要 {step_cost}，当前 {star_balance}")
                            break
                        e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                            client, pid, s, "step", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"stargod:{pid}:{slot}:step")
                        if e is None or not e.get("applied"):
                            break
                        raw_gain = (e.get("delta") or {}).get("slotLevel")
                        try:
                            gained = int(raw_gain) if raw_gain is not None else 0
                        except (TypeError, ValueError):
                            gained = 0
                        if gained <= 0:
                            gained = 1
                        level += gained
                        if isinstance(sg_meta, dict):
                            for slot_obj in sg_meta.get("slots") or []:
                                if isinstance(slot_obj, dict) and int(slot_obj.get("index") or 0) == int(slot):
                                    slot_obj["level"] = level
                        if level >= max_level:
                            step_cost = full_cost = 0
                            break
                        step_cost, full_cost = _stargod_level_cost(cult, level, max_level)
                        if step_cost <= 0:
                            break
            if block == "starwheel":
                starwheel_changed = False
                after_senior = None
                after_max_twinkle = None

                def _sw_preflight_reason() -> str | None:
                    gold_now = _balance_value(balances, "goldBean")
                    if gold_now is not None and gold_now <= 0:
                        return f"金豆不足：当前 {gold_now}"
                    exact = _starwheel_preflight_reason(
                        raw_ast, balances, cult, client, timeout_ms)
                    if exact:
                        return exact
                    b76 = _balance_value(balances, "", item_id=2076)
                    b78 = _balance_value(balances, "", item_id=2078)
                    if b76 is not None and b78 is not None and b76 <= 0 and b78 <= 0:
                        return f"聚星石与聚星精华均为 0（2076={b76}，2078={b78}）"
                    return None

                sw_preflight = None
                if "starwheel" in ops:
                    sw_preflight = _sw_preflight_reason()
                    if sw_preflight:
                        record_preflight("starwheel", pid, sw_preflight)
                sw_ready = "starwheel" in ops and not sw_preflight
                if sw_ready or can_try_breakthrough:
                    if sw_ready:
                        for _ in range(max_loops_per_op):
                            sw_reason = _sw_preflight_reason()
                            if sw_reason:
                                record_preflight("starwheel", pid, sw_reason)
                                break
                            e = do("starwheel", pid, lambda: cult.run_starwheel_task(
                                client, pid, None, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                cache_key=f"starwheel:{pid}")
                            if e is None:
                                break
                            if e.get("applied"):
                                starwheel_changed = True
                                delta_lit = int((e.get("delta") or {}).get("lightedCount") or 0)
                                if delta_lit:
                                    raw_ast = dict(raw_ast)
                                    raw_ast["lightedCount"] = int(raw_ast.get("lightedCount") or 0) + delta_lit
                                    _mark_next_starwheel_slot_lighted(raw_ast)
                                    raw_pet["astrolabe"] = raw_ast
                                if isinstance(e.get("afterSenior"), list):
                                    after_senior = e["afterSenior"]
                                    after_max_twinkle = e.get("afterMaxTwinkleCounts")
                            if not e.get("applied"):
                                break
                    if can_try_breakthrough:
                        slot_count = raw_ast.get("slotCount")
                        lit_count = raw_ast.get("lightedCount")
                        unlit = None
                        if slot_count is not None and lit_count is not None:
                            unlit = int(slot_count) - int(lit_count)
                        stone_balance = _balance_value(balances, "", item_id=3194)
                        if unlit is not None and unlit > 0:
                            record_preflight("starwheel-breakthrough", pid,
                                             f"星迹未全部点亮：{lit_count}/{slot_count}")
                        elif stone_balance is not None and stone_balance <= 0:
                            record_preflight("starwheel-breakthrough", pid,
                                             f"星轮突破石不足：当前 {stone_balance}")
                        else:
                            e = do("starwheel-breakthrough", pid, lambda: cult.run_starwheel_breakthrough_task(
                                client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                cache_key=f"starwheel-breakthrough:{pid}")
                    if reached_limit():
                        break
                # 星轮闪耀：每次读取实时星轮结构，补足可闪耀的资深星迹，保留原有已闪耀链。
                twinkle_max = int(raw_ast.get("maxTwinkleCounts") or 0)
                twinkle_done = twinkle_max > 0 and int(raw_ast.get("twinkledCount") or 0) >= twinkle_max
                if "starwheel" in ops or (int(raw_ast.get("chainCount") or 0) > 0 and not twinkle_done):
                    effective_ast = raw_ast
                    if starwheel_changed and after_senior is not None:
                        effective_ast = dict(raw_ast)
                        effective_ast["senior"] = after_senior
                        if after_max_twinkle is not None:
                            effective_ast["maxTwinkleCounts"] = after_max_twinkle
                    if not starwheel_changed or after_senior is not None:
                        snap_meta = snapshot_twinkle_meta(effective_ast)
                    else:
                        snap_meta = None
                    if snap_meta is not None:
                        chains = choose_twinkle_chains(snap_meta)
                    else:
                        try:
                            live_pet = cult.read_pet(client, pid, timeout_ms=timeout_ms)
                            chains = choose_twinkle_chains(
                                cult.starwheel_twinkle_meta(live_pet or {}))
                        except Exception as exc:
                            actions_log.append({"op": "starwheel-twinkle", "petId": pid, "ok": False,
                                                "applied": False, "errors": [f"异常：{exc}"]})
                            chains = None
                    if chains:
                        chains_raw = ",".join(str(x) for x in chains)
                        do("starwheel-twinkle", pid, lambda raw=chains_raw: cult.run_starwheel_twinkle_task(
                            client, pid, raw, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                        if reached_limit():
                            break

            if block == "source":
                raw_source = raw_pet.get("sourceBeast") or {}
                source_slots = raw_source.get("slots") if isinstance(raw_source, dict) else []
                source_slot = (source_slots[0]
                               if isinstance(source_slots, list) and source_slots
                               and isinstance(source_slots[0], dict) else {})
                for part in _source_parts_in_priority_order(rec):
                    source_reason = _source_preflight_reason(source_slot, part, balances, cult)
                    if source_reason:
                        record_preflight("source", pid, source_reason)
                        continue
                    # 先尝试一次升满；不足时退回逐级升级
                    e = do("source", pid, lambda p=part: cult.run_source_task(
                        client, pid, p, "max", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"source:{pid}:{part}:max")
                    if e is not None and e.get("applied"):
                        continue
                    for _ in range(max_loops_per_op):
                        e = do("source", pid, lambda p=part: cult.run_source_task(
                            client, pid, p, "step", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"source:{pid}:{part}:step")
                        if e is None or not e.get("applied"):
                            break
                    if reached_limit():
                        break
                if reached_limit():
                    break
            if block == "badge":
                yuanhun = raw_pet.get("yuanhun") or {}
                yslots = yuanhun.get("slots") or []
                badge_slot_count = int(yuanhun.get("slotLength") or len(yslots) or 2)

                def _badge_upgrade(slot: int) -> None:
                    slot_data = yslots[slot] if slot < len(yslots) and isinstance(yslots[slot], dict) else {}
                    job_level = int(slot_data.get("jobLevel") or 0)
                    job_max = int(slot_data.get("jobMaxLevel") or 0)
                    if job_max <= 0 or job_level < job_max:
                        upgrade_reason = _badge_upgrade_preflight_reason(slot_data, balances, cult)
                        if upgrade_reason:
                            record_preflight("badge", pid, upgrade_reason)
                        else:
                            badge_mat = _balance_value(balances, "", item_id=1384)
                            badge_gold = _balance_value(balances, "gold")
                            if (badge_mat is not None and badge_mat <= 0) or (badge_gold is not None and badge_gold <= 0):
                                record_preflight("badge", pid,
                                                 f"元魂升级材料不足：经验元魂 {badge_mat}，金币 {badge_gold}")
                            else:
                                for _ in range(max_loops_per_op):
                                    e = do("badge", pid, lambda s=slot: cult.run_badge_task(
                                        client, pid, s, "upgrade", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                        cache_key=f"badge:{pid}:{slot}")
                                    if e is None or not e.get("applied"):
                                        break

                def _badge_activate(slot: int) -> None:
                    slot_data = yslots[slot] if slot < len(yslots) and isinstance(yslots[slot], dict) else {}
                    excl_id = slot_data.get("exclusiveId")
                    excl_active = bool(slot_data.get("isActivateExclusive"))
                    if (excl_id is None or int(excl_id or 0) > 0) and not excl_active:
                        badge_reason = _badge_activate_preflight_reason(slot_data, balances, cult)
                        if badge_reason:
                            record_preflight("badge-activate", pid, badge_reason)
                        else:
                            do("badge-activate", pid, lambda s=slot: cult.run_badge_task(
                                client, pid, s, "activate", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                cache_key=f"badge-activate:{pid}:{slot}")

                ordered_badge = _badge_actions_in_priority_order(rec)
                if ordered_badge:
                    for slot, badge_action in ordered_badge:
                        if reached_limit():
                            break
                        if badge_action == "upgrade":
                            _badge_upgrade(slot)
                        else:
                            _badge_activate(slot)
                else:
                    for slot in range(max(1, badge_slot_count)):
                        slot_data = yslots[slot] if slot < len(yslots) and isinstance(yslots[slot], dict) else {}
                        job_level = int(slot_data.get("jobLevel") or 0)
                        job_max = int(slot_data.get("jobMaxLevel") or 0)
                        if job_max <= 0 or job_level < job_max:
                            _badge_upgrade(slot)
                        if reached_limit():
                            break
                        _badge_activate(slot)
                if reached_limit():
                    break
            if block == "proficient":
                if prof_id <= 0:
                    try:
                        race_id = int(raw_pet.get("raceId") or rec.get("raceId") or 0)
                        candidates = cult.read_proficient_candidates(
                            client, race_id, timeout_ms=timeout_ms)
                        chosen = choose_proficient_id(candidates)
                    except Exception as exc:
                        actions_log.append({"op": "proficient-select", "petId": pid, "ok": False,
                                            "applied": False, "errors": [f"异常：{exc}"]})
                        chosen = 0
                    if chosen > 0:
                        e = do("proficient-select", pid, lambda cid=chosen: cult.run_proficient_task(
                            client, pid, "select", "normal", cid, False, apply=apply,
                            settle_seconds=settle_seconds, timeout_ms=timeout_ms))
                        if e is not None and e.get("applied"):
                            prof_id = chosen
                        if reached_limit():
                            break
                if prof_id > 0:
                    for _ in range(max_loops_per_op):
                        prof_mat = _balance_value(balances, "", item_id=1098)
                        prof_gold = _balance_value(balances, "gold")
                        if ((prof_mat is not None and prof_mat <= 0)
                                or (prof_gold is not None and prof_gold <= 0)):
                            record_preflight("proficient", pid,
                                             f"专精升级材料不足：潜能果 {prof_mat}，金币 {prof_gold}")
                            break
                        e = do("proficient-upgrade", pid, lambda: cult.run_proficient_task(
                            client, pid, "upgrade", "normal", None, False, apply=apply,
                            settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"proficient-upgrade:{pid}")
                        if e is None or not e.get("applied"):
                            break
                    if reached_limit():
                        break
            if block == "equipment":
                eq_info = raw_pet.get("equipment") or {}
                candidates = _compatible_equipment_candidates(eq_info)
                local_targets = [t for t in eq_targets if isinstance(t, dict)]
                if not local_targets:
                    local_targets = _equipment_targets_from_snapshot(raw_pet)
                for target in local_targets:
                    slot_idx = int(target.get("slot") if target.get("slot") is not None else -1)
                    equip_define_id = int(target.get("defineId") or 0)
                    equip_level = int(target.get("level") or target.get("maxLevel") or 0)
                    if slot_idx < 0 or equip_define_id <= 0 or equip_level <= 0:
                        continue
                    e = do("equipment-equip", pid, lambda s=slot_idx, d=equip_define_id, lv=equip_level: cult.run_equipment_task(
                        client, pid, s, "equip", d, lv, apply=apply,
                        settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"equipment-equip:{pid}:{slot_idx}:{equip_define_id}:{equip_level}")
                    if e is None:
                        break
                    if apply and e.get("applied"):
                        eq_now = raw_pet.get("equipment")
                        if not isinstance(eq_now, dict):
                            eq_now = {}
                            raw_pet["equipment"] = eq_now
                        slot_list = eq_now.get("slots")
                        if not isinstance(slot_list, list):
                            slot_list = []
                            eq_now["slots"] = slot_list
                        while len(slot_list) <= slot_idx:
                            slot_list.append({"slotState": 1, "equipment": None})
                        if isinstance(slot_list[slot_idx], dict):
                            slot_list[slot_idx]["equipment"] = {
                                "id": equip_define_id, "name": target.get("name") or "",
                                "level": equip_level}
                    if reached_limit():
                        break
                eq_slot_scores = _slot_action_scores(rec, "equipment", "--equipment-action")
                active_eq_slots = _active_equipment_slots(raw_pet)
                ordered_eq_slots = sorted(
                    active_eq_slots,
                    key=lambda s: (-float(eq_slot_scores.get(int(s), 0.0) or 0.0), int(s)))
                for slot in ordered_eq_slots:
                    for _ in range(max_loops_per_op):
                        slot_data = _equipment_slot_data(raw_pet, slot)
                        level_reason = _equipment_level_preflight_reason(
                            slot_data, balances, cult, client, timeout_ms)
                        if level_reason:
                            record_preflight("equipment-levelup", pid, level_reason)
                            break
                        gold_bean_eq = _balance_value(balances, "goldBean")
                        if gold_bean_eq is not None and gold_bean_eq <= 0:
                            record_preflight("equipment-levelup", pid,
                                             f"金豆不足：当前 {gold_bean_eq}")
                            break
                        e = do("equipment-levelup", pid, lambda s=slot: cult.run_equipment_task(
                            client, pid, s, "levelup", None, None, apply=apply,
                            settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"equipment-levelup:{pid}:{slot}")
                        if e is None or not e.get("applied"):
                            break
                    if reached_limit():
                        break
                    slot_data = _equipment_slot_data(raw_pet, slot)
                    break_reason = _equipment_breakthrough_preflight_reason(
                        slot_data, balances, cult, client, timeout_ms)
                    if break_reason:
                        record_preflight("equipment-breakthrough", pid, break_reason)
                    else:
                        stone_eq = _balance_value(balances, "", item_id=1350)
                        if stone_eq is not None and stone_eq <= 0:
                            record_preflight("equipment-breakthrough", pid,
                                             f"装备突破石不足：当前 {stone_eq}")
                        else:
                            do("equipment-breakthrough", pid, lambda s=slot: cult.run_equipment_task(
                                client, pid, s, "breakthrough", None, None, apply=apply,
                                settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                cache_key=f"equipment-breakthrough:{pid}:{slot}")
                    if reached_limit():
                        break
            if block == "talent":
                # 金币天赋为随机重随；放在确定性培养之后，且只在前一次培养严格提升天赋战力时继续，
                # 回退或持平立即停止并把原因写入跨轮阻断缓存，避免连续消耗金币。
                if "talent" in ops:
                    breakdown = raw_pet.get("powerBreakdown") or {}
                    cur_power = int(breakdown.get("giftPower") or raw_pet.get("curGiftPower") or 0)
                    max_power = int(breakdown.get("maxGiftPower") or raw_pet.get("maxGiftPower") or 0)
                    talent_info = raw_pet.get("talent") or {}
                    gold = _balance_value(balances, "gold")
                    gold_cost = _talent_gold_cost(talent_info.get("level"))
                    if gold is not None and gold < gold_cost:
                        record_preflight("talent", pid,
                                         f"金币不足：天赋培养需要 {gold_cost}，当前 {gold}")
                    elif bool(talent_info.get("isGiftPerfect")) or bool(talent_info.get("isGiftMaxMatch")):
                        label = "已极品" if talent_info.get("isGiftPerfect") else "已完美匹配"
                        reason = f"精灵 {pid} 天赋{label}，跳过金币随机培养"
                        if reason not in stop_reasons:
                            stop_reasons.append(reason)
                    elif cur_power >= talent_target:
                        reason = f"精灵 {pid} 天赋值已达到目标 {talent_target}（当前 {cur_power}），停止金币培养"
                        if reason not in stop_reasons:
                            stop_reasons.append(reason)
                    elif max_power and talent_target > max_power:
                        reason = f"精灵 {pid} 天赋目标 {talent_target} 超过上限 {max_power}，跳过金币培养"
                        if reason not in stop_reasons:
                            stop_reasons.append(reason)
                    else:
                        while not reached_limit():
                            gold = _balance_value(balances, "gold")
                            if gold is not None and gold < gold_cost:
                                record_preflight("talent", pid,
                                                 f"金币不足：天赋培养需要 {gold_cost}，当前 {gold}")
                                break
                            before_power = cur_power
                            e = do("talent", pid, lambda: cult.run_talent_task(
                                client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                                cache_key=f"talent:{pid}")
                            if e is None or not e.get("applied"):
                                break
                            new_cost = int((e.get("planSummary") or {}).get("goldCost") or 0)
                            if new_cost > 0:
                                gold_cost = new_cost
                            after_power = e.get("afterTalentPower")
                            if after_power is None:
                                break
                            cur_power = int(after_power)
                            if cur_power >= talent_target:
                                reason = f"精灵 {pid} 天赋值已达到目标 {talent_target}（当前 {cur_power}），停止金币培养"
                                if reason not in stop_reasons:
                                    stop_reasons.append(reason)
                                break
                            if cur_power <= before_power:
                                change = "回退" if cur_power < before_power else "未提升"
                                reason = (f"精灵 {pid} 金币天赋战力{change}（{before_power}→{cur_power}），"
                                          "停止继续随机重随")
                                if reason not in stop_reasons:
                                    stop_reasons.append(reason)
                                blocked_cache[f"talent:{pid}"] = reason[:200]
                                break
            if reached_limit():
                break
    except CultivationInterrupted:
        interrupted = True
        stop_reasons.append("收到终止信号，已保存已完成动作的结果")

    return {
        "ok": True,
        "interrupted": interrupted,
        "applied": bool(apply),
        "frontierCount": len(frontier),
        "frontierPetIds": [int(r["petId"]) for r in frontier],
        "actionCount": action_count,
        "attemptCount": attempt_count,
        "maxAttempts": attempt_limit,
        "skippedBlocked": skipped_blocked,
        "preflightSkipped": preflight_skipped,
        "preflightBlocks": preflight_blocks,
        "skippedByOp": skipped_by_op,
        "blockedCacheSize": len(blocked_cache),
        "talentTarget": talent_target,
        "petActionCap": pet_action_cap,
        "petActionCaps": pet_caps,
        "actions": actions_log,
        "stopReasons": stop_reasons,
    }


def run_rounds(client, cult, pareto, scan, eras: list[str], *, apply: bool = False,
               settle_seconds: float = 0.8, timeout_ms: int = 20000,
               max_actions: int = 20, talent_target: int | None = DEFAULT_TALENT_TARGET,
               max_loops_per_op: int = 20, max_scan_age_minutes: float = 5.0,
               max_rounds: int = 1, pet_ids: list[int] | None = None,
               pet_action_cap: int = 0, max_attempts: int = 0,
               blocked_cache_path: str | None = None,
               blocked_cache_ttl_hours: float = DEFAULT_BLOCKED_CACHE_TTL_HOURS,
               progress=None, checkpoint=None, should_stop=None) -> dict:
    """复用同一登录会话连续执行多轮“实时扫描 → 帕累托前沿 → 培养”。

    max_rounds=1 保持单轮行为；max_rounds=0 表示直到某轮没有实际写入（材料耗尽/
    培养完毕/全部被阻断）或达到动作上限，最多 20 轮。轮间共享 blocked_cache，
    同一会话内重复遇到的材料不足/已满级等阻断不再重复调用接口探测；可选持久化到
    仓库外 JSON，余额指纹变化或超过 TTL 时失效。第二轮起只按上一轮实际写入的
    pet_ids 局部重扫，余额与星神目录仍实时刷新后合并回上一轮状态。
    """
    if max_rounds < 0:
        raise ValueError("max_rounds 不能小于 0")
    if max_actions <= 0:
        raise ValueError("max_actions 必须大于 0")
    if pet_action_cap < 0:
        raise ValueError("pet_action_cap 不能小于 0")
    if max_attempts < 0:
        raise ValueError("max_attempts 不能小于 0")
    talent_target = DEFAULT_TALENT_TARGET if talent_target is None else int(talent_target)
    if talent_target <= 0:
        raise ValueError("talent_target 必须大于 0")
    hard_round_cap = max_rounds if max_rounds > 0 else 20
    overall_attempt_limit = max_attempts if max_attempts > 0 else max(20, max_actions * 3)
    blocked_cache, blocked_meta = load_blocked_cache(
        blocked_cache_path, ttl_hours=blocked_cache_ttl_hours)
    combined_actions: list = []
    round_summaries: list[dict] = []
    stop_reasons: list[str] = []
    total_actions = 0
    total_skipped = 0
    total_attempts = 0
    total_preflight_skipped = 0
    preflight_blocks: list[dict] = []
    last_res: dict = {}
    collected_at = ""
    interrupted = False
    state: dict | None = None
    acted_pids: list[int] = []

    def make_result(rounds: list[dict], actions: list, reasons: list[str], *, partial: bool = False) -> dict:
        return {
            "ok": True,
            "interrupted": bool(interrupted),
            "partial": bool(partial),
            "applied": bool(apply),
            "collectedAt": collected_at,
            "frontierCount": last_res.get("frontierCount", 0),
            "frontierPetIds": last_res.get("frontierPetIds") or [],
            "actionCount": total_actions + sum(1 for a in actions[len(combined_actions):] if a.get("applied"))
            if partial else total_actions,
            "attemptCount": total_attempts,
            "maxAttempts": overall_attempt_limit,
            "skippedBlocked": total_skipped,
            "preflightSkipped": total_preflight_skipped,
            "preflightBlocks": preflight_blocks,
            "blockedCacheSize": len(blocked_cache),
            "talentTarget": talent_target,
            "petActionCap": last_res.get("petActionCap", 0),
            "roundCount": len(rounds),
            "rounds": rounds,
            "actions": actions,
            "stopReasons": reasons,
        }

    for round_index in range(1, hard_round_cap + 1):
        if should_stop and should_stop():
            interrupted = True
            stop_reasons = merge_stop_reasons(stop_reasons, ["收到终止信号，已保存已完成动作的结果"])
            break
        remaining = max_actions - total_actions
        if remaining <= 0:
            stop_reasons = merge_stop_reasons(stop_reasons, [f"达到动作上限 {max_actions}"])
            break
        remaining_attempts = overall_attempt_limit - total_attempts
        if remaining_attempts <= 0:
            stop_reasons = merge_stop_reasons(stop_reasons, [f"达到尝试上限 {overall_attempt_limit}"])
            break
        scan_pids = None
        if state is not None and acted_pids:
            scan_pids = acted_pids
        elif state is None and pet_ids:
            scan_pids = pet_ids
        new_state = client.eval(_scan_js(scan, eras, scan_pids))
        new_state["schema"] = "aoqi-cultivation-state/1"
        new_state["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if state is not None and scan_pids:
            merge_fn = getattr(scan, "merge_scan_state", None) or _merge_scan_states
            state = merge_fn(state, new_state)
            state["collectedAt"] = new_state["collectedAt"]
            partial_rescanned = True
        else:
            state = new_state
            partial_rescanned = False
        collected_at = state["collectedAt"]
        freshness = pareto.state_freshness(state, max_scan_age_minutes)
        if freshness.get("stale"):
            raise RuntimeError(
                f"实时扫描结果时间戳异常（{freshness.get('reason') or '已过期'}），"
                "拒绝使用可能过期的培养状态")
        balance_hash = _balance_hash(state.get("balances"))
        if blocked_meta:
            filtered = filter_blocked_cache(
                blocked_cache, blocked_meta, balance_hash,
                ttl_hours=blocked_cache_ttl_hours)
            for key in list(blocked_meta):
                if key not in filtered:
                    blocked_meta.pop(key, None)
            blocked_cache = filtered
        current_actions: list = []
        keys_before = set(blocked_cache)
        pending_kinds: dict[str, str] = {}

        def _on_action():
            if not checkpoint:
                return
            applied_now = sum(1 for a in current_actions if a.get("applied"))
            current_round = {
                "round": round_index,
                "collectedAt": collected_at,
                "frontierCount": last_res.get("frontierCount", 0),
                "actionCount": applied_now,
                "attemptCount": len(current_actions),
                "partial": True,
            }
            partial = make_result(
                round_summaries + [current_round],
                combined_actions + list(current_actions),
                stop_reasons,
                partial=True,
            )
            try:
                checkpoint(partial)
            except Exception as exc:
                print(f"[进度] 保存检查点失败：{exc}", file=sys.stderr, flush=True)

        res = run_auto(client, cult, pareto, state, apply=apply,
                       settle_seconds=settle_seconds, timeout_ms=timeout_ms,
                       max_actions=remaining, talent_target=talent_target,
                       max_loops_per_op=max_loops_per_op, blocked_cache=blocked_cache,
                       log=current_actions, pet_ids=pet_ids, pet_action_cap=pet_action_cap,
                       priority_pet_ids=acted_pids if partial_rescanned else None,
                       blocked_kinds=pending_kinds,
                       max_attempts=remaining_attempts,
                       progress=progress, should_stop=should_stop,
                       on_action=_on_action if checkpoint else None)
        last_res = res
        round_actions = int(res.get("actionCount") or 0)
        round_skipped = int(res.get("skippedBlocked") or 0)
        round_attempts = int(res.get("attemptCount") or len(current_actions))
        total_actions += round_actions
        total_skipped += round_skipped
        total_attempts += round_attempts
        round_preflight = int(res.get("preflightSkipped") or 0)
        round_blocks = list(res.get("preflightBlocks") or [])
        total_preflight_skipped += round_preflight
        for b in round_blocks:
            if isinstance(b, dict):
                item = dict(b)
                item["round"] = round_index
                preflight_blocks.append(item)
        combined_actions.extend(current_actions)
        acted_pids = sorted({int(a.get("petId") or 0) for a in current_actions
                             if a.get("applied") and int(a.get("petId") or 0) > 0})
        for key in set(blocked_cache) - keys_before:
            blocked_meta[key] = {"savedAt": time.time(), "balanceHash": balance_hash,
                                 "kind": pending_kinds.get(key, "resource")}
        save_blocked_cache(blocked_cache_path, blocked_cache, blocked_meta)
        round_stop_reasons = list(res.get("stopReasons") or [])
        if apply and not res.get("interrupted") and round_actions == 0 and not round_stop_reasons:
            details = []
            if round_preflight:
                details.append(f"预检跳过 {round_preflight}")
            if round_skipped:
                details.append(f"阻断缓存跳过 {round_skipped}")
            if round_attempts:
                details.append(f"尝试 {round_attempts} 次未写入")
            suffix = f"（{'，'.join(details)}）" if details else ""
            round_stop_reasons.append(f"本轮无可执行写入{suffix}")
        round_summaries.append({
            "round": round_index,
            "collectedAt": state["collectedAt"],
            "frontierCount": res.get("frontierCount", 0),
            "actionCount": round_actions,
            "attemptCount": round_attempts,
            "skippedBlocked": round_skipped,
            "skippedByOp": res.get("skippedByOp") or {},
            "preflightSkipped": round_preflight,
            "preflightBlocks": round_blocks,
            "stopReasons": round_stop_reasons,
            "interrupted": bool(res.get("interrupted")),
        })
        stop_reasons = merge_stop_reasons(stop_reasons, round_stop_reasons)
        if res.get("interrupted"):
            interrupted = True
            break
        if not apply:
            break
        if round_actions == 0:
            break
        if total_actions >= max_actions:
            stop_reasons = merge_stop_reasons(stop_reasons, [f"达到动作上限 {max_actions}"])
            break
        if max_rounds > 0 and round_index >= max_rounds:
            break
        if max_rounds == 0 and round_index >= hard_round_cap:
            stop_reasons = merge_stop_reasons(stop_reasons, [f"达到连续轮次硬上限 {hard_round_cap}"])
            break
    return make_result(round_summaries, combined_actions, stop_reasons)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="按帕累托前沿自动培养精灵（默认只读，显式 --apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="用保存的账号凭据另起无头浏览器")
    ap.add_argument("--chromium", help="配合 --headless 指定 Chromium 可执行文件")
    ap.add_argument("--eras", default=DEFAULT_ERAS, help=f"采集时代，逗号分隔（默认 {DEFAULT_ERAS}）")
    ap.add_argument("--apply", action="store_true", help="真正调用写接口；不传则只做只读遍历")
    ap.add_argument("--settle", type=float, default=0.8, help="写入后回读等待秒数")
    ap.add_argument("--timeout-ms", type=int, default=20000, help="单次接口等待超时（毫秒）")
    ap.add_argument("--max-actions", type=int, default=20, help="最多写入动作数（跨轮累计，默认 20，建议短批次）")
    ap.add_argument("--max-attempts", type=int, default=0,
                    help="最多接口尝试次数（含失败探测，跨轮累计；0=按 max-actions*3 自动计算，至少 20）")
    ap.add_argument("--blocked-cache", default=DEFAULT_BLOCKED_CACHE,
                    help="持久阻断缓存路径（仓库外 JSON；传空字符串禁用）")
    ap.add_argument("--blocked-cache-ttl-hours", type=float, default=DEFAULT_BLOCKED_CACHE_TTL_HOURS,
                    help="持久阻断缓存有效小时数（默认 24；扫描余额变化时提前失效）")
    ap.add_argument("--pet-ids", help="只培养指定精灵实例 id，逗号分隔（默认按帕累托前沿顺序）")
    ap.add_argument("--pet-action-cap", type=int, default=0,
                    help="单只精灵单次运行最多成功动作数；0=多精灵前沿按数量自动均分（防饥饿）")
    ap.add_argument("--rounds", type=int, default=1,
                    help="复用同一登录会话连续扫描培养的轮数；1=只跑一轮，0=直到某轮无写入（硬上限 20 轮）")
    ap.add_argument("--talent-target", type=int, default=DEFAULT_TALENT_TARGET,
                    help=f"金币天赋培养目标值（curGiftPower，默认 {DEFAULT_TALENT_TARGET}，达到后立即停止）")
    ap.add_argument("--max-loops-per-op", type=int, default=20, help="单只精灵单项操作最多连续成功次数")
    ap.add_argument("--max-scan-age-minutes", type=float, default=5.0,
                    help="实时扫描结果时间戳超过该分钟数则拒绝继续（默认 5）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果输出路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
        blocked_cache_path = WRITE_UTILS.assert_outside_repo(
            args.blocked_cache, label="--blocked-cache", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    pet_ids = None
    if args.pet_ids:
        try:
            pet_ids = [int(x.strip()) for x in args.pet_ids.replace("，", ",").split(",") if x.strip()]
        except ValueError:
            print("错误：--pet-ids 必须是逗号分隔的整数实例 id", file=sys.stderr)
            return 2
        if not pet_ids:
            print("错误：--pet-ids 不能为空", file=sys.stderr)
            return 2
    cult = load_mod("aoqi_cultivate_auto_cult", "aoqi-cultivate.py")
    pareto = load_mod("aoqi_cultivate_auto_pareto", "aoqi-cultivate-pareto.py")
    scan = load_mod("aoqi_cultivate_auto_scan", "aoqi-cultivation-scan.py")
    api = cult.load_api_module()
    chromium = cult.find_chromium(args.chromium) if args.headless else args.chromium
    cdp = args.cdp or os.environ.get("AOQI_CDP") or cult.DEFAULT_CDP
    client = api.AQLibClient(cdp=cdp, headless=bool(args.headless), chromium=chromium,
                             startup_timeout=60, timeout_ms=args.timeout_ms)
    eras = scan.parse_eras(args.eras)
    if args.rounds < 0:
        print("错误：--rounds 不能小于 0", file=sys.stderr)
        return 2
    if args.talent_target <= 0:
        print("错误：--talent-target 必须大于 0", file=sys.stderr)
        return 2
    if args.pet_action_cap < 0:
        print("错误：--pet-action-cap 不能小于 0", file=sys.stderr)
        return 2
    if args.max_attempts < 0:
        print("错误：--max-attempts 不能小于 0", file=sys.stderr)
        return 2
    if args.blocked_cache_ttl_hours < 0:
        print("错误：--blocked-cache-ttl-hours 不能小于 0", file=sys.stderr)
        return 2

    stop_flag = {"requested": False}
    started = time.monotonic()

    def _handle_signal(signum, _frame):
        if not stop_flag["requested"]:
            print(f"[进度 +{time.monotonic() - started:.1f}s] 收到终止信号 {signum}，当前动作完成后停止并保存部分结果",
                  file=sys.stderr, flush=True)
        stop_flag["requested"] = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_signal)
        except (ValueError, OSError):
            pass

    def _progress(entry: dict):
        op = entry.get("op")
        pid = entry.get("petId")
        if entry.get("applied"):
            status = "写入成功"
        elif entry.get("skipped"):
            status = "缓存跳过"
        elif args.apply and not entry.get("ok"):
            status = "阻断"
        elif not args.apply and entry.get("ok"):
            status = "预览可执行"
        else:
            status = "未写入"
        delta = entry.get("delta")
        extra = f" 变化={json.dumps(delta, ensure_ascii=False)}" if delta else ""
        after = entry.get("afterBattlePower")
        if after:
            extra += f" 战力={after}"
        err = "；".join(str(x) for x in (entry.get("errors") or []))[:160]
        line = f"[进度 +{time.monotonic() - started:.1f}s] {op} 精灵={pid} {status}{extra}"
        if err:
            line += f" | {err}"
        print(line, file=sys.stderr, flush=True)

    checkpoint_counter = {"n": 0}

    def _checkpoint(partial: dict):
        checkpoint_counter["n"] += 1
        data = dict(partial)
        data["checkpoint"] = True
        data["checkpointIndex"] = checkpoint_counter["n"]
        data["elapsedSec"] = round(time.monotonic() - started, 2)
        write_json_atomic(out_path, data)

    try:
        with client:
            res = run_rounds(client, cult, pareto, scan, eras, apply=args.apply,
                             settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                             max_actions=args.max_actions, talent_target=args.talent_target,
                             max_loops_per_op=args.max_loops_per_op,
                             max_scan_age_minutes=args.max_scan_age_minutes,
                             max_rounds=args.rounds, pet_ids=pet_ids,
                             pet_action_cap=args.pet_action_cap,
                             max_attempts=args.max_attempts,
                             blocked_cache_path=blocked_cache_path,
                             blocked_cache_ttl_hours=args.blocked_cache_ttl_hours,
                             progress=_progress, checkpoint=_checkpoint,
                             should_stop=lambda: bool(stop_flag["requested"]))
    except (RuntimeError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    res["checkpoint"] = False
    res["elapsedSec"] = round(time.monotonic() - started, 2)
    res["checkpointsWritten"] = checkpoint_counter["n"]
    write_json_atomic(out_path, res)
    print(json.dumps({"frontierCount": res["frontierCount"], "actionCount": res["actionCount"],
                      "skippedBlocked": res.get("skippedBlocked", 0),
                      "roundCount": res.get("roundCount", 0),
                      "interrupted": bool(res.get("interrupted")),
                      "elapsedSec": res["elapsedSec"], "out": out_path}, ensure_ascii=False))
    return 130 if res.get("interrupted") else 0


if __name__ == "__main__":
    raise SystemExit(main())
