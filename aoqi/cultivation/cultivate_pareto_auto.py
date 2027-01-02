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

# ruff: noqa: F401
import argparse
import hashlib
import json
import os
import signal
import sys
import time

from aoqi.core import write_utils as WRITE_UTILS
from aoqi.cultivation import cultivate as CULTIVATE
from aoqi.cultivation import cultivation_policy as POLICY
from aoqi.cultivation import cultivation_scan as CULTIVATION_SCAN

from . import cultivate_pareto

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.join(REPO, "scripts")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto-auto.json")
DEFAULT_BLOCKED_CACHE = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-blocked-cache.json")
DEFAULT_BLOCKED_CACHE_TTL_HOURS = 24.0
BLOCK_BASE_ORDER = ("levelup", "stargod", "starwheel", "source", "badge", "proficient", "equipment")
DEFAULT_ERAS = "灵初,神运"
DEFAULT_TALENT_TARGET = 900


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
    return WRITE_UTILS.merge_pet_scan_states(prev, new)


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






def run_auto(*args, **kwargs):
    from .cultivate_pareto_auto_run import run_auto as _run_auto
    return _run_auto(*args, **kwargs)


def run_rounds(*args, **kwargs):
    from .cultivate_pareto_auto_run import run_rounds as _run_rounds
    return _run_rounds(*args, **kwargs)


def main(argv=None):
    from .cultivate_pareto_auto_run import main as _main
    return _main(argv)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="按帕累托前沿自动培养精灵（默认只读，显式 --apply 才写入）")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--cdp", help="已登录 H5 浏览器的 CDP 地址（默认复用 127.0.0.1:9333）")
    group.add_argument("--headless", action="store_true", help="复用共享无头登录会话（首次自动启动，不重复登录）")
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



