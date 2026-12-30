#!/usr/bin/env python3
"""基于账号实际星神槽位状态，对红色星神任选候选做多目标帕累托选择。

输入是 `scripts/aoqi-stargod-scan.py` 生成的本地 `aoqi-stargod-state.json`。算法只读
账号当前普通星神槽位 / 万变槽位、官方推荐红星、背包装备库存与候选池，不读取攻略结论：

1. 普通红星只能装备到普通槽，不能装备到万变格；已装备同类星神时，只能替换同类槽；
   当前没有该类型时，可替换任意低品质普通槽或放入空槽；职业排除与唯一限制同样生效。
2. 替换已有星神时沿用该槽当前等级，空槽新装为 1 级；星神战力只由品质与等级决定
   （数值来自游戏 `stargodconfig.json` 的等级战力表）。
3. 对每个候选构造多目标向量：
   - 可受益精灵最高当前战力；
   - 最高战力可受益精灵的即时星神战力增量；
   - 背包内可受益精灵最高当前战力；
   - 扣除已有库存后的官方推荐红星缺口数；
   - 账号内任意可受益槽位的即时战力增量最大值；
   - 扣除已有库存后的实际可提升普通槽数；
   - 可受益精灵数。
4. 求非支配解集（帕累托前沿），再在前沿内按上述目标顺序做字典序 tie-break；
   输出只写本地文件，账号数据与具体结果不入库。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_write_utils():
    path = os.path.join(HERE, "aoqi-write-utils.py")
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_stargod_pareto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_policy():
    path = os.path.join(HERE, "aoqi-cultivation-policy.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivation_policy_for_stargod_pareto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
POLICY = _load_policy()
REPO = os.path.dirname(HERE)
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-stargod-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-stargod-pareto.json")

# 游戏配置 stargodconfig.json 的等级战力表：同一品质下所有星神共用，等级 1..8。
POWER_BY_QUALITY = POLICY.STARGOD_POWER_BY_QUALITY
CHANGEABLE_TYPES = (24, 25)

OBJECTIVES = (
    ("priority_power", "可受益精灵中的最高当前战力"),
    ("priority_immediate_gain", "最高战力可受益精灵的即时星神战力增量（替换继承槽位等级，空槽 1 级）"),
    ("pack_priority_power", "背包内可受益精灵中的最高当前战力"),
    ("recommended_missing_gaps", "扣除背包已有同候选库存后的官方推荐红星缺口精灵数"),
    ("immediate_power_gain", "账号内任意可受益槽位的即时星神战力增量最大值"),
    ("eligible_slot_gaps", "扣除背包已有同候选库存后的实际可提升普通槽数"),
    ("eligible_pet_count", "可受益精灵数"),
)


def battle_power(quality: int, level: int) -> int:
    table = POWER_BY_QUALITY.get(int(quality or 0))
    if not table:
        return 0
    idx = max(0, min(len(table), int(level or 1)) - 1)
    return table[idx]


def item_changeable(item: dict) -> bool:
    type_id = int(item.get("starGodType") or 0)
    return bool(item.get("changeable")) or type_id in CHANGEABLE_TYPES


def candidate_pool(state: dict) -> list[dict]:
    pool = []
    for it in state.get("items") or []:
        if int(it.get("quality") or 0) != 6:
            continue
        if item_changeable(it) or bool(it.get("limited")):
            continue
        pool.append(it)
    pool.sort(key=lambda x: int(x.get("id") or 0))
    return pool


def select_candidates(state: dict, candidate_count: int | None, candidate_ids: list[int] | None) -> list[dict]:
    pool = candidate_pool(state)
    if candidate_ids:
        by_id = {int(it.get("id") or 0): it for it in pool}
        selected = []
        for cid in candidate_ids:
            if cid not in by_id:
                raise ValueError(f"候选 {cid} 不在账号状态文件记录的红色星神候选池内")
            if by_id[cid] not in selected:
                selected.append(by_id[cid])
        return selected
    if candidate_count is not None:
        if candidate_count <= 0:
            raise ValueError("--candidate-count 必须为正整数")
        if candidate_count > len(pool):
            raise ValueError(f"候选数量 {candidate_count} 超过红色星神候选池条目数 {len(pool)}")
        return pool[:candidate_count]
    return pool


def _items_by_id(state: dict) -> dict[int, dict]:
    out = {}
    for it in state.get("items") or []:
        try:
            out[int(it.get("id") or 0)] = it
        except (TypeError, ValueError):
            continue
    return out


def _slot_quality(slot: dict, items: dict[int, dict]) -> int:
    try:
        q = int(slot.get("quality") or 0)
    except (TypeError, ValueError):
        q = 0
    if q:
        return q
    item = items.get(int(slot.get("defineId") or 0))
    return int(item.get("quality") or 0) if item else 0


def _normal_slots(pet: dict) -> list[dict]:
    return [s for s in pet.get("slots") or [] if not s.get("changeable")]


def _pet_types(pet: dict, items: dict[int, dict]) -> set[int]:
    types = set()
    for slot in _normal_slots(pet):
        if int(slot.get("state") or 0) != 1:
            continue
        item = items.get(int(slot.get("defineId") or 0))
        if item:
            types.add(int(item.get("starGodType") or 0))
    return types


def _job_allowed(pet: dict, type_id: int, type_restrictions: dict) -> bool:
    info = type_restrictions.get(str(type_id)) or {}
    excluded = {int(x) for x in info.get("limitJobExclusion") or []}
    jobs = {int(x) for x in pet.get("jobs") or [] if int(x or 0) > 0}
    return not (jobs & excluded)


def _unique_blocked(pet: dict, cand_id: int) -> bool:
    try:
        return cand_id in {int(x) for x in pet.get("starGodUniquePack") or []}
    except (TypeError, ValueError):
        return False


def _slot_target(pet: dict, slot: dict, cand: dict, items: dict[int, dict]) -> dict | None:
    state = int(slot.get("state") or 0)
    cand_q = int(cand.get("quality") or 6)
    if state == 0:
        level = 1
        cur_q = 0
        cur_power = 0
        kind = "fill"
        new_power = battle_power(cand_q, level)
    else:
        cur_item = items.get(int(slot.get("defineId") or 0))
        cur_q = _slot_quality(slot, items)
        if cur_q >= cand_q:
            return None
        level = int(slot.get("level") or 1)
        cur_power = battle_power(cur_q, level)
        new_power = battle_power(cand_q, level)
        kind = "replace"
        if not cur_item and cur_q == 0:
            return None
    gain = new_power - cur_power
    if gain <= 0:
        return None
    return {
        "index": int(slot.get("index") or 0),
        "kind": kind,
        "state": state,
        "defineId": int(slot.get("defineId") or 0),
        "currentQuality": cur_q,
        "currentLevel": int(slot.get("level") or 0) if state else 0,
        "newLevel": level,
        "currentPower": cur_power,
        "newPower": new_power,
        "immediateGain": gain,
    }


def _eligible_targets(pet: dict, cand: dict, items: dict[int, dict]) -> list[dict]:
    cand_type = int(cand.get("starGodType") or 0)
    slots = _normal_slots(pet)
    present_types = _pet_types(pet, items)
    targets = []
    for slot in slots:
        slot_state = int(slot.get("state") or 0)
        if cand_type in present_types:
            if slot_state == 0:
                continue
            slot_item = items.get(int(slot.get("defineId") or 0))
            slot_type = int(slot_item.get("starGodType") or 0) if slot_item else 0
            if slot_type != cand_type:
                continue
        target = _slot_target(pet, slot, cand, items)
        if target:
            targets.append(target)
    targets.sort(key=lambda t: (-t["immediateGain"], t["state"] == 0, t["index"]))
    return targets


def _has_red(pet: dict, cand_id: int, items: dict[int, dict]) -> bool:
    for slot in _normal_slots(pet):
        if int(slot.get("state") or 0) != 1:
            continue
        if int(slot.get("defineId") or 0) == cand_id and _slot_quality(slot, items) >= 6:
            return True
    return False


def build_records(state: dict, candidates: list[dict]) -> list[dict]:
    pets = state.get("pets") or []
    items = _items_by_id(state)
    restrictions = state.get("typeRestrictions") or {}
    inventory = {int(k): int(v or 0) for k, v in (state.get("inventory") or {}).items()}
    records = []
    for cand in candidates:
        cand_id = int(cand.get("id") or 0)
        cand_type = int(cand.get("starGodType") or 0)
        stock = inventory.get(cand_id, 0)
        type_info = restrictions.get(str(cand_type)) or {}
        eligible_pets = []
        rec_missing_pets = []
        for pet in pets:
            if not _job_allowed(pet, cand_type, restrictions) or _unique_blocked(pet, cand_id):
                continue
            targets = _eligible_targets(pet, cand, items)
            if not targets:
                continue
            best = targets[0]
            entry = {
                "raceId": pet.get("raceId"),
                "name": pet.get("name"),
                "power": int(pet.get("power") or 0),
                "bag": pet.get("bag") or "",
                "jobs": pet.get("jobs") or [],
                "immediateGain": best["immediateGain"],
                "bestTarget": best,
                "eligibleSlotCount": len(targets),
            }
            eligible_pets.append(entry)
            rec_ids = {int(x) for x in pet.get("recommendedRed") or []}
            if cand_id in rec_ids and not _has_red(pet, cand_id, items):
                rec_missing_pets.append(entry)
        eligible_pets.sort(key=lambda x: (-x["power"], -x["immediateGain"], str(x.get("raceId"))))
        rec_missing_pets.sort(key=lambda x: (-x["power"], str(x.get("raceId"))))
        pack_eligible = [x for x in eligible_pets if x["bag"] == "pack"]
        rec_missing = len(rec_missing_pets)
        slot_count = sum(x["eligibleSlotCount"] for x in eligible_pets)
        objectives = {
            "priority_power": max((x["power"] for x in eligible_pets), default=0),
            "priority_immediate_gain": eligible_pets[0]["immediateGain"] if eligible_pets else 0,
            "pack_priority_power": max((x["power"] for x in pack_eligible), default=0),
            "recommended_missing_gaps": max(rec_missing - stock, 0),
            "immediate_power_gain": max((x["immediateGain"] for x in eligible_pets), default=0),
            "eligible_slot_gaps": max(slot_count - stock, 0),
            "eligible_pet_count": len(eligible_pets),
        }
        records.append({
            "defineId": cand_id,
            "name": str(cand.get("name") or ""),
            "quality": int(cand.get("quality") or 0),
            "starGodType": cand_type,
            "typeName": str(type_info.get("name") or ""),
            "inventoryQuantity": stock,
            "recommendedMissingCount": rec_missing,
            "eligibleSlotCount": slot_count,
            "objectives": objectives,
            "best_pet": eligible_pets[0] if eligible_pets else None,
            "recommended_missing_pets": rec_missing_pets,
            "eligible_pets": eligible_pets,
        })
    return records


def dominates(a: dict, b: dict) -> bool:
    """b 是否严格支配 a：所有目标不差且至少一个更好。"""
    keys = [k for k, _ in OBJECTIVES]
    va = [a["objectives"][k] for k in keys]
    vb = [b["objectives"][k] for k in keys]
    return all(y >= x for x, y in zip(va, vb)) and any(y > x for x, y in zip(va, vb))


def sort_records(records: list[dict]) -> list[dict]:
    def key(rec: dict):
        o = rec["objectives"]
        return (
            -o["priority_power"],
            -o["priority_immediate_gain"],
            -o["pack_priority_power"],
            -o["recommended_missing_gaps"],
            -o["immediate_power_gain"],
            -o["eligible_slot_gaps"],
            -o["eligible_pet_count"],
            int(rec.get("defineId") or 0),
        )

    return sorted(records, key=key)


def pareto_frontier(records: list[dict]) -> list[dict]:
    frontier = []
    for rec in records:
        if not any(other is not rec and dominates(rec, other) for other in records):
            frontier.append(rec)
    return sort_records(frontier)


def pick_recommendation(frontier: list[dict]) -> dict | None:
    if not frontier:
        return None
    best = sort_records(frontier)[0]
    if not best["objectives"]["priority_immediate_gain"]:
        return None
    return best


def analyze(state: dict, candidate_count: int | None = None, candidate_ids: list[int] | None = None) -> dict:
    candidates = select_candidates(state, candidate_count, candidate_ids)
    records = build_records(state, candidates)
    frontier = pareto_frontier(records)
    recommendation = pick_recommendation(frontier)
    return {
        "schema": "aoqi-stargod-pareto/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stateCollectedAt": state.get("collectedAt"),
        "stateEras": state.get("eras"),
        "candidatePool": {
            "source": "aoqi-stargod-state.json 非限定普通红星（按 defineId 排序）",
            "candidateCount": len(candidates),
            "firstDefineId": int(candidates[0]["id"]) if candidates else None,
            "lastDefineId": int(candidates[-1]["id"]) if candidates else None,
        },
        "objectives": [{"key": k, "description": desc, "direction": "maximize"} for k, desc in OBJECTIVES],
        "powerRule": {
            "byQuality": {str(q): list(v) for q, v in POWER_BY_QUALITY.items()},
            "replacementInheritsSlotLevel": True,
            "emptySlotLevel": 1,
            "changeableSlotIgnored": True,
        },
        "equipRule": {
            "sameTypeOnlyWhenTypePresent": True,
            "emptySlotFill": True,
            "jobExclusionChecked": True,
            "uniquePackChecked": True,
        },
        "evaluatedCount": len(records),
        "eligibleCandidateCount": sum(1 for r in records if r["objectives"]["priority_immediate_gain"] > 0),
        "frontier": frontier,
        "recommendation": recommendation,
        "allRecords": sort_records(records),
    }


def parse_candidate_ids(value: str | None) -> list[int] | None:
    if not value:
        return None
    out = []
    for part in value.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))
        except ValueError as exc:
            raise ValueError(f"--candidate-ids 含非整数项：{part}") from exc
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="基于账号星神槽位状态计算红色星神任选帕累托前沿与推荐")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"aoqi-stargod-state.json 路径（默认 {DEFAULT_STATE}）")
    ap.add_argument("--candidate-count", type=int, default=None,
                    help="取红色星神候选池前 N 项（按 defineId 排序；省略为全部非限定普通红星）")
    ap.add_argument("--candidate-ids", default=None,
                    help="显式指定候选 defineId，逗号分隔（与 --candidate-count 互斥）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    args = ap.parse_args(argv)

    if args.candidate_count is not None and args.candidate_ids:
        print("错误：--candidate-count 与 --candidate-ids 不能同时使用", file=sys.stderr)
        return 2
    with open(os.path.abspath(args.state), "r", encoding="utf-8") as fh:
        state = json.load(fh)
    try:
        result = analyze(state, args.candidate_count, parse_candidate_ids(args.candidate_ids))
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        out_path = WRITE_UTILS.assert_outside_repo(args.out, label="--out", repo_root=REPO)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    WRITE_UTILS.atomic_write_json(out_path, result, indent=1)
    rec = result.get("recommendation")
    print(json.dumps({
        "out": out_path,
        "frontier": [{"defineId": r["defineId"], "name": r["name"], "objectives": r["objectives"]}
                     for r in result.get("frontier") or []],
        "recommendation": None if not rec else {
            "defineId": rec["defineId"],
            "name": rec["name"],
            "bestPet": rec.get("best_pet"),
            "objectives": rec["objectives"],
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())