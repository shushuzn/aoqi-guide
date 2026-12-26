#!/usr/bin/env python3
"""基于账号实际培养状态计算精灵培养的帕累托前沿与下一步预览。

输入是 `scripts/aoqi-cultivation-scan.py` 生成的本地培养状态 JSON。只读账号快照，
不调用写接口、不读取攻略推荐；按以下最大化目标求非支配解集：

1. current_power：精灵当前战力；
2. power_gap：powerBreakdown 中各子系统最大战力减当前战力之和；
3. subsystem_gap：未点亮星轮星迹 + 源兽神觉剩余阶数 + 未觉醒元魂专属数。

先求帕累托前沿，再在前沿内按“主力战力优先”的字典序推荐；同时列出每只前沿精灵
可由 `aoqi-cultivate.py` 只读预览的下一步动作命令，默认不执行写入。
"""
from __future__ import annotations

import argparse
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DEFAULT_STATE = os.path.join(os.path.dirname(REPO), "aoqi-cultivation-state.json")
DEFAULT_OUT = os.path.join(os.path.dirname(REPO), "aoqi-cultivate-pareto.json")

OBJECTIVES = (
    ("current_power", "精灵当前战力"),
    ("power_gap", "powerBreakdown 中可量化子系统剩余战力空间之和"),
    ("subsystem_gap", "未点亮星轮星迹 + 源兽神觉剩余阶数 + 未觉醒元魂专属数"),
)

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


def analyze_pet(pet: dict) -> dict:
    power = _int(pet.get("power"))
    pb = pet.get("powerBreakdown") or {}
    power_gap = 0
    gaps = {}
    for cur_key, max_key in BREAKDOWN_GAP_FIELDS:
        gap = max(0, _int(pb.get(max_key)) - _int(pb.get(cur_key)))
        gaps[cur_key] = gap
        power_gap += gap

    ast = pet.get("astrolabe") or {}
    unlit = max(0, _int(ast.get("slotCount")) - _int(ast.get("lightedCount")))
    source_stage_gap = 0
    for slot in (pet.get("sourceBeast") or {}).get("slots") or []:
        source_stage_gap += max(0, _int(slot.get("maxStageLevel")) - _int(slot.get("stageLevel")))
    inactive_yuanhun = sum(
        1 for slot in (pet.get("yuanhun") or {}).get("slots") or []
        if _int(slot.get("exclusiveId")) > 0 and not bool(slot.get("isActivateExclusive"))
    )
    subsystem_gap = unlit + source_stage_gap + inactive_yuanhun

    actions = []
    pid = _int(pet.get("id"))
    if gaps["levelPower"] > 0:
        actions.append({
            "op": "levelup", "args": ["--type", "max"], "reason": f"等级战力缺口 {gaps['levelPower']}",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op levelup --type max",
        })
    if gaps["giftPower"] > 0:
        actions.append({
            "op": "talent", "args": [], "reason": f"天赋战力缺口 {gaps['giftPower']}",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op talent",
        })
    if gaps["stargodPower"] > 0:
        slots = (pet.get("stargod") or {}).get("slots") or []
        target = None
        for slot in slots:
            if _int(slot.get("state")) == 1:
                if target is None or _int(slot.get("level")) < _int(target.get("level")):
                    target = slot
        if target is not None:
            idx = _int(target.get("index"))
            actions.append({
                "op": "stargod", "args": ["--slot", str(idx), "--stargod-mode", "step"],
                "reason": f"星神战力缺口 {gaps['stargodPower']}，最低槽位等级 {_int(target.get('level'))}",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op stargod --slot {idx} --stargod-mode step",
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
        })
    if source_stage_gap > 0:
        actions.append({
            "op": "source", "args": ["--source-part", "stage", "--source-mode", "max"],
            "reason": f"源兽神觉剩余 {source_stage_gap} 阶",
            "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op source --source-part stage --source-mode max",
        })
    for idx, slot in enumerate((pet.get("yuanhun") or {}).get("slots") or []):
        if _int(slot.get("exclusiveId")) > 0 and not bool(slot.get("isActivateExclusive")):
            actions.append({
                "op": "badge", "args": ["--slot", str(idx), "--badge-action", "activate"],
                "reason": f"元魂专属 {slot.get('exclusiveId')} 未觉醒",
                "command": f"python3 scripts/aoqi-cultivate.py --pet {pid} --op badge --slot {idx} --badge-action activate",
            })

    return {
        "petId": pid,
        "raceId": _int(pet.get("raceId")),
        "name": str(pet.get("name") or ""),
        "bag": str(pet.get("bag") or ""),
        "level": _int(pet.get("level")),
        "objectives": {
            "current_power": power,
            "power_gap": power_gap,
            "subsystem_gap": subsystem_gap,
        },
        "details": {
            "powerGaps": gaps,
            "astrolabeUnlit": unlit,
            "sourceStageGap": source_stage_gap,
            "yuanhunInactive": inactive_yuanhun,
        },
        "nextActions": actions,
    }


def dominates(a: dict, b: dict) -> bool:
    keys = [k for k, _ in OBJECTIVES]
    va = [a["objectives"][k] for k in keys]
    vb = [b["objectives"][k] for k in keys]
    return all(y >= x for x, y in zip(va, vb)) and any(y > x for x, y in zip(va, vb))


def sort_records(records: list[dict]) -> list[dict]:
    return sorted(records, key=lambda r: (
        -r["objectives"]["current_power"],
        -r["objectives"]["power_gap"],
        -r["objectives"]["subsystem_gap"],
        r["petId"],
    ))


def pareto_frontier(records: list[dict]) -> list[dict]:
    frontier = [r for r in records if not any(o is not r and dominates(r, o) for o in records)]
    return sort_records(frontier)


def analyze(state: dict) -> dict:
    pets = state.get("pets") or []
    records = [analyze_pet(p) for p in pets]
    frontier = pareto_frontier(records)
    recommendation = frontier[0] if frontier else None
    return {
        "schema": "aoqi-cultivate-pareto/1",
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "stateCollectedAt": state.get("collectedAt"),
        "stateEras": state.get("eras"),
        "objectives": [{"key": k, "description": desc, "direction": "maximize"} for k, desc in OBJECTIVES],
        "evaluatedCount": len(records),
        "frontierCount": len(frontier),
        "frontier": frontier,
        "recommendation": recommendation,
        "allRecords": sort_records(records),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="基于账号培养状态计算精灵培养的帕累托前沿")
    ap.add_argument("--state", default=DEFAULT_STATE, help=f"培养状态 JSON 路径（默认 {DEFAULT_STATE}）")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"输出 JSON 路径（默认 {DEFAULT_OUT}；建议放仓库外）")
    args = ap.parse_args(argv)
    with open(os.path.abspath(args.state), "r", encoding="utf-8") as fh:
        state = json.load(fh)
    result = analyze(state)
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    rec = result.get("recommendation")
    if rec:
        print(f"帕累托前沿 {result['frontierCount']} 只，推荐：{rec['name']}（id={rec['petId']}，战力={rec['objectives']['current_power']}）")
    else:
        print("没有可评估的精灵")
    print(f"结果：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
