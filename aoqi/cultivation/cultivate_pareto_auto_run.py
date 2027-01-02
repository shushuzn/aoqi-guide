# -*- coding: utf-8 -*-
"""帕累托自动培养主循环与 CLI 编排（从 cultivate_pareto_auto.py 拆出）。"""
from __future__ import annotations

from . import cultivate_pareto_auto as _core
from .cultivate_pareto_auto import (
    BLOCK_BASE_ORDER,
    CULTIVATE,
    CULTIVATION_SCAN,
    DEFAULT_BLOCKED_CACHE_TTL_HOURS,
    DEFAULT_TALENT_TARGET,
    POLICY,
    REPO,
    WRITE_UTILS,
    CultivationInterrupted,
    _active_equipment_slots,
    _apply_balance_delta,
    _badge_actions_in_priority_order,
    _badge_activate_preflight_reason,
    _badge_upgrade_preflight_reason,
    _balance_hash,
    _balance_value,
    _block_scores,
    _compatible_equipment_candidates,
    _equipment_breakthrough_preflight_reason,
    _equipment_level_preflight_reason,
    _equipment_slot_data,
    _equipment_targets_from_snapshot,
    _mark_next_starwheel_slot_lighted,
    _merge_scan_states,
    _scan_js,
    _slot_action_scores,
    _source_parts_in_priority_order,
    _source_preflight_reason,
    _stargod_level_cost,
    _stargod_slot_scores,
    _stargod_slot_usable,
    _stargod_step_costs,
    _starwheel_preflight_reason,
    _talent_gold_cost,
    allocate_action_caps,
    build_parser,
    choose_proficient_id,
    choose_twinkle_chains,
    classify_block_error,
    compact_result,
    cultivate_pareto,
    filter_blocked_cache,
    is_cacheable_block_error,
    json,
    load_blocked_cache,
    merge_stop_reasons,
    os,
    save_blocked_cache,
    signal,
    snapshot_twinkle_meta,
    stargod_slots_from_snapshot,
    sys,
    time,
    write_json_atomic,
)

_CORE_EXPORTS = ['BLOCK_BASE_ORDER', 'CULTIVATE', 'CULTIVATION_SCAN', 'CultivationInterrupted', 'DEFAULT_BLOCKED_CACHE_TTL_HOURS', 'DEFAULT_TALENT_TARGET', 'POLICY', 'REPO', 'WRITE_UTILS', '_active_equipment_slots', '_apply_balance_delta', '_badge_actions_in_priority_order', '_badge_activate_preflight_reason', '_badge_upgrade_preflight_reason', '_balance_hash', '_balance_value', '_block_scores', '_compatible_equipment_candidates', '_equipment_breakthrough_preflight_reason', '_equipment_level_preflight_reason', '_equipment_slot_data', '_equipment_targets_from_snapshot', '_mark_next_starwheel_slot_lighted', '_merge_scan_states', '_scan_js', '_slot_action_scores', '_source_parts_in_priority_order', '_source_preflight_reason', '_stargod_level_cost', '_stargod_slot_scores', '_stargod_slot_usable', '_stargod_step_costs', '_starwheel_preflight_reason', '_talent_gold_cost', 'allocate_action_caps', 'build_parser', 'choose_proficient_id', 'choose_twinkle_chains', 'classify_block_error', 'compact_result', 'cultivate_pareto', 'filter_blocked_cache', 'is_cacheable_block_error', 'json', 'load_blocked_cache', 'merge_stop_reasons', 'os', 'save_blocked_cache', 'signal', 'snapshot_twinkle_meta', 'stargod_slots_from_snapshot', 'sys', 'time', 'write_json_atomic']  # noqa: F841


def _sync_core_bindings():
    for _name in _CORE_EXPORTS:
        globals()[_name] = getattr(_core, _name)


def _init_run_auto_context(pareto, state, pet_ids, priority_pet_ids, log,
                           blocked_cache, talent_target, pet_action_cap,
                           max_actions, max_attempts):
    """初始化自动培养上下文并返回循环所需状态元组。"""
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
    return (actions_log, blocked_cache, talent_target, pet_action_cap, frontier,
            raw_pets, balances, preflight_blocks, preflight_skipped, pet_caps,
            stop_reasons, action_count, attempt_count, attempt_limit,
            attempt_limit_recorded, skipped_blocked, skipped_by_op, limit_recorded,
            pet_start_count, active_pet_id)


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
    _sync_core_bindings()
    (actions_log, blocked_cache, talent_target, pet_action_cap, frontier, raw_pets,
     balances, preflight_blocks, preflight_skipped, pet_caps, stop_reasons,
     action_count, attempt_count, attempt_limit, attempt_limit_recorded,
     skipped_blocked, skipped_by_op, limit_recorded, pet_start_count,
     active_pet_id) = _init_run_auto_context(
        pareto, state, pet_ids, priority_pet_ids, log, blocked_cache,
        talent_target, pet_action_cap, max_actions, max_attempts)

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
                # 金币天赋为随机重随；放在确定性培养之后。未达到目标值前不因单次回退/持平停止，
                # 持续重随直到达到 talent_target、金币不足或服务端今日次数上限。
                if "talent" in ops:
                    blocked_cache.pop(f"talent:{pid}", None)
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
                            # 未达到目标前，回退或持平都不停止，继续重随直至目标/金币/今日次数上限。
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
    _sync_core_bindings()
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


def main(argv: list[str] | None = None) -> int:
    _sync_core_bindings()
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
    cult = CULTIVATE
    pareto = cultivate_pareto
    scan = CULTIVATION_SCAN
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


