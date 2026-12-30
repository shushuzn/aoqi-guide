#!/usr/bin/env python3
"""基于账号实际源兽神觉状态，对神源兽任选候选做多目标帕累托选择。

输入是 `scripts/aoqi-source-scan.py` 生成的本地 `aoqi-source-state.json`。算法只读
账号当前源兽等级/阶数/已装备状态与候选池，不读取攻略推荐表：

1. 同名神源兽只用于升阶；按游戏规则，1→2、2→3、3→4、5→6、6→7 需要同名神源兽，
   4→5 消耗潜能果 + 神觉水晶，不需要同名源兽；已满阶不再提升。
2. 对每个候选源兽，找出所有装备同名源兽且下一阶可被推进的精灵，构造多目标向量：
   下一阶即时战力增量、可受益精灵最高当前战力、背包可受益精灵最高战力、
   可受益精灵数、剩余同名源兽升阶缺口、下一阶是否无需神觉水晶。
3. 求非支配解集（帕累托前沿），再在 fronts 内按“主力战力优先”的字典序做推荐；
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
    spec = importlib.util.spec_from_file_location("aoqi_write_utils_for_aoqi_source_pareto", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


WRITE_UTILS = _load_write_utils()
REPO = os.path.dirname(HERE)
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-source-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-source-pareto.json")

# 1->2、2->3、3->4、5->6、6->7 需要同名神源兽；4->5 走潜能果 + 神觉水晶。
SOURCE_STAGE_TRANSITIONS = (1, 2, 3, 5, 6)

OBJECTIVES = (
    ("immediate_power_gain", "下一阶即时战力增量（按可受益精灵取其下一阶增量最大值）"),
    ("priority_power", "可受益精灵中的最高当前战力"),
    ("pack_priority_power", "背包内可受益精灵中的最高当前战力"),
    ("eligible_count", "可被同名源兽推进下一阶段的精灵数"),
    ("remaining_source_steps", "这些精灵仍可用同名源兽推进的总阶段数"),
    ("crystal_free_next", "存在无需神觉水晶的下一阶（1-3阶）"),
)


def stage_needs_same_source(stage: int, max_stage: int) -> bool:
    return 1 <= stage < max_stage and stage in SOURCE_STAGE_TRANSITIONS


def remaining_source_steps(stage: int, max_stage: int) -> int:
    if stage >= max_stage:
        return 0
    return sum(1 for cur in range(stage, max_stage) if cur in SOURCE_STAGE_TRANSITIONS)


def next_step_needs_crystal(stage: int) -> bool:
    return stage in (5, 6)


def _slot_for_candidate(pet: dict, define_id: int):
    for slot in pet.get("slots") or []:
        try:
            if int(slot.get("defineId") or 0) == int(define_id):
                return slot
        except (TypeError, ValueError):
            continue
    return None


def select_candidates(state: dict, candidate_count: int | None) -> list[dict]:
    items = [it for it in state.get("items") or [] if int(it.get("isOnline") or 0) != 0]
    if candidate_count is not None:
        if candidate_count <= 0:
            raise ValueError("--candidate-count 必须为正整数")
        if candidate_count > len(items):
            raise ValueError(f"候选数量 {candidate_count} 超过在线源兽条目数 {len(items)}")
        items = items[:candidate_count]
    return items


def build_records(state: dict, candidates: list[dict]) -> list[dict]:
    pets = state.get("pets") or []
    records = []
    for cand in candidates:
        define_id = int(cand.get("defineId") or 0)
        eligible = []
        for pet in pets:
            slot = _slot_for_candidate(pet, define_id)
            if slot is None:
                continue
            try:
                stage = int(slot.get("stageLevel") or 0)
                max_stage = int(slot.get("maxStageLevel") or 0)
            except (TypeError, ValueError):
                continue
            if not stage_needs_same_source(stage, max_stage):
                continue
            gain = slot.get("stageNextPowerGain")
            try:
                gain = int(gain) if gain is not None else 0
            except (TypeError, ValueError):
                gain = 0
            eligible.append({
                "raceId": pet.get("raceId"),
                "name": pet.get("name"),
                "power": int(pet.get("power") or 0),
                "bag": pet.get("bag") or "",
                "stageLevel": stage,
                "maxStageLevel": max_stage,
                "nextStagePowerGain": gain,
                "nextStepNeedsCrystal": next_step_needs_crystal(stage),
                "remainingSourceSteps": remaining_source_steps(stage, max_stage),
            })
        eligible.sort(key=lambda x: (-x["power"], -x["remainingSourceSteps"], str(x.get("raceId"))))
        pack_eligible = [x for x in eligible if x["bag"] == "pack"]
        immediate = max((x["nextStagePowerGain"] for x in eligible), default=0)
        objectives = {
            "immediate_power_gain": immediate,
            "priority_power": max((x["power"] for x in eligible), default=0),
            "pack_priority_power": max((x["power"] for x in pack_eligible), default=0),
            "eligible_count": len(eligible),
            "remaining_source_steps": sum(x["remainingSourceSteps"] for x in eligible),
            "crystal_free_next": 1 if any(not x["nextStepNeedsCrystal"] for x in eligible) else 0,
        }
        records.append({
            "defineId": define_id,
            "name": str(cand.get("name") or ""),
            "objectives": objectives,
            "best_pet": eligible[0] if eligible else None,
            "eligible_pets": eligible,
        })
    return records


def dominates(a: dict, b: dict) -> bool:
    """b 是否严格支配 a：所有目标不差且至少一个更好。"""
    keys = [k for k, _ in OBJECTIVES]
    va = [a["objectives"][k] for k in keys]
    vb = [b["objectives"][k] for k in keys]
    return all(y >= x for x, y in zip(va, vb)) and any(y > x for x, y in zip(va, vb))


def pareto_frontier(records: list[dict]) -> list[dict]:
    frontier = []
    for rec in records:
        if not any(other is not rec and dominates(rec, other) for other in records):
            frontier.append(rec)
    return sort_records(frontier)


def sort_records(records: list[dict]) -> list[dict]:
    def key(rec: dict):
        o = rec["objectives"]
        return (
            -o["immediate_power_gain"],
            -o["priority_power"],
            -o["pack_priority_power"],
            -o["eligible_count"],
            -o["remaining_source_steps"],
            -o["crystal_free_next"],
            int(rec.get("defineId") or 0),
        )

    return sorted(records, key=key)


def pick_recommendation(frontier: list[dict]) -> dict | None:
    if not frontier:
        return None
    ranked = sort_records(frontier)
    best = ranked[0]
    if not best["objectives"]["immediate_power_gain"]:
        return None
    return best


def analyze(state: dict, candidate_count: int | None) -> dict:
    candidates = select_candidates(state, candidate_count)
    records = build_records(state, candidates)
    frontier = pareto_frontier(records)
    recommendation = pick_recommendation(frontier)
    eval_ids = sorted({int(r["defineId"]) for r in records})
    return {
        "schema": "aoqi-source-pareto/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stateCollectedAt": state.get("collectedAt"),
        "stateEras": state.get("eras"),
        "candidatePool": {
            "source": "aoqi-source-state.json items 在线项（按配置顺序）",
            "candidateCount": len(candidates),
            "firstDefineId": int(candidates[0]["defineId"]) if candidates else None,
            "lastDefineId": int(candidates[-1]["defineId"]) if candidates else None,
        },
        "objectives": [{"key": k, "description": desc, "direction": "maximize"} for k, desc in OBJECTIVES],
        "stageRule": {
            "sameSourceTransitions": list(SOURCE_STAGE_TRANSITIONS),
            "noSameSourceTransition": [4],
            "note": "4→5 消耗潜能果+神觉水晶，不需要同名神源兽；同名源兽只推进 1→2、2→3、3→4、5→6、6→7",
        },
        "evaluatedCount": len(records),
        "eligibleCandidateCount": sum(1 for r in records if r["objectives"]["immediate_power_gain"] > 0),
        "frontier": frontier,
        "recommendation": recommendation,
        "allRecords": sorted(records, key=lambda r: (-r["objectives"]["priority_power"], int(r["defineId"]))),
        "evaluatedDefineIds": eval_ids,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="基于账号源兽状态计算神源兽任选帕累托前沿与推荐")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"aoqi-source-state.json 路径（默认 {DEFAULT_STATE}）")
    ap.add_argument("--candidate-count", type=int, default=None,
                    help="取在线源兽配置前 N 项作为候选池（如活动写 68 种时传 68；省略为全部在线项）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；必须放仓库外）")
    args = ap.parse_args(argv)

    try:
        state = WRITE_UTILS.load_json_file(os.path.abspath(args.state), label="源兽状态文件")
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    try:
        result = analyze(state, args.candidate_count)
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