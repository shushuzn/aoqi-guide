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
import importlib.util
import json
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto-auto.json")
DEFAULT_ERAS = "灵初,神运"
DEFAULT_TALENT_TARGET = 900


def load_mod(name: str, filename: str):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CultivationInterrupted(Exception):
    """用户终止信号在当前动作边界触发，用于保留已完成动作的结果。"""


def write_json_atomic(path: str, data: dict) -> None:
    """原子写结果 JSON，避免进程被终止时留下半截文件。"""
    out_path = os.path.abspath(path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp_path = out_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, out_path)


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
                "targetLevel", "goldCost", "slot", "chain", "targetStage", "targetLevel",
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


def _action_priority_score(action: dict) -> float:
    try:
        return max(0.0, float(action.get("priorityScore") or 0.0))
    except (TypeError, ValueError):
        return 0.0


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


def _talent_gold_cost(level) -> int:
    costs = (1000, 2500, 5000, 10000, 15000, 20000)
    try:
        lv = int(level or 0)
    except (TypeError, ValueError):
        lv = 0
    if lv < 0 or lv >= len(costs):
        return costs[-1]
    return costs[lv]


def _stargod_step_costs(raw_pet: dict, cult) -> dict[int, tuple[int, int, int]]:
    """返回槽位 -> (当前等级, 下一级消耗, 升满消耗)，数据不足的槽位不放入。"""
    sg = (raw_pet or {}).get("stargod") or {}
    costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or (0, 960, 960, 1920, 3840, 3840, 5800, 6900)
    max_level = int(sg.get("maxLevel") or len(costs) or 8)
    out = {}
    for slot in sg.get("slots") or []:
        if not isinstance(slot, dict) or int(slot.get("state") or 0) != 1:
            continue
        idx = slot.get("index")
        level = int(slot.get("level") or 0)
        if idx is None or level <= 0 or level >= max_level:
            continue
        step = int(costs[level]) if 0 <= level < len(costs) else 0
        full = sum(int(costs[i]) for i in range(level, min(max_level, len(costs))))
        out[int(idx)] = (level, step, full)
    return out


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


CACHEABLE_BLOCK_MARKERS = (
    "不足", "已满级", "已觉醒", "已满", "满星", "已突破", "已获得", "无觉醒效果",
    "已满阶", "已达上限", "已疲惫", "不能再进行", "不需要",
)
TRANSIENT_ERROR_MARKERS = (
    "超时", "timeout", "异常", "回读不一致", "未就绪", "限频", "无响应",
    "找不到", "通信", "timeout",
)


def is_cacheable_block_error(errors) -> bool:
    """判断失败是否为“本次会话内不会自行恢复”的阻断，用于跨轮跳过重复探测。

    只缓存材料不足、已满级/已觉醒/今日上限等持久阻断；超时、异常、回读不一致和
    “星迹未点亮”这类可能随本轮其他培养动作变化的阻断不缓存。
    """
    text = "；".join(str(x) for x in (errors or []) if x)
    if not text:
        return False
    if any(m in text for m in TRANSIENT_ERROR_MARKERS):
        return False
    if "星迹" in text:
        return False
    return any(m in text for m in CACHEABLE_BLOCK_MARKERS)


def stargod_slots_from_snapshot(raw_pet: dict, cult) -> list[int] | None:
    """从培养快照直接取未满级且已解锁的星神槽，避免重复调用实时槽位接口。

    返回 None 表示快照里没有星神槽数据（需要回退到实时读取）；返回 [] 表示
    所有已解锁槽位已满级或无可用槽位，不需要再调用升级接口。
    """
    sg = (raw_pet or {}).get("stargod")
    if not isinstance(sg, dict) or not isinstance(sg.get("slots"), list):
        return None
    costs = getattr(cult, "STARGOD_SLOT_UPGRADE_COST", None) or []
    max_level = len(costs) if costs else 8
    out = []
    for slot in sg.get("slots") or []:
        if not isinstance(slot, dict):
            continue
        if int(slot.get("state") or 0) != 1:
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
             pet_action_cap: int = 0,
             progress=None, should_stop=None, on_action=None) -> dict:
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
    raw_pets = {
        int(p.get("id") or 0): p for p in state.get("pets") or []
        if isinstance(p, dict) and int(p.get("id") or 0) > 0
    }
    balances = state.get("balances") if isinstance(state.get("balances"), dict) else {}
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
        nonlocal action_count, skipped_blocked
        if should_stop and should_stop():
            raise CultivationInterrupted()
        if action_count >= max_actions or pet_budget_reached():
            return None
        key = cache_key or f"{op}:{pet_id}"
        if key in blocked_cache:
            skipped_blocked += 1
            skipped_by_op[op] = skipped_by_op.get(op, 0) + 1
            return {"op": op, "petId": pet_id, "ok": False, "applied": False,
                    "skipped": True, "reason": blocked_cache[key]}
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
        elif is_cacheable_block_error(entry.get("errors")):
            blocked_cache[key] = str((entry.get("errors") or [""])[0])[:200]
        if progress:
            progress(entry)
        if on_action:
            on_action()
        return entry

    def reached_limit() -> bool:
        nonlocal limit_recorded
        if action_count >= max_actions:
            if not limit_recorded:
                stop_reasons.append(f"达到动作上限 {max_actions}")
                limit_recorded = True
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
        if "levelup" in ops:
            done = False
            for mode in ("max", "ten", "one"):
                for _ in range(max_loops_per_op):
                    e = do("levelup", pid, lambda m=mode: cult.run_task(
                        client, pid, m, apply=apply, settle_seconds=settle_seconds,
                        timeout_ms=timeout_ms, auto_convert_exp=True),
                        cache_key=f"levelup:{pid}:{mode}")
                    if e is None:
                        done = True; break
                    if not e.get("applied"):
                        break
                    if mode == "max":
                        done = True; break
                if done:
                    break
            if reached_limit():
                break
        if "stargod" in ops:
            sg_target = (rec.get("details") or {}).get("stargodEquipTarget")
            if (isinstance(sg_target, dict) and int(sg_target.get("defineId") or 0) > 0
                    and int(sg_target.get("slot") if sg_target.get("slot") is not None else -1) >= 0
                    and hasattr(cult, "run_stargod_wear_task")):
                eq_slot = int(sg_target.get("slot"))
                eq_define = int(sg_target.get("defineId"))
                do("stargod-equip", pid, lambda: cult.run_stargod_wear_task(
                    client, pid, eq_slot, "equip", eq_define, apply=apply,
                    settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                    cache_key=f"stargod-equip:{pid}:{eq_slot}:{eq_define}")
                if reached_limit():
                    break
            slots = stargod_slots_from_snapshot(raw_pet, cult)
            if slots is None:
                try:
                    live_slots = cult.read_stargod_slots_live(client, pid, timeout_ms=timeout_ms)
                except Exception:
                    live_slots = []
                slots = sorted({int(s.get("index") or 0) for s in live_slots if int(s.get("state") or 0) == 1})
            star_balance = _balance_value(balances, "", item_id=90)
            slot_costs = _stargod_step_costs(raw_pet, cult)
            for slot in slots:
                level, step_cost, full_cost = slot_costs.get(slot, (0, 0, 0))
                if star_balance is not None and step_cost > 0 and star_balance < step_cost:
                    record_preflight("stargod", pid,
                                     f"微灵星元不足：槽 {slot} 升下一级需要 {step_cost}，当前 {star_balance}")
                    continue
                # 余额已知且不足升满时无需先探测 max，直接进入 step 循环。
                if star_balance is None or full_cost <= star_balance:
                    # 先尝试一次 max，材料不足以升满时退回 step 循环
                    e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                        client, pid, s, "max", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"stargod:{pid}:{slot}:max")
                    if e is None:
                        break
                    if e.get("applied"):
                        continue
                for _ in range(max_loops_per_op):
                    e = do("stargod", pid, lambda s=slot: cult.run_stargod_task(
                        client, pid, s, "step", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"stargod:{pid}:{slot}:step")
                    if e is None or not e.get("applied"):
                        break
            if reached_limit():
                break
        raw_ast = raw_pet.get("astrolabe") or {}
        can_try_breakthrough = (
            "starwheel-breakthrough" in ops
            or (bool(raw_ast.get("canBreakthrough")) and not bool(raw_ast.get("breakthrough")))
        )
        starwheel_changed = False
        after_senior = None
        after_max_twinkle = None
        if "starwheel" in ops or can_try_breakthrough:
            if "starwheel" in ops:
                for _ in range(max_loops_per_op):
                    e = do("starwheel", pid, lambda: cult.run_starwheel_task(
                        client, pid, None, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"starwheel:{pid}")
                    if e is None:
                        break
                    if e.get("applied"):
                        starwheel_changed = True
                        if isinstance(e.get("afterSenior"), list):
                            after_senior = e["afterSenior"]
                            after_max_twinkle = e.get("afterMaxTwinkleCounts")
                    if not e.get("applied"):
                        break
            if can_try_breakthrough:
                e = do("starwheel-breakthrough", pid, lambda: cult.run_starwheel_breakthrough_task(
                    client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                    cache_key=f"starwheel-breakthrough:{pid}")
            if reached_limit():
                break
        if "source" in ops:
            for part in ("star", "stage"):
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
        if "badge" in ops:
            yuanhun = raw_pet.get("yuanhun") or {}
            yslots = yuanhun.get("slots") or []
            badge_slot_count = int(yuanhun.get("slotLength") or len(yslots) or 2)
            for slot in range(max(1, badge_slot_count)):
                slot_data = yslots[slot] if slot < len(yslots) and isinstance(yslots[slot], dict) else {}
                job_level = int(slot_data.get("jobLevel") or 0)
                job_max = int(slot_data.get("jobMaxLevel") or 0)
                if job_max <= 0 or job_level < job_max:
                    for _ in range(max_loops_per_op):
                        e = do("badge", pid, lambda s=slot: cult.run_badge_task(
                            client, pid, s, "upgrade", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                            cache_key=f"badge:{pid}:{slot}")
                        if e is None or not e.get("applied"):
                            break
                excl_id = slot_data.get("exclusiveId")
                excl_active = bool(slot_data.get("isActivateExclusive"))
                if (excl_id is None or int(excl_id or 0) > 0) and not excl_active:
                    e = do("badge-activate", pid, lambda s=slot: cult.run_badge_task(
                        client, pid, s, "activate", apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"badge-activate:{pid}:{slot}")
                    if e is None:
                        break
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

        # 专精：未选择时按官方推荐（或可选列表首个）选择，再循环升级。
        raw_prof = raw_pet.get("proficient") or {}
        prof_id = int(raw_prof.get("id") or 0)
        prof_max = int(raw_prof.get("maxPower") or 0)
        if prof_max <= 0:
            prof_max = int(((raw_pet.get("powerBreakdown") or {}).get("maxProficientPower")) or 0)
        if prof_id > 0 or prof_max > 0:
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
                    e = do("proficient-upgrade", pid, lambda: cult.run_proficient_task(
                        client, pid, "upgrade", "normal", None, False, apply=apply,
                        settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"proficient-upgrade:{pid}")
                    if e is None or not e.get("applied"):
                        break
                if reached_limit():
                    break

        # 装备：空槽仅在快照确认唯一空槽且仓库只有一个适配源兽时保守装配；
        # 已装备槽只做升星与突破，不自动吸收仓库源兽或替换已有装备。
        if "equipment" in ops:
            eq_info = raw_pet.get("equipment") or {}
            empty_slots = _empty_equipment_slots(raw_pet)
            candidates = _compatible_equipment_candidates(eq_info)
            equip_define_id = equip_level = 0
            if len(empty_slots) == 1 and len(candidates) == 1:
                cand = candidates[0]
                equip_define_id = int(cand.get("defineId") or 0)
                equip_level = int(cand.get("maxLevel") or ((cand.get("levels") or [0])[0]) or 0)
            if len(empty_slots) == 1 and len(candidates) == 1 and equip_define_id > 0 and equip_level > 0:
                slot_idx = empty_slots[0]
                do("equipment-equip", pid, lambda s=slot_idx, d=equip_define_id, lv=equip_level: cult.run_equipment_task(
                    client, pid, s, "equip", d, lv, apply=apply,
                    settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                    cache_key=f"equipment-equip:{pid}:{slot_idx}:{equip_define_id}:{equip_level}")
                if reached_limit():
                    break
        for slot in _active_equipment_slots(raw_pet):
            for _ in range(max_loops_per_op):
                e = do("equipment-levelup", pid, lambda s=slot: cult.run_equipment_task(
                    client, pid, s, "levelup", None, None, apply=apply,
                    settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                    cache_key=f"equipment-levelup:{pid}:{slot}")
                if e is None or not e.get("applied"):
                    break
            if reached_limit():
                break
            do("equipment-breakthrough", pid, lambda s=slot: cult.run_equipment_task(
                client, pid, s, "breakthrough", None, None, apply=apply,
                settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                cache_key=f"equipment-breakthrough:{pid}:{slot}")
            if reached_limit():
                break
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
                    before_power = cur_power
                    e = do("talent", pid, lambda: cult.run_talent_task(
                        client, pid, apply=apply, settle_seconds=settle_seconds, timeout_ms=timeout_ms),
                        cache_key=f"talent:{pid}")
                    if e is None or not e.get("applied"):
                        break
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
               pet_action_cap: int = 0,
               progress=None, checkpoint=None, should_stop=None) -> dict:
    """复用同一登录会话连续执行多轮“实时扫描 → 帕累托前沿 → 培养”。

    max_rounds=1 保持单轮行为；max_rounds=0 表示直到某轮没有实际写入（材料耗尽/
    培养完毕/全部被阻断）或达到动作上限，最多 20 轮。轮间共享 blocked_cache，
    同一会话内重复遇到的材料不足/已满级等阻断不再重复调用接口探测。
    progress(entry) 在每个动作后实时回调；checkpoint(partial) 在每个动作后保存
    可恢复的部分结果；should_stop() 在动作边界检查终止信号。
    """
    if max_rounds < 0:
        raise ValueError("max_rounds 不能小于 0")
    if max_actions <= 0:
        raise ValueError("max_actions 必须大于 0")
    if pet_action_cap < 0:
        raise ValueError("pet_action_cap 不能小于 0")
    talent_target = DEFAULT_TALENT_TARGET if talent_target is None else int(talent_target)
    if talent_target <= 0:
        raise ValueError("talent_target 必须大于 0")
    hard_round_cap = max_rounds if max_rounds > 0 else 20
    blocked_cache: dict[str, str] = {}
    combined_actions: list = []
    round_summaries: list[dict] = []
    stop_reasons: list[str] = []
    total_actions = 0
    total_skipped = 0
    last_res: dict = {}
    collected_at = ""
    interrupted = False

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
            "skippedBlocked": total_skipped,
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
        state = client.eval(scan.build_scan_js(eras, 0))
        state["schema"] = "aoqi-cultivation-state/1"
        state["collectedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        collected_at = state["collectedAt"]
        freshness = pareto.state_freshness(state, max_scan_age_minutes)
        if freshness.get("stale"):
            raise RuntimeError(
                f"实时扫描结果时间戳异常（{freshness.get('reason') or '已过期'}），"
                "拒绝使用可能过期的培养状态")
        remaining = max_actions - total_actions
        if remaining <= 0:
            stop_reasons = merge_stop_reasons(stop_reasons, [f"达到动作上限 {max_actions}"])
            break
        current_actions: list = []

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
                       progress=progress, should_stop=should_stop,
                       on_action=_on_action if checkpoint else None)
        last_res = res
        round_actions = int(res.get("actionCount") or 0)
        round_skipped = int(res.get("skippedBlocked") or 0)
        total_actions += round_actions
        total_skipped += round_skipped
        combined_actions.extend(current_actions)
        round_summaries.append({
            "round": round_index,
            "collectedAt": state["collectedAt"],
            "frontierCount": res.get("frontierCount", 0),
            "actionCount": round_actions,
            "attemptCount": len(current_actions),
            "skippedBlocked": round_skipped,
            "skippedByOp": res.get("skippedByOp") or {},
            "stopReasons": res.get("stopReasons") or [],
            "interrupted": bool(res.get("interrupted")),
        })
        stop_reasons = merge_stop_reasons(stop_reasons, res.get("stopReasons"))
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
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"结果输出路径（默认 {DEFAULT_OUT}；建议放仓库外）")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
        write_json_atomic(args.out, data)

    try:
        with client:
            res = run_rounds(client, cult, pareto, scan, eras, apply=args.apply,
                             settle_seconds=args.settle, timeout_ms=args.timeout_ms,
                             max_actions=args.max_actions, talent_target=args.talent_target,
                             max_loops_per_op=args.max_loops_per_op,
                             max_scan_age_minutes=args.max_scan_age_minutes,
                             max_rounds=args.rounds, pet_ids=pet_ids,
                             pet_action_cap=args.pet_action_cap,
                             progress=_progress, checkpoint=_checkpoint,
                             should_stop=lambda: bool(stop_flag["requested"]))
    except (RuntimeError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    res["checkpoint"] = False
    res["elapsedSec"] = round(time.monotonic() - started, 2)
    res["checkpointsWritten"] = checkpoint_counter["n"]
    out_path = os.path.abspath(args.out)
    write_json_atomic(out_path, res)
    print(json.dumps({"frontierCount": res["frontierCount"], "actionCount": res["actionCount"],
                      "skippedBlocked": res.get("skippedBlocked", 0),
                      "roundCount": res.get("roundCount", 0),
                      "interrupted": bool(res.get("interrupted")),
                      "elapsedSec": res["elapsedSec"], "out": out_path}, ensure_ascii=False))
    return 130 if res.get("interrupted") else 0


if __name__ == "__main__":
    raise SystemExit(main())
