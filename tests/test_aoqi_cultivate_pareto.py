#!/usr/bin/env python3
"""aoqi-cultivate-pareto.py 帕累托培养前沿与下一步预览回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-cultivate-pareto.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivate_pareto_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pet(pid, name, power, breakdown, *, unlit=0, stage=(7, 7), exclusive=True):
    return {
        "id": pid, "raceId": 1000 + pid, "name": name, "power": power, "bag": "pack", "level": 120,
        "powerBreakdown": breakdown,
        "astrolabe": {"chainCount": 1, "slotCount": 2, "lightedCount": 2 - unlit,
                      "chains": [{"index": 1, "slots": [
                          {"index": 0, "isLighted": unlit < 1},
                          {"index": 1, "isLighted": unlit < 2}]}]},
        "sourceBeast": {"slots": [{"stageLevel": stage[0], "maxStageLevel": stage[1]}]},
        "yuanhun": {"slots": [{"jobId": 1, "exclusiveId": 10, "isActivateExclusive": exclusive}]},
        "stargod": {"slots": [{"state": 1, "index": 0, "level": 6}]},
    }


def breakdown(level=(100, 100), gift=(100, 100), stargod=(100, 100), other=(0, 0)):
    return {
        "levelPower": level[0], "maxLevelPower": level[1],
        "giftPower": gift[0], "maxGiftPower": gift[1],
        "stargodPower": stargod[0], "maxStargodPower": stargod[1],
        "proficientPower": other[0], "maxProficientPower": other[1],
        "equipmentPower": 0, "maxEquipmentPower": 0,
        "legendaryStonePower": 0, "maxLegendaryStonePower": 0,
    }


def sample_state():
    pets = [
        pet(1, "主力甲", 5000, breakdown(gift=(80, 100), stargod=(100, 100)), unlit=1),  # power 5000 gap 20 sub 1
        pet(2, "均衡乙", 4800, breakdown(gift=(70, 100), stargod=(90, 100)), unlit=0, exclusive=False),
        pet(3, "被支配丙", 4500, breakdown(gift=(95, 100), stargod=(100, 100)), unlit=0, exclusive=True),
        pet(4, "低战力高缺口丁", 1000, breakdown(level=(10, 100))),
    ]
    return {"collectedAt": "2026-01-01T00:00:00Z", "eras": ["灵初", "神运"], "pets": pets}


def test_analyze_features_and_frontier(mod):
    result = mod.analyze(sample_state())
    recs = {r["petId"]: r for r in result["allRecords"]}
    assert recs[1]["objectives"] == {"current_power": 5000, "power_gap": 20, "subsystem_gap": 1}
    assert recs[4]["objectives"]["power_gap"] == 90
    assert recs[4]["objectives"]["subsystem_gap"] == 0
    frontier_ids = [r["petId"] for r in result["frontier"]]
    assert 3 not in frontier_ids
    assert 1 in frontier_ids and 2 in frontier_ids and 4 in frontier_ids
    assert result["recommendation"]["petId"] == 1
    assert [a["op"] for a in recs[1]["nextActions"]] == ["talent", "starwheel"]
    print("  ok  帕累托目标特征、非支配前沿与主力战力优先 tie-break")


def test_action_commands_are_preview_only(mod):
    result = mod.analyze(sample_state())
    recs = {r["petId"]: r for r in result["allRecords"]}
    cmds = [a["command"] for a in recs[1]["nextActions"]]
    assert all("--apply" not in c for c in cmds)
    assert "--op talent" in cmds[0]
    assert "--op starwheel --chain 1" in cmds[1]
    yuhun_cmds = [a["command"] for a in recs[2]["nextActions"]]
    assert any("--op badge --slot 0 --badge-action activate" in c for c in yuhun_cmds)
    print("  ok  下一步仅生成只读预览命令，不带 --apply")


def test_era_summary_and_latest_era_priority():
    mod = load_mod()
    state = {
        "collectedAt": "2026-01-01T00:00:00Z", "eras": ["灵初", "神运"], "pets": [
            pet(1, "[神运]旧代主力", 6000, breakdown(gift=(100, 100), stargod=(100, 100))),
            pet(2, "[灵初]新代候选", 5200, breakdown(gift=(80, 100), stargod=(100, 100)), unlit=1),
            pet(3, "[灵初]同名本体", 3000, breakdown(gift=(100, 100), stargod=(100, 100))),
            pet(4, "[神运]同名本体", 3100, breakdown(gift=(100, 100), stargod=(100, 100))),
        ],
    }
    latest = mod.analyze(state, era_priority="latest")
    assert latest["preferredEra"] == "灵初"
    assert latest["eraSummary"][0]["era"] == "灵初"
    assert latest["eraSummary"][0]["count"] == 2
    assert latest["eraSummary"][1]["obsolete"] is True
    assert latest["recommendation"]["petId"] == 2
    assert [r["petId"] for r in latest["priorityFrontier"]] == [2]
    assert latest["excludedOlderCount"] == 2
    all_eras = mod.analyze(state, era_priority="all")
    assert all_eras["recommendation"]["petId"] == 1
    assert all_eras["crossEraSameBase"][0]["baseName"] == "同名本体"
    assert all_eras["crossEraSameBase"][0]["chosenPetId"] == 3
    print("  ok  最新时代只保留新代候选，旧时代排除；跨时代同名优先新代")



def test_state_freshness_gate_and_cli_override():
    mod = load_mod()
    fresh = mod.state_freshness({"collectedAt": "2026-01-01T00:00:00Z"}, 30,
                                now=datetime(2026, 1, 1, 0, 20, tzinfo=timezone.utc))
    assert fresh["stale"] is False and fresh["ageMinutes"] == 20.0
    stale = mod.state_freshness({"collectedAt": "2026-01-01T00:00:00Z"}, 30,
                                now=datetime(2026, 1, 1, 0, 31, tzinfo=timezone.utc))
    assert stale["stale"] is True and "超过上限" in stale["reason"]
    missing = mod.state_freshness({"pets": []}, 30)
    assert missing["stale"] is True and "缺少 collectedAt" in missing["reason"]

    with tempfile.TemporaryDirectory() as tmp:
        state_path = os.path.join(tmp, "state.json")
        out_path = os.path.join(tmp, "out.json")
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"collectedAt": "2020-01-01T00:00:00Z", "pets": []}, fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = mod.main(["--state", state_path, "--out", out_path])
        assert code == 2 and "超过上限" in err.getvalue() and not os.path.exists(out_path)
        with contextlib.redirect_stdout(io.StringIO()):
            code2 = mod.main(["--state", state_path, "--out", out_path, "--allow-stale"])
        assert code2 == 0 and os.path.exists(out_path)
    print("  ok  过期缓存默认拒绝计算并提示重扫，--allow-stale 可显式放行")


def main():
    mod = load_mod()
    test_analyze_features_and_frontier(mod)
    test_action_commands_are_preview_only(mod)
    test_era_summary_and_latest_era_priority()
    test_state_freshness_gate_and_cli_override()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
