#!/usr/bin/env python3
"""aoqi-cultivate.py 源兽/徽章/专精离线回归测试：`python3 tests/test_aoqi_cultivate_source.py`。"""
from __future__ import annotations

import json

from cultivate_test_common import (
    FakeBadgeClient,
    FakeProficientClient,
    FakeSourceClient,
    load_mod,
    proficient_pet,
    source_inventory,
    source_pet,
)


def test_source_plan_and_blocks():
    mod = load_mod()
    pet = source_pet()
    names = {"4:3091": "神觉源灵", "8:33": "金豆", "4:3092": "神觉水晶", "4:1098": "潜能果",
             "24:95": "神·星座源兽"}
    star = mod.make_source_plan(pet, "star", "step", ["4:3091:120", "8:33:300"],
                                {"4:3091": 1000, "8:33": 1000}, names, [])
    assert star["feasible"] is True and star["targetLevel"] == 2
    assert star["materials"][0]["need"] == 120 and star["materials"][0]["name"] == "神觉源灵"
    max_costs = []
    for costs in (["4:3091:120", "8:33:300"], ["4:3091:450", "8:33:1500"],
                  ["4:3091:1200", "8:33:4500"], ["4:3091:1680", "8:33:10500"],
                  ["4:3091:2550", "8:33:19200"], ["4:3091:1500", "8:33:9000"],
                  ["4:3091:1500", "8:33:9000"]):
        max_costs.extend(costs)
    starmax = mod.make_source_plan(pet, "star", "max", max_costs,
                                   {"4:3091": 10000, "8:33": 60000}, names, [])
    assert starmax["feasible"] is True and starmax["targetLevel"] == 8
    assert starmax["materials"][0]["need"] == 9000 and starmax["materials"][1]["need"] == 54000
    poor = mod.make_source_plan(pet, "star", "step", ["4:3091:120", "8:33:300"],
                                {"4:3091": 10, "8:33": 1000}, names, [])
    assert poor["feasible"] is False and "神觉源灵不足" in poor["errors"][0]
    missing = mod.make_source_plan(pet, "stage", "step", ["24:95:1:1"], {}, names, [])
    assert missing["feasible"] is False and "神·星座源兽不足" in missing["errors"][0]
    stage = mod.make_source_plan(pet, "stage", "step", ["24:95:1:1"], {}, names, source_inventory(2))
    assert stage["feasible"] is True and stage["sourceIds"] == ["95:1"]
    stage_max = mod.make_source_plan(pet, "stage", "max",
                                     ["24:95:1:1", "24:95:1:1", "24:95:1:1", "4:3092:100", "4:1098:150"],
                                     {"4:3092": 1000, "4:1098": 1000}, names, source_inventory(3))
    assert stage_max["feasible"] is True and stage_max["targetLevel"] == 5
    assert len(stage_max["sourceIds"]) == 3
    stage_short = mod.make_source_plan(pet, "stage", "max",
                                       ["24:95:1:1", "24:95:1:1", "24:95:1:1", "4:3092:100", "4:1098:150"],
                                       {"4:3092": 1000, "4:1098": 1000}, names, source_inventory(2))
    assert stage_short["feasible"] is False and "神·星座源兽不足" in stage_short["errors"][0]
    print("  ok  源兽升星 / 升阶计划、材料汇总与资源不足阻断")


def test_source_preview_does_not_write():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet())
    out = mod.run_source_task(client, 9, "star", "step", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["targetLevel"] == 2 and client.xt_writes == 0
    print("  ok  源兽只读预览不调用写接口")


def test_source_star_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet())
    out = mod.run_source_task(client, 9, "star", "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["starLevel"] == 2 and out["delta"]["starLevel"] == 1
    assert out["delta"]["materials"] == {"4:3091": -120, "8:33": -300}
    assert client.xt_writes == 1
    print("  ok  源兽升星写入一次并回读星级 / 战力 / 材料变化")


def test_source_stage_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), inventory=source_inventory(2))
    out = mod.run_source_task(client, 9, "stage", "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["stageLevel"] == 2 and out["delta"]["stageLevel"] == 1
    assert out["delta"]["materials"] == {"24:95": -1}
    assert len(client.inventory) == 1 and client.xt_writes == 1
    print("  ok  源兽升阶消耗一只同名源兽并回读阶数 / 战力变化")


def test_source_stage_max_apply_and_readback():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), inventory=source_inventory(3))
    out = mod.run_source_task(client, 9, "stage", "max", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["stageLevel"] == 5 and out["delta"]["stageLevel"] == 4
    assert out["delta"]["materials"] == {"24:95": -3, "4:3092": -100, "4:1098": -150}
    assert len(client.inventory) == 0 and client.xt_writes == 1
    print("  ok  源兽升阶 max 消耗多只源兽与升阶材料并回读")


def test_source_server_reject_no_retry():
    mod = load_mod()
    client = FakeSourceClient(pet=source_pet(), reject=True)
    out = mod.run_source_task(client, 9, "star", "step", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:3091"] == 65728 and client.balances["8:33"] == 1023628
    print("  ok  源兽服务端拒绝时停止且不重试")


def test_badge_plan_and_blocks():
    mod = load_mod()
    client = FakeBadgeClient()
    pet = client.pet
    defines = client.eval("getBadgeJobDefine")
    plan = mod.make_badge_plan(pet, 0, "upgrade", defines,
                               {"8:1": 3474400, "4:1384": 7037},
                               {"8:1": "金币", "4:1384": "经验元魂"})
    assert plan["feasible"] is True and plan["targetLevel"] == 2
    assert plan["jobName"] == "神攻·夯实基础"
    assert plan["materials"][0]["need"] == 3000 and plan["materials"][1]["need"] == 20
    poor = mod.make_badge_plan(pet, 0, "upgrade", defines,
                               {"8:1": 3474400, "4:1384": 10},
                               {"8:1": "金币", "4:1384": "经验元魂"})
    assert poor["feasible"] is False and "经验元魂不足" in poor["errors"][0]
    no_excl = mod.make_badge_plan(pet, 0, "activate", defines, {"8:1": 3474400, "4:1384": 7037},
                                  {"8:1": "金币", "4:1384": "经验元魂"})
    assert no_excl["feasible"] is False and "没有可觉醒效果" in no_excl["errors"][0]
    act = mod.make_badge_plan(pet, 1, "activate", defines, {"8:1": 3474400, "4:1384": 7037},
                              {"8:1": "金币", "4:1384": "经验元魂"})
    assert act["feasible"] is True and act["exclusiveName"] == "测试觉醒"
    assert act["targetExclusiveActivated"] is True and act["materials"][0]["need"] == 5000
    maxed = json.loads(json.dumps(pet))
    maxed["petBadge"]["slots"][0]["jobLevel"] = 3
    max_plan = mod.make_badge_plan(maxed, 0, "upgrade", defines, {"8:1": 100000, "4:1384": 1000},
                                   {"8:1": "金币", "4:1384": "经验元魂"})
    assert max_plan["feasible"] is False and "元魂已满级" in max_plan["errors"][0]
    bad_slot = mod.make_badge_plan(pet, 9, "upgrade", defines, {}, {})
    assert bad_slot["feasible"] is False and "不存在" in bad_slot["errors"][0]
    print("  ok  元魂升级计划、觉醒计划与满级 / 无觉醒 / 资源不足阻断")


def test_badge_preview_does_not_write():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["targetLevel"] == 2 and client.xt_writes == 0
    print("  ok  元魂只读预览不调用写接口")


def test_badge_upgrade_apply_and_readback():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["level"] == 2 and out["delta"]["level"] == 1
    assert out["delta"]["battlePower"] == 200
    assert out["delta"]["materials"] == {"8:1": -3000, "4:1384": -20}
    assert client.slot(0)["jobLevel"] == 2 and client.xt_writes == 1
    print("  ok  元魂升级写入一次并回读等级 / 战力 / 材料变化")


def test_badge_activate_apply_and_readback():
    mod = load_mod()
    client = FakeBadgeClient()
    out = mod.run_badge_task(client, 9, 1, "activate", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["isActivateExclusive"] is True
    assert out["delta"]["battlePower"] == 300
    assert out["delta"]["materials"] == {"8:1": -5000, "4:1384": -10}
    assert client.slot(1)["isActivateExclusive"] is True and client.xt_writes == 1
    print("  ok  元魂觉醒写入一次并回读觉醒状态 / 战力 / 材料变化")


def test_badge_server_reject_no_retry():
    mod = load_mod()
    client = FakeBadgeClient(reject=True)
    out = mod.run_badge_task(client, 9, 0, "upgrade", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["8:1"] == 3474400 and client.balances["4:1384"] == 7037
    print("  ok  元魂服务端拒绝时停止且不重试")


def test_proficient_plan_and_blocks():
    mod = load_mod()
    client = FakeProficientClient()
    pet = client.pet
    cand = client.call("PetDictionaryDataService", "getDataItemByRaceId", 100)["value"]
    cfg = client.eval("config/proficient/proficientinfo.json const id = 1;")
    sel = mod.make_proficient_plan(pet, "select", "normal", 1, False, cfg, cand, {}, {})
    assert sel["feasible"] is True and sel["proficientName"] == "绿毒之伤"
    assert sel["targetLevel"] == 0 and sel["materials"] == []
    bad_id = mod.make_proficient_plan(pet, "select", "normal", 3, False, cfg, cand, {}, {})
    assert bad_id["feasible"] is False and "不在该精灵可选专精列表" in bad_id["errors"][0]
    none_cand = mod.make_proficient_plan(pet, "select", "normal", 1, False, cfg,
                                         {"suitProficient": [], "recProficient": 0}, {}, {})
    assert none_cand["feasible"] is False and "没有配置可选专精" in none_cand["errors"][0]
    switching = json.loads(json.dumps(pet))
    switching["proficientId"] = 1
    switching["proficientLevel"] = 1
    cfg2 = client.eval("config/proficient/proficientinfo.json const id = 2;")
    plain = mod.make_proficient_plan(switching, "select", "normal", 2, False, cfg2, cand, {}, {})
    assert plain["feasible"] is True and plain["targetLevel"] == 0 and plain["materials"] == []
    keep = mod.make_proficient_plan(switching, "select", "normal", 2, True, cfg2, cand,
                                    {"4:1098": 100}, {"4:1098": "潜能果"})
    assert keep["feasible"] is True and keep["targetLevel"] == 1
    assert keep["materials"][0]["key"] == "4:1098" and keep["materials"][0]["need"] == 1
    no_pick = mod.make_proficient_plan(pet, "upgrade", "normal", None, False, cfg, cand, {}, {})
    assert no_pick["feasible"] is False and "尚未选择专精" in no_pick["errors"][0]
    p1 = json.loads(json.dumps(pet))
    p1["proficientId"] = 1
    p1["proficientLevel"] = 1
    normal = mod.make_proficient_plan(p1, "upgrade", "normal", None, False, cfg, cand,
                                      {"4:1098": 100, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert normal["feasible"] is True and normal["targetLevel"] == 2 and normal["successRate"] == 85
    assert normal["materials"][0]["need"] == 6 and normal["materials"][1]["need"] == 500
    steady = mod.make_proficient_plan(p1, "upgrade", "steady", None, False, cfg, cand,
                                      {"4:1098": 100, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert steady["feasible"] is True and steady["materials"][0]["need"] == 12
    poor = mod.make_proficient_plan(p1, "upgrade", "normal", None, False, cfg, cand,
                                    {"4:1098": 1, "8:1": 10000}, {"4:1098": "潜能果", "8:1": "金币"})
    assert poor["feasible"] is False and "潜能果不足" in poor["errors"][0]
    maxed = json.loads(json.dumps(p1))
    maxed["proficientLevel"] = 3
    max_plan = mod.make_proficient_plan(maxed, "upgrade", "normal", None, False, cfg, cand,
                                        {"4:1098": 100, "8:1": 10000}, {})
    assert max_plan["feasible"] is False and "专精已满级" in max_plan["errors"][0]
    print("  ok  专精选择 / 升级计划、切换保留等级与满级 / 可选列表阻断")


def test_proficient_preview_does_not_write():
    mod = load_mod()
    client = FakeProficientClient()
    out = mod.run_proficient_task(client, 9, "select", "normal", 1, False, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    print("  ok  专精只读预览不调用写接口")


def test_proficient_select_apply_and_readback():
    mod = load_mod()
    client = FakeProficientClient()
    out = mod.run_proficient_task(client, 9, "select", "normal", 1, False, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["proficientId"] == 1 and out["after"]["proficientLevel"] == 0
    assert out["delta"]["proficientId"] == 1 and client.xt_writes == 1
    p = proficient_pet()
    p["proficientId"] = 1
    p["proficientLevel"] = 1
    p["proficientPower"] = 40
    client2 = FakeProficientClient(pet=p)
    out2 = mod.run_proficient_task(client2, 9, "select", "normal", 2, True, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["after"]["proficientId"] == 2
    assert out2["after"]["proficientLevel"] == 1
    assert out2["delta"]["materials"] == {"4:1098": -1}
    print("  ok  专精选择写入一次并回读编号 / 等级 / 保留等级消耗")


def test_proficient_upgrade_apply_and_readback():
    mod = load_mod()
    p = proficient_pet()
    p["proficientId"] = 1
    p["proficientLevel"] = 0
    client = FakeProficientClient(pet=p)
    out = mod.run_proficient_task(client, 9, "upgrade", "normal", None, False, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["proficientId"] == 1 and out["after"]["proficientLevel"] == 1
    assert out["after"]["proficientPower"] == 40
    assert out["delta"]["proficientLevel"] == 1 and out["delta"]["proficientPower"] == 40
    assert out["delta"]["battlePower"] == 40
    assert out["delta"]["materials"] == {"4:1098": -2, "8:1": -500}
    assert client.xt_writes == 1
    print("  ok  专精激活升级写入一次并回读等级 / 专精战力 / 材料变化")


def test_proficient_server_reject_no_retry():
    mod = load_mod()
    p = proficient_pet()
    p["proficientId"] = 1
    client = FakeProficientClient(pet=p, reject=True)
    out = mod.run_proficient_task(client, 9, "upgrade", "normal", None, False, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:1098"] == 1000 and client.balances["8:1"] == 1000000
    print("  ok  专精服务端拒绝时停止且不重试")


def main():
    test_source_plan_and_blocks()
    test_source_preview_does_not_write()
    test_source_star_apply_and_readback()
    test_source_stage_apply_and_readback()
    test_source_stage_max_apply_and_readback()
    test_source_server_reject_no_retry()
    test_badge_plan_and_blocks()
    test_badge_preview_does_not_write()
    test_badge_upgrade_apply_and_readback()
    test_badge_activate_apply_and_readback()
    test_badge_server_reject_no_retry()
    test_proficient_plan_and_blocks()
    test_proficient_preview_does_not_write()
    test_proficient_select_apply_and_readback()
    test_proficient_upgrade_apply_and_readback()
    test_proficient_server_reject_no_retry()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
