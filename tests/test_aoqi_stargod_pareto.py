#!/usr/bin/env python3
"""aoqi-stargod-pareto.py 星神槽位规则与帕累托选择回归测试。"""
from __future__ import annotations

import importlib.util
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-stargod-pareto.py")
    spec = importlib.util.spec_from_file_location("aoqi_stargod_pareto_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def item(iid, name, quality, type_id, limited=False):
    return {
        "id": iid,
        "name": name,
        "quality": quality,
        "starGodType": type_id,
        "changeable": type_id in (24, 25),
        "limited": limited,
    }


def slot(index, state, define_id=0, quality=0, level=0, changeable=False):
    return {
        "index": index,
        "state": state,
        "defineId": define_id,
        "defineIdSource": define_id,
        "level": level,
        "quality": quality,
        "changeable": changeable,
    }


def sample_state():
    return {
        "schema": "aoqi-stargod-state/1",
        "collectedAt": "2026-01-01T00:00:00Z",
        "eras": ["灵初", "神运"],
        "items": [
            item(51, "气吞山河", 5, 4),
            item(45, "人品大帝", 5, 7),
            item(61, "圣战魂", 5, 16),
            item(66, "气贯星河", 6, 4),
            item(67, "有如神助", 6, 7),
            item(71, "神圣战魂", 6, 16),
            item(89, "反守为攻", 6, 28),
            item(80, "万变红星", 6, 25),
            item(92, "神怒裂穹", 6, 15, limited=True),
        ],
        "typeRestrictions": {
            "4": {"id": 4, "name": "起始气势", "limitJobExclusion": []},
            "7": {"id": 7, "name": "暴击", "limitJobExclusion": []},
            "16": {"id": 16, "name": "超物攻与物攻", "limitJobExclusion": [18, 20, 31, 32, 33]},
            "28": {"id": 28, "name": "属性转换", "limitJobExclusion": []},
        },
        "inventory": {"67": 2},
        "pets": [
            {
                "raceId": 101,
                "name": "主力甲",
                "power": 5000,
                "bag": "pack",
                "jobs": [32],
                "starGodUniquePack": [],
                "recommendedRed": [66, 67, 71, 89],
                "slots": [
                    slot(0, 1, 51, 5, 8),
                    slot(1, 1, 45, 5, 8),
                    slot(2, 0),
                    slot(3, 1, 61, 5, 8, changeable=True),
                ],
            },
            {
                "raceId": 102,
                "name": "仓库乙",
                "power": 6000,
                "bag": "vip",
                "jobs": [1],
                "starGodUniquePack": [],
                "recommendedRed": [66, 71],
                "slots": [
                    slot(0, 1, 51, 5, 6),
                    slot(1, 0),
                ],
            },
            {
                "raceId": 103,
                "name": "满红丙",
                "power": 4000,
                "bag": "pack",
                "jobs": [1],
                "starGodUniquePack": [],
                "recommendedRed": [66, 67],
                "slots": [
                    slot(0, 1, 66, 6, 8),
                    slot(1, 1, 67, 6, 8),
                ],
            },
        ],
    }


def test_power_and_pool(mod):
    assert mod.battle_power(5, 8) == 500
    assert mod.battle_power(6, 8) == 650
    assert mod.battle_power(6, 6) == 490
    assert mod.battle_power(6, 1) == 140
    assert mod.battle_power(3, 8) == 180
    state = sample_state()
    pool = mod.candidate_pool(state)
    assert [c["id"] for c in pool] == [66, 67, 71, 89]
    cands = mod.select_candidates(state, 2, None)
    assert [c["id"] for c in cands] == [66, 67]
    assert [c["id"] for c in mod.select_candidates(state, None, [89, 66])] == [89, 66]
    try:
        mod.select_candidates(state, 9, None)
    except ValueError:
        pass
    else:
        raise AssertionError("候选数量超过红色星神池应报错")
    try:
        mod.select_candidates(state, None, [80])
    except ValueError:
        pass
    else:
        raise AssertionError("万变红星不应作为普通红星候选")
    print("  ok  品质等级战力表与候选池过滤（排除万变红星与限定红星）")


def test_slot_rules_and_pareto(mod):
    result = mod.analyze(sample_state())
    by_id = {r["defineId"]: r for r in result["allRecords"]}

    # 66：主力甲同类槽替换 +150；仓库乙同类槽 5级→6级替换 +140。
    rec66 = by_id[66]
    assert rec66["objectives"] == {
        "priority_power": 6000,
        "priority_immediate_gain": 140,
        "pack_priority_power": 5000,
        "recommended_missing_gaps": 2,
        "immediate_power_gain": 150,
        "eligible_slot_gaps": 2,
        "eligible_pet_count": 2,
    }
    assert [p["name"] for p in rec66["eligible_pets"]] == ["仓库乙", "主力甲"]
    assert rec66["best_pet"]["name"] == "仓库乙"
    assert rec66["best_pet"]["bestTarget"]["immediateGain"] == 140
    assert rec66["best_pet"]["bestTarget"]["newLevel"] == 6

    # 67：库存 2 个已覆盖推荐缺口，但实际可提升槽仍有缺口；扣除库存后推荐缺口为 0。
    rec67 = by_id[67]
    assert rec67["inventoryQuantity"] == 2
    assert rec67["recommendedMissingCount"] == 1
    assert rec67["objectives"]["recommended_missing_gaps"] == 0
    assert rec67["eligibleSlotCount"] == 3
    assert rec67["objectives"]["eligible_slot_gaps"] == 1

    # 71：主力甲 job32 被类型16职业排除，只剩仓库乙可受益。
    rec71 = by_id[71]
    assert [p["name"] for p in rec71["eligible_pets"]] == ["仓库乙"]
    assert rec71["objectives"]["pack_priority_power"] == 0
    assert rec71["objectives"]["immediate_power_gain"] == 140
    assert rec71["objectives"]["recommended_missing_gaps"] == 1

    # 89：当前没有该类型，可替换任意低品质普通槽 + 填一个空槽；万变槽与新装空槽均不计入战力。
    rec89 = by_id[89]
    assert rec89["eligibleSlotCount"] == 5
    assert rec89["objectives"]["eligible_slot_gaps"] == 5
    assert rec89["objectives"]["recommended_missing_gaps"] == 1
    assert rec89["objectives"]["priority_immediate_gain"] == 140
    assert rec89["objectives"]["immediate_power_gain"] == 150
    assert rec89["best_pet"]["name"] == "仓库乙"
    assert rec89["best_pet"]["bestTarget"]["kind"] == "replace"
    assert rec89["best_pet"]["bestTarget"]["immediateGain"] == 140

    # 满红丙已无任何可提升槽位，不出现在候选可受益列表。
    for rec in result["allRecords"]:
        assert "满红丙" not in [p["name"] for p in rec["eligible_pets"]]

    assert [r["defineId"] for r in result["frontier"]] == [66, 89]
    assert result["recommendation"]["defineId"] == 66
    print("  ok  星神装备规则、库存缺口扣除、万变槽忽略与帕累托推荐")


def test_fill_empty_level_one(mod):
    state = sample_state()
    state["pets"] = [{
        "raceId": 201,
        "name": "空槽精灵",
        "power": 3000,
        "bag": "pack",
        "jobs": [1],
        "starGodUniquePack": [],
        "recommendedRed": [66],
        "slots": [slot(0, 0), slot(1, 0)],
    }]
    result = mod.analyze(state, candidate_ids=[66])
    rec = result["recommendation"]
    assert rec["defineId"] == 66
    assert rec["objectives"]["priority_immediate_gain"] == 140
    assert rec["objectives"]["immediate_power_gain"] == 140
    assert rec["objectives"]["eligible_slot_gaps"] == 2
    assert rec["best_pet"]["bestTarget"]["kind"] == "fill"
    assert rec["best_pet"]["bestTarget"]["newLevel"] == 1
    print("  ok  空槽新装按 1 级计算且不继承任何槽位等级")


def test_no_eligible(mod):
    state = sample_state()
    state["pets"] = [state["pets"][2]]
    result = mod.analyze(state, candidate_ids=[66])
    assert result["eligibleCandidateCount"] == 0
    assert result["recommendation"] is None
    print("  ok  不存在可提升槽位时不给推荐")


def test_cli_corrupt_state_returns_2():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "state.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        out = os.path.join(td, "out.json")
        assert mod.main(["--state", bad, "--out", out]) == 2
        assert not os.path.exists(out)
    print("  ok  星神状态文件损坏返回退出码 2")



def main():
    mod = load_mod()
    test_power_and_pool(mod)
    test_slot_rules_and_pareto(mod)
    test_fill_empty_level_one(mod)
    test_no_eligible(mod)
    test_cli_corrupt_state_returns_2()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()