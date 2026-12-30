#!/usr/bin/env python3
"""aoqi-source-pareto.py 源兽升阶规则与帕累托选择回归测试。"""
from __future__ import annotations

import importlib.util
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-source-pareto.py")
    spec = importlib.util.spec_from_file_location("aoqi_source_pareto_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pet(race_id, name, power, bag, define_id, stage, max_stage, gain=300):
    return {
        "raceId": race_id,
        "id": race_id,
        "name": name,
        "power": power,
        "bag": bag,
        "slots": [{
            "defineId": define_id,
            "stageLevel": stage,
            "maxStageLevel": max_stage,
            "stageNextPowerGain": gain,
        }],
    }


def sample_state():
    return {
        "collectedAt": "2026-01-01T00:00:00Z",
        "eras": ["灵初", "神运"],
        "items": [
            {"defineId": 1, "name": "A源兽", "isOnline": 1},
            {"defineId": 2, "name": "B源兽", "isOnline": 1},
            {"defineId": 3, "name": "C源兽", "isOnline": 1},
            {"defineId": 4, "name": "离线源兽", "isOnline": 0},
        ],
        "pets": [
            pet(101, "主力甲", 5000, "pack", 1, 1, 7),
            pet(102, "四阶乙", 6000, "pack", 2, 4, 5),
            pet(103, "二阶丙", 4500, "pack", 1, 2, 6),
            pet(104, "仓库丁", 7000, "vip", 3, 1, 7),
        ],
    }


def test_stage_rule(mod):
    assert mod.stage_needs_same_source(1, 7)
    assert mod.stage_needs_same_source(2, 6)
    assert mod.stage_needs_same_source(3, 4)
    assert not mod.stage_needs_same_source(4, 5)  # 4→5 消耗潜能果+神觉水晶
    assert mod.stage_needs_same_source(5, 6)
    assert mod.stage_needs_same_source(6, 7)
    assert not mod.stage_needs_same_source(7, 7)
    assert mod.remaining_source_steps(1, 7) == 5
    assert mod.remaining_source_steps(2, 6) == 3
    assert mod.remaining_source_steps(4, 5) == 0
    assert mod.remaining_source_steps(5, 7) == 2
    assert not mod.next_step_needs_crystal(3)
    assert mod.next_step_needs_crystal(5)
    print("  ok  同名源兽升阶规则：1-3、5-6 阶需同名，4→5 阶不需要")


def test_candidate_selection(mod):
    state = sample_state()
    cands = mod.select_candidates(state, 3)
    assert [c["defineId"] for c in cands] == [1, 2, 3]
    assert [c["defineId"] for c in mod.select_candidates(state, None)] == [1, 2, 3]
    try:
        mod.select_candidates(state, 4)
    except ValueError:
        pass
    else:
        raise AssertionError("候选数量超过在线条目数应报错")
    print("  ok  候选池只取在线项并支持按活动数量截取")


def test_pareto_and_recommendation(mod):
    result = mod.analyze(sample_state(), 3)
    by_id = {r["defineId"]: r for r in result["allRecords"]}

    # A：两名背包精灵可升阶，总缺口 8；C：仓库高战力精灵可升阶，优先级战力更高。
    assert by_id[1]["objectives"] == {
        "immediate_power_gain": 300,
        "priority_power": 5000,
        "pack_priority_power": 5000,
        "eligible_count": 2,
        "remaining_source_steps": 8,
        "crystal_free_next": 1,
    }
    assert [p["name"] for p in by_id[1]["eligible_pets"]] == ["主力甲", "二阶丙"]
    # B 的四阶精灵下一阶是 4→5，不吃同名神源兽，不能算可受益。
    assert by_id[2]["objectives"]["immediate_power_gain"] == 0
    assert by_id[2]["eligible_pets"] == []
    # C 只有仓库精灵，背包最高战力为 0，但总优先级战力最高。
    assert by_id[3]["objectives"]["priority_power"] == 7000
    assert by_id[3]["objectives"]["pack_priority_power"] == 0

    frontier_ids = [r["defineId"] for r in result["frontier"]]
    assert frontier_ids == [3, 1], frontier_ids
    assert result["recommendation"]["defineId"] == 3
    print("  ok  帕累托前沿保留 A/C，按主力战力优先推荐 C，4→5 阶不被误算")


def test_no_eligible(mod):
    state = sample_state()
    state["pets"] = [pet(201, "满阶", 9000, "pack", 1, 7, 7), pet(202, "四阶", 8000, "pack", 2, 4, 5)]
    result = mod.analyze(state, 3)
    assert result["eligibleCandidateCount"] == 0
    assert result["recommendation"] is None
    print("  ok  满阶与 4→5 阶候选没有即时收益，不给出推荐")


def test_cli_corrupt_state_returns_2():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        bad = os.path.join(td, "state.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{broken")
        out = os.path.join(td, "out.json")
        assert mod.main(["--state", bad, "--out", out]) == 2
        assert not os.path.exists(out)
    print("  ok  源兽状态文件损坏返回退出码 2")



def main():
    mod = load_mod()
    test_stage_rule(mod)
    test_candidate_selection(mod)
    test_pareto_and_recommendation(mod)
    test_no_eligible(mod)
    test_cli_corrupt_state_returns_2()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()