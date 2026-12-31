#!/usr/bin/env python3
"""aoqi-cultivate-pareto.py 帕累托培养前沿与下一步预览回归测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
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
    assert recs[1]["objectives"] == {"current_power": 5000, "power_gap": 20, "subsystem_gap": 0.7}
    assert recs[1]["details"]["subsystemGapRatios"]["astrolabeUnlit"] == 0.5
    assert recs[1]["details"]["subsystemGapWeighted"]["talent"] == 0.1
    assert recs[1]["details"]["subsystemGapWeighted"]["astrolabeUnlit"] == 0.6
    assert mod.RESOURCE_WEIGHTS["sourceStage"] > mod.RESOURCE_WEIGHTS["sourceStar"] > mod.RESOURCE_WEIGHTS["talent"]
    assert recs[1]["details"]["resourceWeights"] == mod.RESOURCE_WEIGHTS
    assert recs[4]["objectives"]["power_gap"] == 90
    assert recs[4]["objectives"]["subsystem_gap"] == 0.27
    assert recs[4]["details"]["subsystemGapWeighted"]["level"] == 0.27
    frontier_ids = [r["petId"] for r in result["frontier"]]
    assert 3 not in frontier_ids
    assert 1 in frontier_ids and 2 in frontier_ids and 4 in frontier_ids
    assert result["recommendation"]["petId"] == 1
    assert [a["op"] for a in recs[1]["nextActions"]] == ["talent", "starwheel"]
    print("  ok  帕累托目标特征、非支配前沿与主力战力优先 tie-break")


def test_all_weighted_subsystem_components_and_invariants(mod):
    p = pet(44, "[灵初]全覆盖缺口", 4000,
            breakdown(level=(50, 100), gift=(50, 100), stargod=(50, 100), other=(50, 100)),
            unlit=1)
    p["powerBreakdown"].update({"equipmentPower": 50, "maxEquipmentPower": 100})
    p["stargod"] = {"slots": []}
    p["astrolabe"].update({"canBreakthrough": True, "breakthrough": False,
                           "maxTwinkleCounts": 2, "twinkledCount": 1})
    p["sourceBeast"]["slots"][0].update({"starLevel": 7, "maxStarLevel": 8,
                                        "stageLevel": 6, "maxStageLevel": 7})
    p["yuanhun"] = {"slotLength": 1, "slots": [
        {"jobId": 1, "jobLevel": 1, "jobMaxLevel": 5,
         "exclusiveId": 10, "isActivateExclusive": False}]}
    p["equipment"] = {"effective": True, "slots": [
        {"slotState": 1, "equipment": {"defineId": 7}}], "candidates": []}
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    ratios = rec["details"]["subsystemGapRatios"]
    weighted = rec["details"]["subsystemGapWeighted"]
    assert set(mod.SUBSYSTEM_WEIGHTS) <= set(ratios)
    assert weighted == {
        key: round(ratios[key] * mod.SUBSYSTEM_WEIGHTS[key], 4)
        for key in ratios
    }
    assert rec["objectives"]["subsystem_gap"] == round(sum(weighted.values()), 4)
    assert ratios["level"] == 0.5 and weighted["level"] == 0.15
    assert ratios["talent"] == 0.5 and weighted["talent"] == 0.25
    assert ratios["stargod"] == 0.5 and weighted["stargod"] == 0.75
    assert ratios["proficient"] == 0.5 and weighted["proficient"] == 0.4
    assert ratios["equipment"] == 0.5 and weighted["equipment"] == 0.5
    assert ratios["astrolabeUnlit"] == 0.5 and ratios["astrolabeBreakthrough"] == 1.0
    assert ratios["astrolabeTwinkle"] == 0.5 and weighted["astrolabeTwinkle"] == 0.6
    assert ratios["sourceStar"] == 0.125 and weighted["sourceStar"] == 0.25
    assert ratios["sourceStage"] == 0.1429 and weighted["sourceStage"] == 0.4287
    assert ratios["yuanhunJob"] == 0.8 and ratios["yuanhunExclusive"] == 1.0
    print("  ok  加权子系统缺口覆盖全部资源并满足比例×权重汇总不变量")


def test_multislot_subsystem_ratios_are_slot_averaged(mod):
    p = pet(45, "[灵初]多槽均值", 4000, breakdown(), unlit=0)
    p["sourceBeast"]["slots"] = [
        {"starLevel": 7, "maxStarLevel": 8, "stageLevel": 6, "maxStageLevel": 7},
        {"starLevel": 7, "maxStarLevel": 8, "stageLevel": 4, "maxStageLevel": 7},
    ]
    p["yuanhun"] = {"slotLength": 2, "slots": [
        {"jobId": 1, "jobLevel": 4, "jobMaxLevel": 5,
         "exclusiveId": 10, "isActivateExclusive": True},
        {"jobId": 2, "jobLevel": 3, "jobMaxLevel": 5,
         "exclusiveId": 10, "isActivateExclusive": True},
    ]}
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    ratios = rec["details"]["subsystemGapRatios"]
    weighted = rec["details"]["subsystemGapWeighted"]
    assert rec["details"]["sourceStageGap"] == 4
    assert ratios["sourceStage"] == 0.2857 and weighted["sourceStage"] == 0.8571
    assert ratios["yuanhunJob"] == 0.3 and weighted["yuanhunJob"] == 0.3
    print("  ok  多槽源兽/元魂等级按槽位比例平均，不再随槽数放大")


def test_weighted_subsystem_gap_sort_precedes_raw_power_gap(mod):
    talent_gap = pet(41, "天赋缺口", 4000, breakdown(gift=(0, 100)), unlit=0)
    source_gap = pet(42, "源兽阶数缺口", 4000, breakdown(), unlit=0)
    source_gap["sourceBeast"]["slots"][0].update({"stageLevel": 5, "maxStageLevel": 7})
    res = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [talent_gap, source_gap]})
    recs = {r["petId"]: r for r in res["allRecords"]}
    assert recs[41]["objectives"]["power_gap"] == 100
    assert recs[41]["objectives"]["subsystem_gap"] == 0.5
    assert recs[42]["objectives"]["power_gap"] == 0
    assert recs[42]["objectives"]["subsystem_gap"] == 0.8571
    assert res["priorityFrontier"][0]["petId"] == 42
    assert res["recommendation"]["petId"] == 42

    stargod_gap = pet(43, "星神缺口", 4000, breakdown(stargod=(0, 100)), unlit=0)
    stargod_gap["stargod"] = {"slots": []}
    res2 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [talent_gap, stargod_gap]})
    recs2 = {r["petId"]: r for r in res2["allRecords"]}
    assert recs2[43]["details"]["subsystemGapWeighted"]["stargod"] == 1.5
    assert recs2[43]["objectives"]["subsystem_gap"] == 1.5
    assert res2["recommendation"]["petId"] == 43
    print("  ok  加权覆盖缺口排序优先于原始战力缺口：源兽/星神缺口压过天赋缺口")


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


def test_source_star_gap_and_breakthrough_actions(mod):
    p = pet(31, "[灵初]星兽", 4000, breakdown(), unlit=0)
    p["sourceBeast"]["slots"][0].update({
        "starLevel": 1, "maxStarLevel": 8, "stageLevel": 7, "maxStageLevel": 7})
    res = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})
    rec = res["allRecords"][0]
    assert rec["details"]["sourceStarGap"] == 7
    assert rec["objectives"]["subsystem_gap"] == 1.75
    assert mod.SUBSYSTEM_WEIGHTS["sourceStar"] > mod.SUBSYSTEM_WEIGHTS["talent"]
    assert rec["details"]["subsystemGapWeighted"]["sourceStar"] == 1.75
    source_actions = [a for a in rec["nextActions"] if a["op"] == "source"]
    assert source_actions and "--source-part star" in source_actions[0]["command"]
    assert source_actions[0]["priorityScore"] == 175.0

    p2 = pet(32, "[灵初]突破", 4000, breakdown(), unlit=0)
    p2["astrolabe"]["canBreakthrough"] = True
    p2["astrolabe"]["breakthrough"] = False
    rec2 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p2]})["allRecords"][0]
    assert rec2["details"]["astrolabeBreakthroughGap"] == 1
    assert rec2["objectives"]["subsystem_gap"] == 1.2
    bt = [a for a in rec2["nextActions"] if a["op"] == "starwheel-breakthrough"]
    assert bt and "--starwheel-action breakthrough" in bt[0]["command"]
    assert bt[0]["resourceWeight"] == 1.2

    p3 = pet(33, "[灵初]元魂", 4000, breakdown(), unlit=0)
    p3["yuanhun"]["slots"][0].update({
        "jobLevel": 3, "jobMaxLevel": 7, "isActivateExclusive": True})
    rec3 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p3]})["allRecords"][0]
    assert rec3["details"]["yuanhunJobGap"] == 4
    assert rec3["objectives"]["subsystem_gap"] == 0.5714
    badge = [a for a in rec3["nextActions"] if a["op"] == "badge"]
    assert badge and "--badge-action upgrade" in badge[0]["command"]

    p4 = pet(34, "[灵初]星神", 4000, breakdown(stargod=(90, 100)), unlit=0)
    p4["stargod"]["slots"] = [
        {"state": 1, "index": 0, "level": 8, "isMaxLevel": True, "quality": 5},
        {"state": 1, "index": 7, "level": 5, "isMaxLevel": False, "quality": 6},
        {"state": 1, "index": 5, "defineId": 13, "level": 4, "quality": 4},
        {"state": 1, "index": 6, "defineId": 0, "level": 0, "quality": 0},
    ]
    rec4 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p4]})["allRecords"][0]
    sg = [a for a in rec4["nextActions"] if a["op"] == "stargod"]
    assert sg and "--slot 7" in sg[0]["command"]
    assert not any("--slot 5" in a["command"] for a in sg)
    assert rec4["details"]["stargodEmptySlots"] == [6]
    print("  ok  源兽星级/元魂等级缺口与星神未满槽位生成正确预览命令")


def test_reachable_stargod_gap_and_empty_equipment_preview(mod):
    p = pet(41, "[灵初]满槽", 4000, breakdown(stargod=(3800, 4000)), unlit=0)
    p["equipment"] = {"effective": True, "slots": [{"slotState": 1, "equipment": None}], "candidates": []}
    p["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "level": 8, "quality": 5},
        {"state": 1, "index": 1, "level": 8, "quality": 6},
        {"state": 0, "index": 2, "level": 0, "quality": 0},
        {"state": 1, "index": 3, "defineId": 0, "level": 0, "quality": 0},
        {"state": 1, "index": 4, "level": 1, "quality": 4},
    ]}
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    assert rec["details"]["powerGapsRaw"]["stargodPower"] == 200
    assert rec["details"]["powerGaps"]["stargodPower"] == 0
    assert rec["objectives"]["power_gap"] == 0
    assert rec["nextActions"] == []

    p["equipment"]["candidates"] = [{"defineId": 7, "name": "神装源兽", "maxLevel": 3, "levels": [3, 2], "count": 2}]
    rec2 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    assert rec2["details"]["equipmentEmptySlots"] == [0]
    eq_actions = [a for a in rec2["nextActions"] if a["op"] == "equipment"]
    assert eq_actions and "--equipment-action equip --equipment-define-id 7 --equipment-level 3" in eq_actions[0]["command"]
    p["equipment"]["candidates"].append({"defineId": 8, "name": "第二源兽", "maxLevel": 1, "levels": [1], "count": 1})
    rec3 = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    eq3 = [a for a in rec3["nextActions"] if a["op"] == "equipment"]
    assert eq3 and "--equipment-define-id 7 --equipment-level 3" in eq3[0]["command"]
    assert rec3["details"]["equipmentEquipTarget"]["slot"] == 0
    print("  ok  可升级星神槽缺口按品质表计算；空装备槽按最高星级候选给预览命令")


def test_stargod_catalog_preview_preflight_and_cost_fields(mod):
    p = pet(51, "[灵初]星神空槽", 4000, breakdown(stargod=(0, 100)), unlit=0)
    p["jobs"] = [1]
    p["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "defineId": 0, "level": 0, "quality": 0, "changeable": False},
        {"state": 1, "index": 1, "defineId": 11, "level": 1, "quality": 6, "changeable": False},
    ]}
    catalog = {
        "items": [
            {"id": 31, "name": "红星甲", "quality": 6, "starGodType": 3, "changeable": False, "limited": False},
            {"id": 32, "name": "红星乙", "quality": 6, "starGodType": 4, "changeable": False, "limited": False},
            {"id": 33, "name": "职业排除", "quality": 6, "starGodType": 5, "changeable": False, "limited": False},
        ],
        "typeRestrictions": {"5": {"limitJobExclusion": [1]}},
        "inventory": {"31": 2, "32": 1, "33": 1},
    }
    state = {"collectedAt": "2026-01-01T00:00:00Z", "pets": [p], "stargodCatalog": catalog}
    rec = mod.analyze(state)["allRecords"][0]
    assert rec["details"]["stargodEmptySlots"] == [0]
    ids = [c["defineId"] for c in rec["details"]["stargodCandidates"]]
    assert ids == [31, 32] and 33 not in ids
    # 多个适配候选按库存降序优先选择 31
    target = rec["details"]["stargodEquipTarget"]
    assert target and target["slot"] == 0 and target["defineId"] == 31
    equip_multi = [a for a in rec["nextActions"] if "stargod-action equip" in a["command"]]
    assert equip_multi and "--stargod-define-id 31" in equip_multi[0]["command"]

    # 库存变化后仍按当前库存选择匹配候选，生成 equip 预览并带收益/成本
    catalog["inventory"]["32"] = 0
    rec2 = mod.analyze(state)["allRecords"][0]
    target = rec2["details"]["stargodEquipTarget"]
    assert target and target["slot"] == 0 and target["defineId"] == 31
    equip = [a for a in rec2["nextActions"] if "stargod-action equip" in a["command"]]
    assert equip and equip[0]["expectedPowerGain"] == 140
    assert equip[0]["estimatedCost"] == 1 and equip[0]["efficiency"] == 140.0
    assert rec2["priorityActions"][0]["op"] == "stargod"

    # 余额不足的升级与天赋写入 preflightBlocked，不进入 nextActions
    p2 = pet(52, "[灵初]缺口", 4000, breakdown(gift=(80, 100), stargod=(3800, 4000)), unlit=0)
    p2["talent"] = {"level": 0}
    p2["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "defineId": 11, "level": 8, "quality": 5},
        {"state": 1, "index": 1, "defineId": 12, "level": 5, "quality": 6},
    ]}
    state2 = {"collectedAt": "2026-01-01T00:00:00Z", "pets": [p2],
              "balances": {"gold": 500, "items": {"90": 100}}}
    rec3 = mod.analyze(state2)["allRecords"][0]
    blocked_ops = {b["op"] for b in rec3["details"]["preflightBlocked"]}
    assert "talent" in blocked_ops and "stargod" in blocked_ops
    assert not any(a["op"] in ("talent", "stargod") for a in rec3["nextActions"])
    print("  ok  星神空槽候选/唯一自动预览、余额预检与成本收益字段")


def test_stargod_gold_and_above_only(mod):
    p = pet(55, "[灵初]星神品质", 4000, breakdown(stargod=(340, 600)), unlit=0)
    p["jobs"] = [1]
    p["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "defineId": 0, "level": 0, "quality": 0, "changeable": False},
        {"state": 1, "index": 1, "defineId": 11, "level": 2, "quality": 4, "changeable": False},
    ]}
    catalog = {
        "items": [
            {"id": 29, "name": "紫星", "quality": 4, "starGodType": 5, "changeable": False, "limited": False},
            {"id": 30, "name": "金星", "quality": 5, "starGodType": 4, "changeable": False, "limited": False},
            {"id": 31, "name": "红星", "quality": 6, "starGodType": 3, "changeable": False, "limited": False},
        ],
        "typeRestrictions": {},
        "inventory": {"29": 5, "30": 3, "31": 1},
    }
    state = {"collectedAt": "2026-01-01T00:00:00Z", "pets": [p], "stargodCatalog": catalog}
    rec = mod.analyze(state)["allRecords"][0]
    ids = [c["defineId"] for c in rec["details"]["stargodCandidates"]]
    assert ids == [31, 30] and 29 not in ids
    target = rec["details"]["stargodEquipTarget"]
    assert target and target["defineId"] == 31 and target["quality"] == 6
    equip = [a for a in rec["nextActions"] if "stargod-action equip" in a["command"]]
    assert equip and equip[0]["expectedPowerGain"] == 140
    assert "金色及以上星神" in equip[0]["reason"]
    # 紫品槽位不生成升槽动作
    assert not any("--slot 1 --stargod-mode step" in a["command"] for a in rec["nextActions"])

    # 红星无库存时改用金色候选，收益按品质 5 计算
    catalog["inventory"]["31"] = 0
    rec2 = mod.analyze(state)["allRecords"][0]
    target2 = rec2["details"]["stargodEquipTarget"]
    assert target2 and target2["defineId"] == 30 and target2["quality"] == 5
    equip2 = [a for a in rec2["nextActions"] if "stargod-action equip" in a["command"]]
    assert equip2 and equip2[0]["expectedPowerGain"] == 100

    # 只有紫品星神时不出现在候选/预览中
    catalog["inventory"]["30"] = 0
    rec3 = mod.analyze(state)["allRecords"][0]
    assert rec3["details"]["stargodCandidates"] == []
    assert not [a for a in rec3["nextActions"] if "stargod-action equip" in a["command"]]
    print("  ok  星神候选与升槽仅允许金色及以上品质")


def test_equipment_candidate_type_compatibility(mod):
    p = pet(53, "[灵初]源兽", 4000, breakdown(), unlit=0)
    p["equipment"] = {"effective": True, "slots": [{"slotState": 1, "equipment": None}],
                      "candidates": [{"defineId": 7, "name": "材料源兽", "maxLevel": 1,
                                      "levels": [1], "count": 1, "equipmentType": 1}]}
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p]})["allRecords"][0]
    assert rec["details"]["equipmentCandidates"] == []
    assert not [a for a in rec["nextActions"] if a["op"] == "equipment"]
    print("  ok  装备候选过滤非装备类型并保留唯一兼容预览")


def test_priority_actions_cover_all_ops_and_multi_slot_targets(mod):
    p = pet(60, "[灵初]全动作", 4000, breakdown(gift=(99, 100), stargod=(980, 1000)),
            unlit=2, stage=(6, 7))
    p["powerBreakdown"].update({"maxProficientPower": 100, "maxEquipmentPower": 100})
    p["astrolabe"].update({
        "canBreakthrough": True, "maxTwinkleCounts": 1, "twinkledCount": 0,
        "senior": [{"chainIndex": 1, "isLighted": True, "isTwinkled": False}]})
    p["sourceBeast"]["slots"][0].update({"starLevel": 1, "maxStarLevel": 8})
    p["jobs"] = [1]
    p["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "defineId": 11, "level": 5, "quality": 6},
        {"state": 1, "index": 1, "defineId": 12, "level": 1, "quality": 6},
        {"state": 1, "index": 2, "defineId": 0, "level": 0, "quality": 0, "changeable": False},
        {"state": 1, "index": 3, "defineId": 0, "level": 0, "quality": 0, "changeable": False},
    ]}
    p["yuanhun"] = {"slotLength": 1, "slots": [
        {"jobId": 1, "jobLevel": 1, "jobMaxLevel": 5, "exclusiveId": 10,
         "isActivateExclusive": False}]}
    p["proficient"] = {"id": 1}
    p["equipment"] = {"effective": True,
                      "slots": [{"slotState": 1, "equipment": None},
                                {"slotState": 1, "equipment": None}],
                      "candidates": [
                          {"defineId": 7, "name": "装备甲", "maxLevel": 3,
                           "levels": [1], "count": 1, "equipmentType": 0},
                          {"defineId": 8, "name": "装备乙", "maxLevel": 1,
                           "levels": [1], "count": 1, "equipmentType": 0}]}
    catalog = {
        "items": [
            {"id": 31, "name": "红星甲", "quality": 6, "starGodType": 3,
             "changeable": False, "limited": False},
            {"id": 32, "name": "红星乙", "quality": 6, "starGodType": 4,
             "changeable": False, "limited": False}],
        "inventory": {"31": 2, "32": 1},
    }
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p],
                       "stargodCatalog": catalog})["allRecords"][0]
    ops = {a["op"] for a in rec["nextActions"]}
    assert {"talent", "stargod", "starwheel", "starwheel-breakthrough",
            "starwheel-twinkle", "source", "badge", "proficient", "equipment"} <= ops
    assert all(isinstance(a.get("priorityScore"), (int, float)) for a in rec["nextActions"])
    assert all(isinstance(a.get("resourceWeight"), (int, float)) for a in rec["nextActions"])
    assert all(a.get("feasible") is True for a in rec["nextActions"])
    expected_weights = {
        "levelup": mod.RESOURCE_WEIGHTS["levelup"],
        "talent": mod.RESOURCE_WEIGHTS["talent"],
        "stargod": mod.RESOURCE_WEIGHTS["stargod"],
        "starwheel": mod.RESOURCE_WEIGHTS["starwheel"],
        "starwheel-breakthrough": mod.RESOURCE_WEIGHTS["starwheel"],
        "starwheel-twinkle": mod.RESOURCE_WEIGHTS["starwheel"],
        "badge": mod.RESOURCE_WEIGHTS["yuanhun"],
        "proficient": mod.RESOURCE_WEIGHTS["proficient"],
        "equipment": mod.RESOURCE_WEIGHTS["equipment"],
    }
    for action in rec["nextActions"]:
        if action["op"] == "source":
            expected = (mod.RESOURCE_WEIGHTS["sourceStage"]
                        if "stage" in (action.get("args") or [])
                        else mod.RESOURCE_WEIGHTS["sourceStar"])
        else:
            expected = expected_weights[action["op"]]
        assert action["resourceWeight"] == expected
    assert set(mod.ACTION_RESOURCE_KEYS.values()) <= set(mod.RESOURCE_WEIGHTS)
    assert mod._action_resource_weight(
        {"op": "source", "args": ["--source-part", "stage"]}) == mod.RESOURCE_WEIGHTS["sourceStage"]
    try:
        mod._action_resource_weight({"op": "unknown-op"})
        raise AssertionError("未登记动作应直接报错")
    except ValueError:
        pass
    scores = [a["priorityScore"] for a in rec["priorityActions"]]
    assert scores == sorted(scores, reverse=True)
    # 两个空星神槽与两个空装备槽都给出配对目标，不再只在唯一候选时预览
    sgt = rec["details"]["stargodEquipTargets"]
    assert [(t["slot"], t["defineId"]) for t in sgt] == [(2, 31), (3, 32)]
    eqt = rec["details"]["equipmentEquipTargets"]
    assert [(t["slot"], t["defineId"], t["level"]) for t in eqt] == [(0, 7, 3), (1, 8, 1)]
    # 星神槽 1 单位星元收益 70 高于槽 0 的 20，优先动作中排在前面
    sg_cmds = [a["command"] for a in rec["priorityActions"]
               if a["op"] == "stargod" and "--stargod-mode step" in a["command"]]
    assert "--slot 1" in sg_cmds[0] and "--slot 0" in sg_cmds[1]
    print("  ok  全动作带优先级分数；多星神/装备空槽自动配对并按单位收益排序")


def test_stargod_empty_slot_real_live_shape(mod):
    p = pet(61, "[灵初]空槽测试", 3000, breakdown(stargod=(140, 1000)))
    p["jobs"] = [29]
    p["stargod"] = {"maxLevel": 8, "slots": [
        {"state": 1, "index": 0, "defineId": 10, "level": 1, "quality": 3, "changeable": False},
        {"state": 0, "index": 1, "defineId": 0, "level": 1, "quality": 0, "changeable": False},
        {"state": 0, "index": 2, "defineId": 0, "level": 0, "quality": 0, "changeable": False},
        {"state": 1, "index": 7, "defineId": 79, "level": 1, "quality": 5, "changeable": True},
    ]}
    catalog = {
        "items": [{"id": 66, "name": "气贯星河", "quality": 6, "starGodType": 4,
                   "changeable": False, "limited": False}],
        "inventory": {"66": 1},
    }
    rec = mod.analyze({"collectedAt": "2026-01-01T00:00:00Z", "pets": [p],
                       "stargodCatalog": catalog})["allRecords"][0]
    assert [(t["slot"], t["defineId"]) for t in rec["details"]["stargodEquipTargets"]] == [(1, 66)]
    cmds = [a["command"] for a in rec["nextActions"] if a["op"] == "stargod"]
    assert any("--slot 1 --stargod-action equip --stargod-define-id 66" in c for c in cmds)
    print("  ok  真实快照空槽（state=0/level=1）进入帕累托星神配对，未开启槽不入选")


def graph_with(edges=(), extra_nodes=(), names=None):
    parents = {}
    nodes = {int(x) for x in extra_nodes}
    for pre, child in edges:
        pre, child = int(pre), int(child)
        parents.setdefault(child, set()).add(pre)
        nodes.update((pre, child))
    return {"parents": parents, "nodes": nodes, "names": names or {},
            "sources": ["test"], "errors": []}


def test_evolution_lineage_filter_and_era_summary():
    mod = load_mod()
    state = {
        "collectedAt": "2026-01-01T00:00:00Z", "eras": ["灵初", "神运"], "pets": [
            pet(1, "[神运]旧代主力", 6000, breakdown(gift=(100, 100), stargod=(100, 100))),
            pet(2, "[灵初]新代候选", 5200, breakdown(gift=(80, 100), stargod=(100, 100)), unlit=1),
            pet(3, "[灵初]同名本体", 3000, breakdown(gift=(100, 100), stargod=(100, 100))),
            pet(4, "[神运]同名本体", 3100, breakdown(gift=(100, 100), stargod=(100, 100))),
        ],
    }
    graph = graph_with([(1001, 1002), (1004, 1003)])
    latest = mod.analyze(state, era_priority="latest", graph=graph)
    assert latest["eraPolicy"] == "evolution-lineage"
    assert latest["preferredEra"] == "灵初"
    recs = {r["petId"]: r for r in latest["allRecords"]}
    assert recs[1]["status"] == "evolutionPredecessor" and not recs[1]["eligible"]
    assert recs[4]["status"] == "evolutionPredecessor" and not recs[4]["eligible"]
    assert recs[2]["eligible"] and recs[3]["eligible"]
    assert latest["recommendation"]["petId"] == 2
    assert [r["petId"] for r in latest["priorityFrontier"]] == [2]
    assert latest["excludedOlderCount"] == 2
    assert latest["excludedByReason"]["evolutionPredecessor"] == 2
    by_era = {e["era"]: e for e in latest["eraSummary"]}
    assert by_era["灵初"]["eligibleCount"] == 2 and by_era["灵初"]["obsolete"] is False
    assert by_era["神运"]["eligibleCount"] == 0 and by_era["神运"]["obsolete"] is True
    assert by_era["神运"]["excludedByReason"]["evolutionPredecessor"] == 2
    assert latest["lineages"] and all(
        len(x["members"]) >= 1 for x in latest["lineages"])
    all_eras = mod.analyze(state, era_priority="all", graph=graph)
    assert all_eras["recommendation"]["petId"] == 1
    assert all_eras["excludedOlderCount"] == 0
    assert all_eras["crossEraSameBase"][0]["baseName"] == "同名本体"
    assert all_eras["crossEraSameBase"][0]["chosenPetId"] == 3
    print("  ok  按官方进化链排除已拥有后代的前位；跨时代同名优先新代")


def test_lineage_allows_only_shenyun_and_parallel_forms():
    mod = load_mod()
    pets = [
        pet(11, "[神运]潘多拉", 4000, breakdown()),
        pet(12, "[神运]旧形态", 5000, breakdown()),
        pet(13, "[灵初]新形态", 5200, breakdown(gift=(90, 100))),
        pet(14, "[灵初]分支甲", 4800, breakdown()),
        pet(15, "[灵初]分支乙", 4700, breakdown(gift=(95, 100)), unlit=1),
    ]
    graph = graph_with([(1012, 1013)], extra_nodes=[1014, 1015])
    res = mod.analyze(state={"collectedAt": "2026-01-01T00:00:00Z", "pets": pets}, graph=graph)
    recs = {r["petId"]: r for r in res["allRecords"]}
    assert recs[11]["eligible"] and recs[11]["lineageUnknown"]
    assert recs[12]["status"] == "evolutionPredecessor" and not recs[12]["eligible"]
    assert recs[13]["eligible"] and recs[14]["eligible"] and recs[15]["eligible"]
    assert res["excludedOlderCount"] == 1
    assert res["lineageUnknownCount"] == 1
    unknown = [x for x in res["lineages"] if x["lineageSource"] == "unknown"]
    assert len(unknown) == 1 and unknown[0]["lineageWarning"]
    assert {r["petId"] for r in res["frontier"]} >= {13, 15}
    print("  ok  无灵初版本的精灵保留；并行分支全部保留；缺失关系标 lineageUnknown 不丢弃")


def test_duplicate_instance_policy():
    mod = load_mod()
    p21 = pet(21, "[灵初]重复形态", 4000, breakdown())
    p22 = pet(22, "[灵初]重复形态", 4500, breakdown())
    p21["raceId"] = 2021
    p22["raceId"] = 2021
    graph = graph_with(extra_nodes=[2021])
    state = {"collectedAt": "2026-01-01T00:00:00Z", "pets": [p21, p22]}
    best = mod.analyze(state, graph=graph, instance_policy="best")
    recs = {r["petId"]: r for r in best["allRecords"]}
    assert recs[22]["eligible"] and recs[21]["status"] == "duplicateInstance"
    assert best["excludedByReason"]["duplicateInstance"] == 1
    keep_all = mod.analyze(state, graph=graph, instance_policy="all")
    assert all(r["eligible"] for r in keep_all["allRecords"])
    print("  ok  同 raceId 重复实例默认保留养成度最高的一只，可切 all")


def test_official_graph_keeps_parallel_lingchu_branches():
    mod = load_mod()
    graph = mod.load_evolution_graph()
    assert not graph["errors"]
    anc = mod._ancestry_resolver(graph)
    assert 5474 in anc(6658) and 4692 in anc(6658)
    assert 6456 in anc(7271)
    assert 6658 not in anc(7271) and 7271 not in anc(6658)
    pets = [
        pet(31, "[灵初]星冕圣王·帝释天", 3000, breakdown()),
        pet(32, "[灵初]奇迹星枢·帝释天", 3100, breakdown()),
        pet(33, "[神运]星穹圣王·帝释天", 3500, breakdown()),
    ]
    pets[0]["raceId"], pets[1]["raceId"], pets[2]["raceId"] = 6658, 7271, 5474
    res = mod.analyze(state={"collectedAt": "2026-01-01T00:00:00Z", "pets": pets}, graph=graph)
    recs = {r["petId"]: r for r in res["allRecords"]}
    assert recs[31]["eligible"] and recs[32]["eligible"]
    assert recs[33]["status"] == "evolutionPredecessor"
    print("  ok  官方进化链区分并行灵初分支，只排除被灵初后代覆盖的神运前位")



def test_challenge_goal_weighting():
    mod = load_mod()
    state = sample_state()
    default = mod.analyze(state)
    assert default["recommendation"]["petId"] == 1
    weighted = mod.analyze(state, goal_pet_ids=[2])
    assert weighted["challengeGoalWeighted"] is True
    assert weighted["goalPetIds"] == [2]
    assert weighted["goalMatchedPetIds"] == [2]
    assert weighted["recommendation"]["petId"] == 2
    assert weighted["priorityFrontier"][0]["petId"] == 2
    recs = {r["petId"]: r for r in weighted["allRecords"]}
    assert recs[2]["challengeGoal"] is True and recs[1]["challengeGoal"] is False
    assert all(a["challengeRelevance"] == 2 for a in recs[2]["priorityActions"])
    assert all(a["challengeRelevance"] == 0 for a in recs[1]["priorityActions"])

    with tempfile.TemporaryDirectory() as tmp:
        goal_path = os.path.join(tmp, "bridge.json")
        with open(goal_path, "w", encoding="utf-8") as fh:
            json.dump({"schema": "aoqi-challenge-bridge/1",
                       "lineupPets": [{"petId": 2, "name": "目标"}]}, fh)
        assert mod.extract_goal_pet_ids(goal_path) == [2]
        assert mod.extract_goal_pet_ids(None, "1, 2") == [1, 2]
        try:
            mod.extract_goal_pet_ids(None, "1, 2,bad")
            raise AssertionError("目标 petId 字符串含非法值应报错")
        except ValueError as exc:
            assert "含非法整数" in str(exc) and "bad" in str(exc)
        for raw, needle in (
            ({"schema": "aoqi-challenge-bridge/1", "lineupPets": "bad"}, "lineupPets 必须是对象列表"),
            ({"schema": "aoqi-challenge-bridge/1", "lineupPets": ["bad"]}, "第 0 项必须是对象"),
            ({"schema": "aoqi-challenge-bridge/1", "lineupPets": [{"name": "缺 id"}]}, "缺少 petId"),
            ({"schema": "aoqi-challenge-bridge/1", "target": []}, "target 必须是对象"),
            ({"schema": "aoqi-challenge-bridge/1", "petIds": [0]}, "含非正整数"),
        ):
            with open(goal_path, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, ensure_ascii=False)
            try:
                mod.extract_goal_pet_ids(goal_path)
                raise AssertionError(f"畸形桥接目标文件应报错：{raw}")
            except ValueError as exc:
                assert needle in str(exc), (needle, str(exc))
        with open(goal_path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        try:
            mod.extract_goal_pet_ids(goal_path)
            raise AssertionError("损坏目标文件应带路径报错")
        except ValueError as exc:
            assert "目标文件读取失败" in str(exc) and goal_path in str(exc)
    for bad_state, needle in (({"pets": "bad"}, "pets"), ({"pets": ["bad"]}, "第 0 项"), ([], "JSON 对象")):
        try:
            mod.analyze(bad_state)
            raise AssertionError(f"畸形培养状态应报错：{bad_state}")
        except ValueError as exc:
            assert needle in str(exc), (needle, str(exc))
    print("  ok  挑战目标加权：仅目标模式标记 challengeGoal/challengeRelevance 并优先目标推荐")


def test_state_freshness_gate_and_cli_override():
    mod = load_mod()
    fresh = mod.state_freshness({"collectedAt": "2026-01-01T00:00:00Z"}, 30,
                                now=datetime(2026, 1, 1, 0, 20, tzinfo=timezone.utc))
    assert fresh["stale"] is False and fresh["ageMinutes"] == 20.0
    stale = mod.state_freshness({"collectedAt": "2026-01-01T00:00:00Z"}, 30,
                                now=datetime(2026, 1, 1, 0, 31, tzinfo=timezone.utc))
    assert stale["stale"] is True and "超过上限" in stale["reason"]
    future = mod.state_freshness({"collectedAt": "2026-01-01T00:30:00Z"}, 30,
                                 now=datetime(2026, 1, 1, 0, 20, tzinfo=timezone.utc))
    assert future["stale"] is True and "晚于当前时间" in future["reason"]
    for bad_limit in (math.nan, math.inf, -1, True, "30"):
        bad = mod.state_freshness({"collectedAt": "2026-01-01T00:00:00Z"}, bad_limit,
                                  now=datetime(2026, 1, 1, 0, 20, tzinfo=timezone.utc))
        assert bad["stale"] is True and "max_age_minutes" in bad["reason"], bad
    missing = mod.state_freshness({"pets": []}, 30)
    assert missing["stale"] is True and "缺少 collectedAt" in missing["reason"]
    for bad_state in ([], "bad", 1):
        invalid_state = mod.state_freshness(bad_state, 30)
        assert invalid_state["stale"] is True and "JSON 对象" in invalid_state["reason"]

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
        os.remove(out_path)
        with open(state_path, "w", encoding="utf-8") as fh:
            fh.write("{bad")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code3 = mod.main(["--state", state_path, "--out", out_path])
        assert code3 == 2 and "培养状态读取失败" in err.getvalue() and not os.path.exists(out_path)
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump([], fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code4 = mod.main(["--state", state_path, "--out", out_path])
        assert code4 == 2 and "JSON 对象" in err.getvalue() and not os.path.exists(out_path)
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"collectedAt": "2999-01-01T00:00:00Z", "pets": "bad"}, fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code5 = mod.main(["--state", state_path, "--out", out_path, "--allow-stale"])
        assert code5 == 2 and "培养状态内容非法" in err.getvalue() and not os.path.exists(out_path)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code6 = mod.main(["--state", state_path, "--out", out_path,
                              "--max-state-age-minutes", "nan"])
        assert code6 == 2 and "max_age_minutes" in err.getvalue() and not os.path.exists(out_path)
        # 未来时间戳默认按过期拒绝，即使内容有效也不计算
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"collectedAt": "2999-01-01T00:00:00Z", "pets": []}, fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code7 = mod.main(["--state", state_path, "--out", out_path])
        assert code7 == 2 and "晚于当前时间" in err.getvalue() and not os.path.exists(out_path)
    print("  ok  过期缓存默认拒绝计算并提示重扫，--allow-stale 可显式放行")


def main():
    mod = load_mod()
    test_analyze_features_and_frontier(mod)
    test_all_weighted_subsystem_components_and_invariants(mod)
    test_multislot_subsystem_ratios_are_slot_averaged(mod)
    test_weighted_subsystem_gap_sort_precedes_raw_power_gap(mod)
    test_action_commands_are_preview_only(mod)
    test_source_star_gap_and_breakthrough_actions(mod)
    test_priority_actions_cover_all_ops_and_multi_slot_targets(mod)
    test_stargod_empty_slot_real_live_shape(mod)
    test_reachable_stargod_gap_and_empty_equipment_preview(mod)
    test_stargod_catalog_preview_preflight_and_cost_fields(mod)
    test_stargod_gold_and_above_only(mod)
    test_equipment_candidate_type_compatibility(mod)
    test_evolution_lineage_filter_and_era_summary()
    test_lineage_allows_only_shenyun_and_parallel_forms()
    test_duplicate_instance_policy()
    test_official_graph_keeps_parallel_lingchu_branches()
    test_challenge_goal_weighting()
    test_state_freshness_gate_and_cli_override()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
