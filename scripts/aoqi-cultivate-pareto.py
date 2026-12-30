#!/usr/bin/env python3
"""基于账号实际培养状态计算精灵培养的帕累托前沿与下一步预览。

输入是 `scripts/aoqi-cultivation-scan.py` 生成的本地培养状态 JSON。只读账号快照，
不调用写接口、不读取攻略推荐；按以下最大化目标求非支配解集：

1. current_power：精灵当前战力；
2. subsystem_gap：按槽位归一化（多槽子系统取槽位比例平均）并按培养资源权重加权的可培养覆盖缺口（等级、天赋、星神、星轮、源兽神觉星级/阶数、元魂等级与专属、专精、装备）；
3. power_gap：powerBreakdown 中各子系统最大战力减当前战力之和。

先求帕累托前沿，再在前沿内按“当前战力、加权覆盖缺口、原始战力缺口”的字典序推荐；同时列出每只前沿精灵
可由 `aoqi-cultivate.py` 只读预览的下一步动作命令，默认不执行写入。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_policy():
    path = os.path.join(HERE, "aoqi-cultivation-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_policy_for_pareto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


POLICY = _load_policy()


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_cultivate_pareto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto.json")
DEFAULT_EVO_CONFIG = os.path.join(REPO, "docs", "data", "pet-evo-config.json")
DEFAULT_H5_SPIRITS = os.path.join(REPO, "docs", "data", "spirits-h5.json")

ERA_ORDER = ("灵初", "神运", "星迹", "炫彩", "历代")
ERA_RANK = {era: len(ERA_ORDER) - idx for idx, era in enumerate(ERA_ORDER)}

OBJECTIVES = POLICY.OBJECTIVES
OBJECTIVE_KEYS = POLICY.OBJECTIVE_KEYS
RESOURCE_WEIGHTS = POLICY.RESOURCE_WEIGHTS
SUBSYSTEM_RESOURCE_KEYS = POLICY.SUBSYSTEM_RESOURCE_KEYS
SUBSYSTEM_WEIGHTS = POLICY.SUBSYSTEM_WEIGHTS
ACTION_RESOURCE_KEYS = POLICY.ACTION_RESOURCE_KEYS
validate_policy = POLICY.validate_policy
validate_action = POLICY.validate_action
validate_objectives = POLICY.validate_objectives
validate_record = POLICY.validate_record
objective_sort_key = POLICY.objective_sort_key
sort_actions = POLICY.sort_actions
sort_bottlenecks = POLICY.sort_bottlenecks

STARGOD_POWER_BY_QUALITY = POLICY.STARGOD_POWER_BY_QUALITY
STARGOD_UPGRADE_COST = POLICY.STARGOD_SLOT_UPGRADE_COST
TALENT_GOLD_COST_LIST = POLICY.TALENT_GOLD_COST_LIST
STARGOD_MIN_USABLE_QUALITY = POLICY.STARGOD_MIN_USABLE_QUALITY

BREAKDOWN_GAP_FIELDS = (
    ("levelPower", "maxLevelPower"),
    ("giftPower", "maxGiftPower"),
    ("stargodPower", "maxStargodPower"),
    ("proficientPower", "maxProficientPower"),
    ("equipmentPower", "maxEquipmentPower"),
    ("legendaryStonePower", "maxLegendaryStonePower"),
)

def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def parse_era_and_base(name: str) -> tuple[str, str]:
    """从精灵名解析 [时代] 前缀与去时代后的本体名。"""
    text = str(name or "").strip()
    m = re.match(r"^\[([^\]]+)\]\s*(.*)$", text)
    if m:
        return m.group(1), m.group(2) or text
    return "未知", text


def _reachable_stargod_gap(pet: dict) -> int | None:
    """按已解锁星神槽的品质/等级表计算可达升槽缺口；数据不足时返回 None 回退原始缺口。"""
    sg = pet.get("stargod") or {}
    slots = sg.get("slots")
    if not isinstance(slots, list) or not slots:
        return None
    active = [s for s in slots if isinstance(s, dict) and _int(s.get("state")) == 1]
    if not active:
        return 0
    max_level = _int(sg.get("maxLevel")) or 8
    gap = 0
    for slot in active:
        if slot.get("defineId") is not None and _int(slot.get("defineId")) <= 0:
            continue
        quality = _int(slot.get("quality"))
        if quality < STARGOD_MIN_USABLE_QUALITY:
            continue
        level = _int(slot.get("level"))
        table = STARGOD_POWER_BY_QUALITY.get(quality)
        if not table or level <= 0:
            return None
        cur = POLICY.stargod_power(quality, level)
        top = POLICY.stargod_power(quality, max_level)
        gap += max(0, top - cur)
    return gap


def _empty_equipment_slots(pet: dict) -> list[int]:
    eq = pet.get("equipment") or {}
    if eq.get("effective") is False:
        return []
    out = []
    for idx, slot in enumerate(eq.get("slots") or []):
        if not isinstance(slot, dict) or slot.get("equipment"):
            continue
        if _int(slot.get("slotState")) == 0:
            continue
        out.append(idx)
    return out


def _talent_gold_cost(level) -> int:
    return POLICY.talent_gold_cost(level)


def _balance_value(balances: dict | None, key: str, item_id: int | None = None):
    """读取扫描快照余额；缺失返回 None，避免把未知当成 0 误阻断。"""
    if not isinstance(balances, dict):
        return None
    if item_id is not None:
        items = balances.get("items")
        if not isinstance(items, dict):
            return None
        for k in (str(item_id), item_id):
            if k in items:
                return _int(items.get(k))
        return None
    if key not in balances or balances.get(key) is None:
        return None
    return _int(balances.get(key))


def _compatible_equipment_candidates(eq: dict | None) -> list[dict]:
    """空槽可装配候选：只接受可装备类型 0、库存数量大于 0 的候选。"""
    out = []
    for cand in (eq or {}).get("candidates") or []:
        if not isinstance(cand, dict) or _int(cand.get("defineId")) <= 0:
            continue
        etype = cand.get("equipmentType")
        if etype is not None and _int(etype) != 0:
            continue
        if cand.get("count") is not None and _int(cand.get("count")) <= 0:
            continue
        out.append(cand)
    return out


def _stargod_catalog_candidates(pet: dict, catalog: dict | None) -> tuple[list[dict], list[dict]]:
    """从星神目录与背包库存筛出适配该精灵空普通槽的金色及以上星神候选。

    规则与 aoqi-cultivate.py 星神穿戴校验一致：
    非万变、非限定、品质 >= 5（金色/红色）、库存>0、职业排除、专用背包未拥有、身上无同类型普通星神。
    候选按品质从高到低、库存从多到少、defineId 升序排列。
    返回 (空普通槽列表, 适配候选列表)。
    """
    cat = catalog if isinstance(catalog, dict) else {}
    items = [it for it in cat.get("items") or [] if isinstance(it, dict)]
    inv = {str(k): _int(v) for k, v in (cat.get("inventory") or {}).items()}
    restrictions = cat.get("typeRestrictions") or {}
    jobs = {_int(x) for x in pet.get("jobs") or [] if _int(x) > 0}
    unique = {_int(x) for x in pet.get("starGodUniquePack") or [] if _int(x) > 0}
    slots = (pet.get("stargod") or {}).get("slots") or []
    empty_slots = [
        s for s in slots
        if isinstance(s, dict)
        and s.get("defineId") is not None and _int(s.get("defineId")) == 0
        and not bool(s.get("changeable"))
        and (_int(s.get("level")) > 0 or _int(s.get("state")) == 1)
    ]
    items_by_id = {_int(it.get("id")): it for it in items}
    present_types = set()
    for s in slots:
        if not isinstance(s, dict) or bool(s.get("changeable")):
            continue
        did = _int(s.get("defineId"))
        if did <= 0:
            continue
        item = items_by_id.get(did)
        if item and _int(item.get("starGodType")) > 0:
            present_types.add(_int(item.get("starGodType")))
    candidates = []
    for it in items:
        did = _int(it.get("id"))
        quality = _int(it.get("quality"))
        star_type = _int(it.get("starGodType"))
        if did <= 0 or quality < STARGOD_MIN_USABLE_QUALITY or bool(it.get("changeable")) or bool(it.get("limited")):
            continue
        if inv.get(str(did), 0) <= 0:
            continue
        if did in unique or star_type in present_types:
            continue
        info = restrictions.get(str(star_type)) or {}
        excluded = {_int(x) for x in info.get("limitJobExclusion") or []}
        if jobs & excluded:
            continue
        candidates.append({
            "defineId": did, "name": str(it.get("name") or ""),
            "quality": quality, "starGodType": star_type,
            "inventory": inv.get(str(did), 0),
        })
    candidates.sort(key=lambda c: (-c["quality"], -c["inventory"], c["defineId"]))
    return empty_slots, candidates


def _assign_equipment_targets(empty_slots: list[int], candidates: list[dict]) -> list[dict]:
    """把空装备槽与兼容源兽候选按最高星级贪心配对，同种源兽不重复占用。"""
    if not empty_slots or not candidates:
        return []
    ordered = []
    for cand in candidates:
        did = _int(cand.get("defineId"))
        lv = _int(cand.get("maxLevel") or ((cand.get("levels") or [0])[0]))
        if did <= 0 or lv <= 0:
            continue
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
                    "equipmentType": _int(cand.get("equipmentType"))})
    return out


def _assign_stargod_targets(empty_slots: list[dict], candidates: list[dict]) -> list[dict]:
    """把空普通星神槽与候选金色及以上星神按品质/库存/defineId 贪心配对，同类型只装一次。"""
    if not empty_slots or not candidates:
        return []
    used_types = set()
    out = []
    for slot in sorted(empty_slots, key=lambda s: _int(s.get("index"))):
        pick = None
        for cand in candidates:
            star_type = _int(cand.get("starGodType"))
            if star_type > 0 and star_type in used_types:
                continue
            pick = cand
            break
        if not pick:
            break
        did = _int(pick.get("defineId"))
        if did <= 0:
            break
        star_type = _int(pick.get("starGodType"))
        if star_type > 0:
            used_types.add(star_type)
        out.append({"slot": _int(slot.get("index")), "defineId": did,
                    "name": pick.get("name") or "", "quality": pick.get("quality"),
                    "starGodType": star_type})
    return out


def _priority_score(gain, cost, cost_unit: str | None) -> float:
    """归一化优先级分数：已知成本按 1000 金币 / 960 微灵星元 / 1 件道具折算。"""
    if gain is None:
        return 0.0
    try:
        g = float(gain)
    except (TypeError, ValueError):
        return 0.0
    if g <= 0:
        return 0.0
    if cost is not None and cost > 0 and cost_unit:
        scale = {"金币": 1000.0, "微灵星元": 960.0}.get(str(cost_unit), 1.0)
        return round(g / (float(cost) / scale), 4)
    return round(g / 1000.0, 4)


def _action_resource_weight(action: dict) -> float:
    """返回动作对应的培养资源权重；委托共享策略模块，未登记动作直接报错。"""
    return POLICY.action_resource_weight(action)


def analyze_pet(pet: dict, catalog: dict | None = None, balances: dict | None = None) -> dict:
    power = _int(pet.get("power"))
    pb = pet.get("powerBreakdown") or {}
    raw_gaps = {}
    for cur_key, max_key in BREAKDOWN_GAP_FIELDS:
        raw_gaps[cur_key] = max(0, _int(pb.get(max_key)) - _int(pb.get(cur_key)))
    gaps = dict(raw_gaps)
    talent = pet.get("talent") or {}
    if bool(talent.get("isGiftPerfect")) or bool(talent.get("isGiftMaxMatch")):
        gaps["giftPower"] = 0
    stargod_reachable = _reachable_stargod_gap(pet)
    if stargod_reachable is not None:
        gaps["stargodPower"] = stargod_reachable
    eq = pet.get("equipment") or {}
    if isinstance(eq.get("slots"), list) and eq.get("slots"):
        has_equipment_slot = any(
            isinstance(slot, dict) and (slot.get("equipment") or _int(slot.get("slotState")) != 0)
            for slot in eq["slots"])
        if not has_equipment_slot:
            gaps["equipmentPower"] = 0
    power_gap = sum(gaps.values())

    def gap_ratio(cur_key: str, max_key: str) -> float:
        max_value = _int(pb.get(max_key))
        return (gaps[cur_key] / max_value) if max_value > 0 else 0.0

    ast = pet.get("astrolabe") or {}
    unlit = max(0, _int(ast.get("slotCount")) - _int(ast.get("lightedCount")))
    ast_slot_count = max(_int(ast.get("slotCount")), 1)
    unlit_ratio = unlit / ast_slot_count
    twinkle_max = _int(ast.get("maxTwinkleCounts"))
    twinkled_cnt = _int(ast.get("twinkledCount"))
    twinkle_ratio = max(0, twinkle_max - twinkled_cnt) / twinkle_max if twinkle_max > 0 else 0.0
    source_star_gap = 0
    source_stage_gap = 0
    source_star_ratio = 0.0
    source_stage_ratio = 0.0
    source_star_slots = 0
    source_stage_slots = 0
    for slot in (pet.get("sourceBeast") or {}).get("slots") or []:
        max_star = _int(slot.get("maxStarLevel"))
        max_stage = _int(slot.get("maxStageLevel"))
        star_gap = max(0, max_star - _int(slot.get("starLevel")))
        stage_gap = max(0, max_stage - _int(slot.get("stageLevel")))
        source_star_gap += star_gap
        source_stage_gap += stage_gap
        if max_star > 0:
            source_star_slots += 1
            source_star_ratio += star_gap / max_star
        if max_stage > 0:
            source_stage_slots += 1
            source_stage_ratio += stage_gap / max_stage
    if source_star_slots > 0:
        source_star_ratio /= source_star_slots
    if source_stage_slots > 0:
        source_stage_ratio /= source_stage_slots
    yuanhun_slots = (pet.get("yuanhun") or {}).get("slots") or []
    yuanhun_job_gap = 0
    yuanhun_job_ratio = 0.0
    yuanhun_job_slots = 0
    for slot in yuanhun_slots:
        max_level = _int(slot.get("jobMaxLevel"))
        cur_level = _int(slot.get("jobLevel"))
        if max_level > 0:
            yuanhun_job_slots += 1
            gap = max(0, max_level - cur_level)
            yuanhun_job_gap += gap
            yuanhun_job_ratio += gap / max_level
    if yuanhun_job_slots > 0:
        yuanhun_job_ratio /= yuanhun_job_slots
    inactive_yuanhun = sum(
        1 for slot in yuanhun_slots
        if _int(slot.get("exclusiveId")) > 0 and not bool(slot.get("isActivateExclusive"))
    )
    yuanhun_slot_count = max(_int((pet.get("yuanhun") or {}).get("slotLength")),
                             len(yuanhun_slots), 1)
    yuanhun_exclusive_ratio = inactive_yuanhun / yuanhun_slot_count
    breakthrough_gap = 1 if bool(ast.get("canBreakthrough")) and not bool(ast.get("breakthrough")) else 0
    subsystem_ratios = {
        "level": round(gap_ratio("levelPower", "maxLevelPower"), 4),
        "talent": round(gap_ratio("giftPower", "maxGiftPower"), 4),
        "stargod": round(gap_ratio("stargodPower", "maxStargodPower"), 4),
        "astrolabeUnlit": round(unlit_ratio, 4),
        "astrolabeBreakthrough": float(breakthrough_gap),
        "astrolabeTwinkle": round(twinkle_ratio, 4),
        "sourceStar": round(source_star_ratio, 4),
        "sourceStage": round(source_stage_ratio, 4),
        "yuanhunJob": round(yuanhun_job_ratio, 4),
        "yuanhunExclusive": round(yuanhun_exclusive_ratio, 4),
        "proficient": round(gap_ratio("proficientPower", "maxProficientPower"), 4),
        "equipment": round(gap_ratio("equipmentPower", "maxEquipmentPower"), 4),
    }
    subsystem_weighted = {
        key: round(value * SUBSYSTEM_WEIGHTS[key], 4)
        for key, value in subsystem_ratios.items()
    }
    subsystem_gap = round(sum(subsystem_weighted.values()), 4)

    actions = []
    blocked = []
    pid = _int(pet.get("id"))
    if gaps["levelPower"] > 0:
        actions.append({
            "op": "levelup", "args": ["--type", "max"], "reason": f"等级战力缺口 {gaps['levelPower']}",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op levelup --type max",
            "expectedPowerGain": gaps["levelPower"], "estimatedCost": None, "costUnit": "经验",
        })
    if gaps["giftPower"] > 0:
        talent_cost = _talent_gold_cost((talent or {}).get("level"))
        gold = _balance_value(balances, "gold")
        if gold is not None and gold < talent_cost:
            blocked.append({
                "op": "talent",
                "reason": f"金币不足：需要 {talent_cost}，当前 {gold}",
                "estimatedCost": talent_cost, "costUnit": "金币",
            })
        else:
            actions.append({
                "op": "talent", "args": [], "reason": f"天赋战力缺口 {gaps['giftPower']}",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op talent",
                "expectedPowerGain": gaps["giftPower"], "estimatedCost": talent_cost, "costUnit": "金币",
            })
    if gaps["stargodPower"] > 0:
        star_item = _balance_value(balances, "", item_id=90)
        sg = pet.get("stargod") or {}
        slots = sg.get("slots") or []
        max_level = _int(sg.get("maxLevel")) or 8
        for slot in slots:
            if _int(slot.get("state")) != 1 or bool(slot.get("isMaxLevel")):
                continue
            if _int(slot.get("level")) >= max_level:
                continue
            if slot.get("defineId") is not None and _int(slot.get("defineId")) <= 0:
                continue
            level = _int(slot.get("level"))
            if level <= 0:
                continue
            idx = _int(slot.get("index"))
            quality = _int(slot.get("quality"))
            if quality < STARGOD_MIN_USABLE_QUALITY:
                continue
            table = STARGOD_POWER_BY_QUALITY.get(quality)
            expected_gain = None
            if table and 1 <= level < len(table):
                expected_gain = max(0, POLICY.stargod_power(quality, level + 1)
                                    - POLICY.stargod_power(quality, level))
            cost = STARGOD_UPGRADE_COST[level] if 0 <= level < len(STARGOD_UPGRADE_COST) else None
            if cost is not None and star_item is not None and star_item < cost:
                blocked.append({
                    "op": "stargod",
                    "reason": f"微灵星元不足：槽 {idx} 需要 {cost}，当前 {star_item}",
                    "slot": idx, "estimatedCost": cost, "costUnit": "微灵星元",
                })
            else:
                actions.append({
                    "op": "stargod", "slot": idx,
                    "args": ["--slot", str(idx), "--stargod-mode", "step"],
                    "reason": f"星神战力缺口 {gaps['stargodPower']}，槽 {idx} 当前等级 {level}",
                    "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op stargod --slot {idx} --stargod-mode step",
                    "expectedPowerGain": expected_gain, "estimatedCost": cost,
                    "costUnit": "微灵星元" if cost else None,
                })
    if unlit > 0:
        chain = None
        for ch in ast.get("chains") or []:
            if any(not bool(s.get("isLighted")) for s in ch.get("slots") or []):
                chain = _int(ch.get("index"))
                break
        args = ["--chain", str(chain)] if chain is not None else []
        actions.append({
            "op": "starwheel", "args": args, "reason": f"还有 {unlit} 个未点亮星迹",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op starwheel" + (f" --chain {chain}" if chain is not None else ""),
            "priorityScore": round(unlit_ratio * 100, 4),
        })
    if bool(ast.get("canBreakthrough")) and not bool(ast.get("breakthrough")):
        actions.append({
            "op": "starwheel-breakthrough", "args": ["--starwheel-action", "breakthrough"],
            "reason": "星轮可突破且尚未突破",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op starwheel --starwheel-action breakthrough",
            "priorityScore": round(breakthrough_gap * 100.0, 4),
        })
    senior_available = [
        _int(s.get("chainIndex")) for s in (ast.get("senior") or [])
        if isinstance(s, dict) and bool(s.get("isLighted")) and not bool(s.get("isTwinkled"))
        and _int(s.get("chainIndex")) > 0
    ]
    if twinkle_max > twinkled_cnt and senior_available:
        chains_txt = ",".join(str(x) for x in sorted(set(senior_available)))
        actions.append({
            "op": "starwheel-twinkle", "args": ["--starwheel-action", "twinkle", "--starwheel-twinkle-chains", chains_txt],
            "reason": f"可闪耀资深星迹链 {chains_txt}",
            "command": (f"python3 scripts/aoqi-cultivate.py --pet {pid} --op starwheel "
                        f"--starwheel-action twinkle --starwheel-twinkle-chains {chains_txt}"),
            "priorityScore": 50.0,
        })
    if source_star_gap > 0:
        actions.append({
            "op": "source", "args": ["--source-part", "star", "--source-mode", "max"],
            "reason": f"源兽神觉剩余 {source_star_gap} 星",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op source --source-part star --source-mode max",
            "priorityScore": round(source_star_ratio * 100, 4),
        })
    if source_stage_gap > 0:
        actions.append({
            "op": "source", "args": ["--source-part", "stage", "--source-mode", "max"],
            "reason": f"源兽神觉剩余 {source_stage_gap} 阶",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op source --source-part stage --source-mode max",
            "priorityScore": round(source_stage_ratio * 100, 4),
        })
    for idx, slot in enumerate((pet.get("yuanhun") or {}).get("slots") or []):
        slot_max = _int(slot.get("jobMaxLevel"))
        slot_cur = _int(slot.get("jobLevel"))
        if slot_max > 0 and slot_cur < slot_max:
            slot_ratio = (slot_max - slot_cur) / slot_max
            actions.append({
                "op": "badge", "args": ["--slot", str(idx), "--badge-action", "upgrade"],
                "reason": f"元魂等级 {slot.get('jobLevel')}/{slot.get('jobMaxLevel')}",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op badge --slot {idx} --badge-action upgrade",
                "priorityScore": round(slot_ratio / max(yuanhun_job_slots, 1) * 100, 4),
            })
        if _int(slot.get("exclusiveId")) > 0 and not bool(slot.get("isActivateExclusive")):
            actions.append({
                "op": "badge", "args": ["--slot", str(idx), "--badge-action", "activate"],
                "reason": f"元魂专属 {slot.get('exclusiveId')} 未觉醒",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op badge --slot {idx} --badge-action activate",
                "priorityScore": round(100.0 / yuanhun_slot_count, 4),
            })
    if gaps["proficientPower"] > 0:
        prof_id = _int((pet.get("proficient") or {}).get("id"))
        if prof_id <= 0:
            actions.append({
                "op": "proficient", "args": ["--proficient-action", "select"],
                "reason": f"专精战力缺口 {gaps['proficientPower']}，尚未选择专精",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op proficient --proficient-action select",
                "expectedPowerGain": gaps["proficientPower"], "estimatedCost": None, "costUnit": "专精",
            })
        else:
            actions.append({
                "op": "proficient", "args": ["--proficient-action", "upgrade", "--proficient-mode", "normal"],
                "reason": f"专精战力缺口 {gaps['proficientPower']}",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op proficient --proficient-action upgrade --proficient-mode normal",
                "expectedPowerGain": gaps["proficientPower"], "estimatedCost": None, "costUnit": "专精",
            })

    equipment_empty_slots = _empty_equipment_slots(pet)
    equipment_candidates = _compatible_equipment_candidates(eq)
    equipment_equip_targets = _assign_equipment_targets(equipment_empty_slots, equipment_candidates)
    equipment_equip_target = equipment_equip_targets[0] if len(equipment_equip_targets) == 1 else None
    for target in equipment_equip_targets:
        idx = target["slot"]
        did = target["defineId"]
        lv = target["level"]
        cname = target["name"]
        actions.append({
            "op": "equipment",
            "args": ["--slot", str(idx), "--equipment-action", "equip",
                     "--equipment-define-id", str(did), "--equipment-level", str(lv)],
            "reason": f"空装备槽 {idx} 适配源兽 {cname}（{did}，最高星级 {lv}）",
            "command": (f"python3 scripts/aoqi-cultivate.py --pet {pid} --op equipment --slot {idx} "
                        f"--equipment-action equip --equipment-define-id {did} --equipment-level {lv}"),
            "expectedPowerGain": gaps.get("equipmentPower") if gaps.get("equipmentPower", 0) > 0 else None,
            "estimatedCost": 1, "costUnit": "源兽",
        })
    active_eq_slots = [
        idx for idx, slot in enumerate(eq.get("slots") or [])
        if isinstance(slot, dict) and slot.get("equipment")
    ]
    if active_eq_slots and gaps.get("equipmentPower", 0) > 0:
        share = max(1, gaps["equipmentPower"] // len(active_eq_slots))
        for idx in active_eq_slots:
            actions.append({
                "op": "equipment",
                "args": ["--slot", str(idx), "--equipment-action", "levelup"],
                "slot": idx,
                "reason": f"装备槽 {idx} 战力缺口 {gaps['equipmentPower']}",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op equipment --slot {idx} --equipment-action levelup",
                "expectedPowerGain": share, "estimatedCost": None, "costUnit": "金豆/突破石",
            })
    stargod_empty_slots, stargod_candidates = _stargod_catalog_candidates(pet, catalog)
    stargod_empty_indices = [_int(slot.get("index")) for slot in stargod_empty_slots]
    stargod_equip_targets = _assign_stargod_targets(stargod_empty_slots, stargod_candidates)
    stargod_equip_target = stargod_equip_targets[0] if len(stargod_equip_targets) == 1 else None
    for target in stargod_equip_targets:
        slot_idx = target["slot"]
        did = target["defineId"]
        actions.append({
            "op": "stargod", "slot": slot_idx,
            "args": ["--slot", str(slot_idx), "--stargod-action", "equip",
                     "--stargod-define-id", str(did)],
            "reason": f"空星神槽 {slot_idx} 适配金色及以上星神 {target.get('name') or ''}（{did}）",
            "command": (f"python3 scripts/aoqi-cultivate.py --pet {pid} --op stargod --slot {slot_idx} "
                        f"--stargod-action equip --stargod-define-id {did}"),
            "expectedPowerGain": (POLICY.stargod_power(_int(target.get("quality")), 1)
                                  if _int(target.get("quality")) >= STARGOD_MIN_USABLE_QUALITY else None),
            "estimatedCost": 1, "costUnit": "星神",
        })
    for action in actions:
        gain = action.get("expectedPowerGain")
        cost = action.get("estimatedCost")
        if gain is not None and cost is not None and cost > 0:
            action["efficiency"] = round(gain / cost, 4)
        else:
            action["efficiency"] = None
        if "priorityScore" not in action:
            action["priorityScore"] = _priority_score(gain, cost, action.get("costUnit"))
        weight = _action_resource_weight(action)
        action["resourceWeight"] = weight
        action["priorityScore"] = round(float(action["priorityScore"]) * weight, 4)
        action.setdefault("feasible", True)
    priority_actions = sort_actions(actions)

    name = str(pet.get("name") or "")
    era, base_name = parse_era_and_base(name)
    record = {
        "petId": pid,
        "raceId": _int(pet.get("raceId")),
        "name": name,
        "baseName": base_name,
        "era": era,
        "eraRank": ERA_RANK.get(era, 0),
        "bag": str(pet.get("bag") or ""),
        "level": _int(pet.get("level")),
        "objectives": {
            "current_power": power,
            "power_gap": power_gap,
            "subsystem_gap": subsystem_gap,
        },
        "details": {
            "powerGaps": gaps,
            "powerGapsRaw": raw_gaps,
            "stargodReachableGap": stargod_reachable,
            "astrolabeUnlit": unlit,
            "astrolabeBreakthroughGap": breakthrough_gap,
            "sourceStarGap": source_star_gap,
            "sourceStageGap": source_stage_gap,
            "yuanhunJobGap": yuanhun_job_gap,
            "yuanhunInactive": inactive_yuanhun,
            "subsystemGapRatios": subsystem_ratios,
            "subsystemGapWeighted": subsystem_weighted,
            "subsystemWeights": dict(SUBSYSTEM_WEIGHTS),
            "resourceWeights": dict(RESOURCE_WEIGHTS),
            "equipmentEmptySlots": equipment_empty_slots,
            "equipmentCandidates": equipment_candidates,
            "equipmentEquipTarget": equipment_equip_target,
            "equipmentEquipTargets": equipment_equip_targets,
            "stargodEmptySlots": stargod_empty_indices,
            "stargodCandidates": stargod_candidates,
            "stargodEquipTarget": stargod_equip_target,
            "stargodEquipTargets": stargod_equip_targets,
            "preflightBlocked": blocked,
        },
        "nextActions": actions,
        "priorityActions": priority_actions,
    }
    validate_record(record)
    return record


def dominates(a: dict, b: dict) -> bool:
    keys = list(OBJECTIVE_KEYS)
    va = [a["objectives"][k] for k in keys]
    vb = [b["objectives"][k] for k in keys]
    return all(y >= x for x, y in zip(va, vb)) and any(y > x for x, y in zip(va, vb))


def sort_records(records: list[dict]) -> list[dict]:
    return sorted(records, key=objective_sort_key)


def pareto_frontier(records: list[dict]) -> list[dict]:
    frontier = [r for r in records if not any(o is not r and dominates(r, o) for o in records)]
    return sort_records(frontier)


def load_evolution_graph(evo_config_path: str = DEFAULT_EVO_CONFIG,
                         h5_path: str = DEFAULT_H5_SPIRITS) -> dict:
    """从官方进化配置与 H5 进化路径构建精灵进化图（parent -> child 的前置关系）。

    返回 {"parents": {raceId: set(predecessorRaceIds)}, "nodes": set(raceId),
          "names": {raceId: name}, "sources": [...], "errors": [...]}。
    文件缺失或条目异常不抛错，保留 errors，调用方会把未知关系精灵标 lineageUnknown 并保留。
    """
    parents: dict[int, set[int]] = {}
    nodes: set[int] = set()
    names: dict[int, str] = {}
    sources: list[str] = []
    errors: list[str] = []

    def add_edge(pre: int, child: int):
        if pre <= 0 or child <= 0 or pre == child:
            return
        nodes.add(pre)
        nodes.add(child)
        parents.setdefault(int(child), set()).add(int(pre))

    try:
        with open(os.path.abspath(evo_config_path), encoding="utf-8") as fh:
            data = json.load(fh)
        entries = data.get("entries") or {}
        iterable = entries.values() if isinstance(entries, dict) else entries
        for raw in iterable:
            if not isinstance(raw, dict):
                continue
            rid = _int(raw.get("raceId"))
            if rid <= 0:
                continue
            nodes.add(rid)
            name = str(raw.get("name") or "").strip()
            if name:
                names[rid] = name
            for pred in raw.get("requiredRaces") or []:
                pid = _int(pred)
                if pid > 0:
                    add_edge(pid, rid)
        sources.append(os.path.basename(evo_config_path))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"读取进化配置失败：{exc}")

    # 用 H5 的 evoPath 名称序列补边；仅使用配置中能唯一映射到 raceId 的名称。
    name_races: dict[str, set[int]] = {}
    for rid, name in names.items():
        name_races.setdefault(name, set()).add(rid)
    name_to_race = {n: next(iter(ids)) for n, ids in name_races.items() if len(ids) == 1}
    try:
        with open(os.path.abspath(h5_path), encoding="utf-8") as fh:
            h5 = json.load(fh)
        items = h5.get("items") or {}
        iterable = items.values() if isinstance(items, dict) else items
        for raw in iterable:
            if not isinstance(raw, dict):
                continue
            path = [str(x).strip() for x in (raw.get("evoPath") or []) if str(x).strip()]
            for a, b in zip(path, path[1:]):
                ra, rb = name_to_race.get(a), name_to_race.get(b)
                if ra and rb:
                    add_edge(ra, rb)
        sources.append(os.path.basename(h5_path))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"读取 H5 进化路径失败：{exc}")

    return {"parents": parents, "nodes": nodes, "names": names,
            "sources": sources, "errors": errors}


def _ancestry_resolver(graph: dict):
    parents = graph.get("parents") or {}
    cache: dict[int, set[int]] = {}

    def ancestors(rid: int) -> set[int]:
        rid = int(rid)
        if rid in cache:
            return cache[rid]
        seen: set[int] = set()
        stack = [int(p) for p in (parents.get(rid) or ())]
        while stack:
            p = stack.pop()
            if p in seen:
                continue
            seen.add(p)
            stack.extend(int(x) for x in (parents.get(p) or ()))
        seen.discard(rid)
        cache[rid] = seen
        return seen

    return ancestors


def _lineage_components(graph: dict) -> dict[int, str]:
    parents = graph.get("parents") or {}
    nodes = {int(x) for x in (graph.get("nodes") or set())}
    nodes.update(int(x) for x in parents)
    for preds in parents.values():
        nodes.update(int(x) for x in preds)
    undirected: dict[int, set[int]] = {n: set() for n in nodes}
    for child, preds in parents.items():
        for pre in preds:
            undirected.setdefault(int(child), set()).add(int(pre))
            undirected.setdefault(int(pre), set()).add(int(child))
    components: dict[int, str] = {}
    for start in sorted(undirected):
        if start in components:
            continue
        stack = [start]
        seen = set()
        members = []
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            members.append(cur)
            stack.extend(undirected.get(cur) or ())
        if not members:
            continue
        lineage_id = f"lineage:{min(members)}"
        for n in members:
            components[n] = lineage_id
    return components


def annotate_lineage(records: list[dict], graph: dict, era_priority: str = "latest",
                     instance_policy: str = "best") -> tuple[list[dict], dict]:
    """按官方进化链标注并过滤：只保留每条链上的已拥有最终形态。

    - 若账号已拥有某个精灵的进化后代（沿 requiredRaces / evoPath 可达），该精灵视为
      evolutionPredecessor 排除；
    - 不同并行进化链的同年代表终态形都保留，不按本体名合并；
    - 同一 raceId 的重复实例在 latest 模式默认只留养成度最高的一只；
    - 缺少官方进化关系的精灵标 lineageUnknown 并保留，不静默丢弃。
    """
    parents = graph.get("parents") or {}
    nodes = {int(x) for x in (graph.get("nodes") or set())}
    nodes.update(int(x) for x in parents)
    for preds in parents.values():
        nodes.update(int(x) for x in preds)
    components = _lineage_components(graph)
    ancestors = _ancestry_resolver(graph)
    names = {int(k): str(v) for k, v in (graph.get("names") or {}).items()}

    for rec in records:
        rid = _int(rec.get("raceId"))
        known = rid in nodes
        rec["lineageId"] = components.get(rid) if known else None
        rec["lineageSource"] = "official" if known else "unknown"
        rec["lineageUnknown"] = not known
        rec["eligible"] = True
        rec["status"] = "eligible"
        rec["statusReason"] = ""
        rec["onFrontier"] = False

    if era_priority != "latest":
        return records, {
            "lineageUnknownCount": sum(1 for r in records if r.get("lineageUnknown")),
            "excludedByReason": {},
        }

    # 找出每条 owned raceId 是哪些 owned raceId 的祖先（进化前置）。
    descendants: dict[int, set[int]] = {}
    owned_races = {_int(r.get("raceId")) for r in records if _int(r.get("raceId")) > 0}
    for orid in sorted(owned_races):
        if orid not in nodes:
            continue
        for anc in ancestors(orid):
            if anc in owned_races and anc != orid:
                descendants.setdefault(anc, set()).add(orid)

    excluded_reasons: dict[str, int] = {}
    # 1) 进化前位淘汰
    for rec in records:
        rid = _int(rec.get("raceId"))
        if rec.get("lineageUnknown"):
            continue
        if rid in descendants:
            rec["eligible"] = False
            rec["status"] = "evolutionPredecessor"
            desc_names = [names.get(x) or f"raceId={x}" for x in sorted(descendants[rid])]
            rec["statusReason"] = "账号已拥有进化后代：" + "、".join(desc_names)
            excluded_reasons["evolutionPredecessor"] = excluded_reasons.get("evolutionPredecessor", 0) + 1

    # 2) 同 raceId 重复实例默认只保留养成度最高的一只（按等级高、战力高、缺口小、petId小）
    if instance_policy == "best":
        groups: dict[int, list[dict]] = {}
        for rec in records:
            if not rec.get("eligible"):
                continue
            groups.setdefault(_int(rec.get("raceId")), []).append(rec)
        for rid, items in groups.items():
            if len(items) <= 1:
                continue
            ranked = sorted(items, key=lambda r: (-_int(r.get("level")),) + objective_sort_key(r))
            best = ranked[0]
            for other in ranked[1:]:
                other["eligible"] = False
                other["status"] = "duplicateInstance"
                other["statusReason"] = f"同 raceId={rid} 重复实例，保留 petId={best.get('petId')}"
                excluded_reasons["duplicateInstance"] = excluded_reasons.get("duplicateInstance", 0) + 1

    info = {
        "lineageUnknownCount": sum(1 for r in records if r.get("lineageUnknown")),
        "excludedByReason": excluded_reasons,
        "lineageWarnings": [
            f"raceId={r.get('raceId')} {r.get('name')} 缺少官方进化关系，按 lineageUnknown 保留"
            for r in records if r.get("lineageUnknown")
        ],
    }
    return records, info


def build_lineages(records: list[dict], graph: dict) -> list[dict]:
    """按进化链汇总账号拥有的形态与保留/排除状态。"""
    groups: dict[str, list[dict]] = {}
    for rec in records:
        lineage_id = rec.get("lineageId")
        key = lineage_id or f"unknown:{_int(rec.get('raceId'))}"
        groups.setdefault(key, []).append(rec)
    out = []
    for key, items in groups.items():
        ranked = sort_records(items)
        eligible = [r for r in ranked if r.get("eligible")]
        frontier_ids = {r["petId"] for r in eligible if r.get("onFrontier")}
        lineage_id = items[0].get("lineageId")
        name = (eligible[0]["name"] if eligible else ranked[0]["name"])
        out.append({
            "lineageId": lineage_id,
            "lineageKey": key,
            "lineageName": name,
            "lineageSource": "official" if lineage_id else "unknown",
            "lineageWarning": "" if lineage_id else "缺少官方进化关系，保留为候选",
            "memberCount": len(items),
            "eligibleCount": len(eligible),
            "frontierCount": len(frontier_ids),
            "keptPetIds": [r["petId"] for r in eligible],
            "frontierPetIds": sorted(frontier_ids),
            "parallelLatestForms": len({r.get("raceId") for r in eligible if r.get("raceId")}),
            "maxPower": max((r["objectives"]["current_power"] for r in items), default=0),
            "members": [{
                "petId": r["petId"], "raceId": r["raceId"], "name": r["name"],
                "era": r["era"], "level": r["level"],
                "power": r["objectives"]["current_power"],
                "eligible": bool(r.get("eligible")),
                "onFrontier": bool(r.get("onFrontier")),
                "status": r.get("status"),
                "statusReason": r.get("statusReason") or "",
                "lineageSource": r.get("lineageSource"),
            } for r in ranked],
        })
    out.sort(key=lambda x: (-x["maxPower"], x["lineageKey"]))
    return out


def build_era_summary(records: list[dict], frontier: list[dict], latest_era: str | None) -> list[dict]:
    frontier_ids = {r["petId"] for r in frontier}
    by_era: dict[str, list[dict]] = {}
    for rec in records:
        by_era.setdefault(rec["era"], []).append(rec)
    summary = []
    for era, items in by_era.items():
        ranked = sort_records(items)
        best = ranked[0]
        frontier_items = [r for r in ranked if r["petId"] in frontier_ids]
        eligible = [r for r in ranked if r.get("eligible")]
        excluded = [r for r in ranked if not r.get("eligible")]
        excluded_by_reason: dict[str, int] = {}
        for r in excluded:
            reason = str(r.get("status") or "excluded")
            excluded_by_reason[reason] = excluded_by_reason.get(reason, 0) + 1
        summary.append({
            "era": era,
            "eraRank": ERA_RANK.get(era, 0),
            "obsolete": bool(latest_era and era != latest_era and not eligible),
            "count": len(items),
            "eligibleCount": len(eligible),
            "excludedCount": len(excluded),
            "excludedByReason": excluded_by_reason,
            "maxPower": max(r["objectives"]["current_power"] for r in items),
            "averagePower": round(sum(r["objectives"]["current_power"] for r in items) / len(items), 1),
            "bestPetId": best["petId"],
            "bestPetName": best["name"],
            "frontierCount": len(frontier_items),
            "topFrontierPetId": frontier_items[0]["petId"] if frontier_items else None,
        })
    summary.sort(key=lambda e: (-e["eraRank"], -e["maxPower"], e["era"]))
    return summary


def cross_era_same_base(records: list[dict], latest_era: str | None) -> list[dict]:
    """同名本体跨时代都有版本时，有最新时代版本就只推荐最新时代版本。"""
    groups: dict[str, list[dict]] = {}
    for rec in records:
        groups.setdefault(rec["baseName"], []).append(rec)
    out = []
    for base, items in groups.items():
        eras = {r["era"] for r in items}
        if len(eras) <= 1:
            continue
        ranked = sorted(items, key=lambda r: (
            -(1 if latest_era and r["era"] == latest_era else 0),
            -r["eraRank"],
        ) + objective_sort_key(r))
        chosen = ranked[0]
        out.append({
            "baseName": base,
            "chosenPetId": chosen["petId"],
            "chosenEra": chosen["era"],
            "chosenPower": chosen["objectives"]["current_power"],
            "candidates": [{
                "petId": r["petId"], "era": r["era"], "name": r["name"],
                "obsolete": bool(latest_era and r["era"] != latest_era),
                "power": r["objectives"]["current_power"],
                "powerGap": r["objectives"]["power_gap"],
                "subsystemGap": r["objectives"]["subsystem_gap"],
            } for r in ranked],
        })
    out.sort(key=lambda g: (-g["chosenPower"], g["baseName"]))
    return out


def state_freshness(state: dict, max_age_minutes: float = 30,
                    now: datetime | None = None) -> dict:
    """检查培养状态快照 collectedAt 是否在允许的有效期内。"""
    limit = float(max_age_minutes) if max_age_minutes is not None else None
    if not isinstance(state, dict):
        return {"collectedAt": None, "maxAgeMinutes": limit, "ageMinutes": None,
                "stale": True, "reason": "培养状态必须是 JSON 对象"}
    raw = state.get("collectedAt")
    out = {"collectedAt": raw, "maxAgeMinutes": limit, "ageMinutes": None,
           "stale": True, "reason": ""}
    if not raw:
        out["reason"] = "缺少 collectedAt"
        return out
    try:
        ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        out["reason"] = f"collectedAt 格式无法解析：{raw}"
        return out
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    age = max(0.0, (current - ts).total_seconds() / 60.0)
    out["ageMinutes"] = round(age, 2)
    if limit is not None and age > limit:
        out["stale"] = True
        out["reason"] = f"缓存已过 {age:.1f} 分钟，超过上限 {limit:g} 分钟"
    else:
        out["stale"] = False
    return out


def extract_goal_pet_ids(goal_file: str | None = None,
                         goal_pet_ids_arg: str | list | None = None) -> list[int]:
    """从桥接输出 JSON 或逗号列表提取目标精灵实例 petId；非法值直接报错。"""
    ids: list[int] = []

    def parse_pet_id(raw, label: str) -> int:
        if isinstance(raw, bool):
            raise ValueError(f"{label} 含非法 petId：{raw!r}")
        if isinstance(raw, int):
            value = raw
        elif isinstance(raw, str):
            text = raw.strip()
            if not re.fullmatch(r"[+-]?\d+", text):
                raise ValueError(f"{label} 含非法 petId：{raw!r}")
            value = int(text)
        else:
            raise ValueError(f"{label} 含非法 petId：{raw!r}")
        if value <= 0:
            raise ValueError(f"{label} 的 petId 必须为正整数：{raw!r}")
        return value

    def add_labeled(raw, label: str) -> None:
        if raw is None:
            return
        if isinstance(raw, (list, tuple, set)):
            for index, item in enumerate(raw):
                add_labeled(item, f"{label} 第 {index} 项")
            return
        if isinstance(raw, str):
            for index, part in enumerate(raw.split(",")):
                text = part.strip()
                if not text:
                    continue
                value = parse_pet_id(text, f"{label} 第 {index} 段")
                if value not in ids:
                    ids.append(value)
            return
        value = parse_pet_id(raw, label)
        if value not in ids:
            ids.append(value)

    add_labeled(goal_pet_ids_arg, "goal_pet_ids")
    if goal_file:
        try:
            with open(os.path.abspath(goal_file), "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            raise ValueError(f"目标文件读取失败：{goal_file}：{exc}") from exc
        if isinstance(data, list):
            add_labeled(data, "目标文件列表")
        elif isinstance(data, dict):
            schema = data.get("schema")
            bridge_buckets = ("lineupPets", "bottlenecks", "goalPets", "recommendedActions", "target")
            if schema is not None:
                if schema != "aoqi-challenge-bridge/1":
                    raise ValueError(f"目标文件 schema 不符合 aoqi-challenge-bridge/1：{schema!r}")
            elif any(key in data for key in bridge_buckets):
                raise ValueError("目标文件缺少 aoqi-challenge-bridge/1 schema")
            for key in ("petIds", "goalPetIds"):
                if key in data:
                    add_labeled(data.get(key), f"目标文件 {key}")
            for bucket in ("lineupPets", "bottlenecks", "goalPets"):
                if bucket not in data:
                    continue
                items = data.get(bucket)
                if not isinstance(items, list):
                    raise ValueError(f"目标文件 {bucket} 必须是对象列表")
                for index, item in enumerate(items):
                    if not isinstance(item, dict):
                        raise ValueError(f"目标文件 {bucket} 第 {index} 项必须是对象")
                    if "petId" not in item:
                        raise ValueError(f"目标文件 {bucket} 第 {index} 项缺少 petId")
                    add_labeled(item.get("petId"), f"目标文件 {bucket} 第 {index} 项 petId")
            if "target" in data:
                target = data.get("target")
                if not isinstance(target, dict):
                    raise ValueError("目标文件 target 必须是对象")
                if target.get("petId") is not None:
                    add_labeled(target.get("petId"), "目标文件 target.petId")
        else:
            raise ValueError("目标文件必须是桥接结果对象、petIds 对象或列表")
    return ids


def analyze(state: dict, era_priority: str = "latest", graph: dict | None = None,
            instance_policy: str = "best",
            goal_pet_ids: list[int] | None = None) -> dict:
    if not isinstance(state, dict):
        raise ValueError("培养状态必须是 JSON 对象")
    raw_pets = state.get("pets")
    if raw_pets is None:
        raw_pets = []
    pets = WRITE_UTILS.require_object_list(raw_pets, label="pets", source="培养状态")
    catalog = state.get("stargodCatalog")
    balances = state.get("balances")
    records = [analyze_pet(p, catalog=catalog, balances=balances) for p in pets]
    if graph is None:
        graph = load_evolution_graph()
    records, lineage_info = annotate_lineage(records, graph, era_priority=era_priority,
                                             instance_policy=instance_policy)
    known_eras = [r["era"] for r in records if r["era"] in ERA_RANK]
    latest_era = min(known_eras, key=lambda e: ERA_ORDER.index(e)) if known_eras else None
    if era_priority == "latest":
        candidates = [r for r in records if r.get("eligible")]
    else:
        candidates = list(records)
    frontier = pareto_frontier(candidates)
    frontier_ids = {r["petId"] for r in frontier}
    for rec in records:
        rec["onFrontier"] = rec["petId"] in frontier_ids
        if rec.get("eligible") and not rec["onFrontier"]:
            rec["status"] = "dominated"
            rec["statusReason"] = "在帕累托目标向量上被其他候选支配"
    goal_ids = sorted({_int(x) for x in (goal_pet_ids or []) if _int(x) > 0})
    priority_frontier = list(frontier)
    goal_matched: list[int] = []
    if goal_ids:
        goal_set = set(goal_ids)
        for rec in records:
            is_goal = rec["petId"] in goal_set
            rec["challengeGoal"] = is_goal
            if is_goal:
                goal_matched.append(rec["petId"])
            for act in rec.get("priorityActions") or []:
                act["challengeGoal"] = is_goal
                act["challengeRelevance"] = 2 if is_goal else 0
        goal_matched.sort()
        priority_frontier = sorted(frontier, key=lambda r: (
            (0 if r.get("challengeGoal") else 1,) + objective_sort_key(r)))
    recommendation = priority_frontier[0] if priority_frontier else None
    goal_frontier_ids = sorted(r["petId"] for r in priority_frontier if r.get("challengeGoal"))
    era_summary = build_era_summary(records, frontier, latest_era)
    obsolete_eras = [e["era"] for e in era_summary if e["obsolete"]]
    excluded_by_reason = lineage_info.get("excludedByReason") or {}
    if era_priority == "latest":
        dominated_count = sum(1 for r in records if r.get("eligible") and not r.get("onFrontier"))
        if dominated_count:
            excluded_by_reason = {**excluded_by_reason, "dominated": dominated_count}
    return {
        "schema": "aoqi-cultivate-pareto/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stateCollectedAt": state.get("collectedAt"),
        "stateEras": state.get("eras"),
        "eraPolicy": "evolution-lineage" if era_priority == "latest" else "all",
        "instancePolicy": instance_policy if era_priority == "latest" else "all",
        "lineageSources": list((graph or {}).get("sources") or []),
        "lineageErrors": list((graph or {}).get("errors") or []),
        "lineageUnknownCount": lineage_info.get("lineageUnknownCount", 0),
        "lineageWarnings": lineage_info.get("lineageWarnings") or [],
        "eraPriority": era_priority,
        "preferredEra": latest_era,
        "obsoleteEras": obsolete_eras,
        "eraSummary": era_summary,
        "excludedByReason": excluded_by_reason,
        "objectives": [{"key": k, "description": desc, "direction": "maximize"} for k, desc in OBJECTIVES],
        "evaluatedCount": len(candidates),
        "excludedOlderCount": len(records) - len(candidates),
        "frontierCount": len(frontier),
        "frontier": frontier,
        "priorityFrontier": priority_frontier,
        "recommendation": recommendation,
        "challengeGoalWeighted": bool(goal_ids),
        "goalPetIds": goal_ids,
        "goalMatchedPetIds": goal_matched,
        "goalFrontierPetIds": goal_frontier_ids,
        "lineages": build_lineages(records, graph),
        "crossEraSameBase": cross_era_same_base(records, latest_era),
        "allRecords": sort_records(records),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="基于账号培养状态计算精灵培养的帕累托前沿")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"培养状态 JSON 路径（默认 {DEFAULT_STATE}）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    ap.add_argument("--era-priority", choices=("latest", "all"), default="latest",
                    help="范围：latest=按官方进化链只保留每条链的已拥有最终形态（默认，已有后代则排除前位，并行分支保留），all=全时代全部纳入")
    ap.add_argument("--instance-policy", choices=("best", "all"), default="best",
                    help="同 raceId 重复实例策略：best=只保留养成度最高的一只（默认），all=全部保留")
    ap.add_argument("--max-state-age-minutes", type=float, default=30,
                    help="培养状态缓存有效期（分钟，默认 30）；过期时拒绝计算并提示重扫")
    ap.add_argument("--allow-stale", action="store_true",
                    help="显式允许使用已过期的培养状态缓存")
    ap.add_argument("--goal-file", default=None,
                    help="挑战桥接结果 JSON（提取 lineupPets/bottlenecks 的 petId 做目标加权；只读）")
    ap.add_argument("--goal-pet-ids", default="",
                    help="挑战目标精灵实例 petId，逗号分隔（与 --goal-file 合并）")
    args = ap.parse_args(argv)
    state_path = os.path.abspath(args.state)
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"错误：培养状态读取失败：{state_path}：{exc}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print(f"错误：培养状态必须是 JSON 对象：{state_path}", file=sys.stderr)
        return 2
    try:
        goal_ids = extract_goal_pet_ids(args.goal_file, args.goal_pet_ids)
    except (OSError, ValueError) as exc:
        print(f"错误：无法读取目标文件：{exc}", file=sys.stderr)
        return 2
    if not args.allow_stale:
        fresh = state_freshness(state, args.max_state_age_minutes)
        if fresh["stale"]:
            print(
                f"错误：培养状态缓存不可用（{fresh['reason']}）；请重新运行 "
                "scripts/aoqi-cultivation-scan.py 刷新，或显式加 --allow-stale 忽略。",
                file=sys.stderr,
            )
            return 2
    try:
        result = analyze(state, era_priority=args.era_priority,
                         instance_policy=args.instance_policy,
                         goal_pet_ids=goal_ids)
    except ValueError as exc:
        print(f"错误：培养状态内容非法：{exc}", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=2)
    rec = result.get("recommendation")
    if rec:
        print(f"帕累托前沿 {result['frontierCount']} 只，推荐：{rec['name']}（id={rec['petId']}，战力={rec['objectives']['current_power']}）")
    else:
        print("没有可评估的精灵")
    if goal_ids:
        print(f"挑战目标加权：目标 {len(goal_ids)} 只，匹配 {len(result.get('goalMatchedPetIds') or [])} 只，"
              f"目标前沿 {len(result.get('goalFrontierPetIds') or [])} 只（仅作目标优先级提示，不改写通用前沿结论）")
    print(f"结果：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
