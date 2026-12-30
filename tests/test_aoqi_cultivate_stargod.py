#!/usr/bin/env python3
"""aoqi-cultivate.py 星神/星轮离线回归测试：`python3 tests/test_aoqi_cultivate_stargod.py`。"""
from __future__ import annotations

from cultivate_test_common import (
    FakeStargodClient,
    FakeStargodWearClient,
    FakeStarwheelClient,
    FakeStarwheelExtraClient,
    load_mod,
    stargod_pet,
    starwheel_extra_pet,
    starwheel_pet,
)


def test_stargod_plan_and_blocks():
    mod = load_mod()
    pet = stargod_pet()
    step = mod.make_stargod_plan(pet, 0, "step", 10000)
    assert step["feasible"] is True and step["targetLevel"] == 2 and step["starItemCost"] == 960
    maxp = mod.make_stargod_plan(pet, 0, "max", 30000)
    assert maxp["targetLevel"] == 8 and maxp["starItemCost"] == 24220
    locked = mod.make_stargod_plan(pet, 1, "step", 10000)
    assert locked["feasible"] is False and "未解锁" in locked["errors"][0]
    poor = mod.make_stargod_plan(pet, 0, "step", 10)
    assert poor["feasible"] is False and "微灵星元不足" in poor["errors"][0]
    full_pet = stargod_pet()
    full_pet["starGod"]["slots"][0]["level"] = 8
    full = mod.make_stargod_plan(full_pet, 0, "step", 10000)
    assert full["feasible"] is False and "已满级" in full["errors"][0]
    low_pet = stargod_pet()
    low_pet["starGod"]["slots"][0]["quality"] = 4
    low = mod.make_stargod_plan(low_pet, 0, "step", 10000)
    assert low["feasible"] is False and "金色及以上" in low["errors"][0]
    print("  ok  星神槽升级计划、锁定 / 低品质 / 满级 / 资源不足阻断")


def test_stargod_preview_does_not_write():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["starItemCost"] == 960 and client.xt_writes == 0
    print("  ok  星神槽只读预览不调用写接口")


def test_stargod_apply_and_readback():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["slot"]["level"] == 2
    assert out["after"]["starItemBalance"] == 9040
    assert out["delta"]["slotLevel"] == 1 and out["delta"]["starItemBalance"] == -960
    assert client.xt_writes == 1
    print("  ok  星神槽写入一次并回读槽等级 / 战力 / 星元变化")


def test_stargod_server_reject():
    mod = load_mod()
    client = FakeStargodClient(pet=stargod_pet(), qty=10000, reject=True)
    out = mod.run_stargod_task(client, 9, 0, "step", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.qty == 10000
    print("  ok  星神槽服务端拒绝时停止且不重试")


def test_starwheel_parse_state():
    mod = load_mod()
    state = mod.parse_pet_astrolabe_state(starwheel_pet())
    assert len(state["chains"]) == 5
    assert state["slotCount"] == 9 and state["lightedCount"] == 1
    chain1 = state["chains"][1]
    assert [s["defineId"] for s in chain1["slots"]] == [1, 357]
    assert all(not s["isLighted"] for s in chain1["slots"])
    print("  ok  星轮状态字符串解析（链 / 星迹 / 点亮数）")


def test_starwheel_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_pet()
    defines = {1: FakeStarwheelClient(pet=pet).defines[1]}
    names = {"8:33": "金豆", "4:2076": "聚星石"}
    plan = mod.make_starwheel_plan(pet, None, {"8:33": 100000, "4:2076": 1000}, defines, names)
    assert plan["feasible"] is True and plan["chainIndex"] == 1 and plan["chainSlotIndex"] == 0
    assert plan["traceDefineId"] == 1 and plan["traceBattlePower"] == 210
    assert plan["materials"][0]["need"] == 6000 and plan["materials"][0]["name"] == "金豆"
    selected = mod.make_starwheel_plan(pet, 2, {"8:33": 100000, "4:2076": 1000}, defines, names)
    assert selected["chainIndex"] == 2 and selected["chainSlotIndex"] == 0
    poor = mod.make_starwheel_plan(pet, None, {"8:33": 5000, "4:2076": 1000}, defines, names)
    assert poor["feasible"] is False and "金豆不足" in poor["errors"][0]
    full = mod.make_starwheel_plan(starwheel_pet("0:1|1:1#357:1:0"), None, {}, {})
    assert full["feasible"] is False and "全部点亮" in full["errors"][0]
    missing = mod.make_starwheel_plan(pet, 9, {}, defines, names)
    assert missing["feasible"] is False and "不存在" in missing["errors"][0]
    print("  ok  星轮计划、链选择与资源不足 / 全亮 / 链不存在阻断")


def test_starwheel_preview_does_not_write():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet())
    out = mod.run_starwheel_task(client, 9, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["traceDefineId"] == 1 and client.xt_writes == 0
    print("  ok  星轮只读预览不调用写接口")


def test_starwheel_apply_and_readback():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet())
    out = mod.run_starwheel_task(client, 9, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["lightedCount"] == 2 and out["delta"]["lightedCount"] == 1
    assert isinstance(out["after"]["senior"], list) and out["after"]["maxTwinkleCounts"] >= 0
    assert out["delta"]["battlePower"] == 210
    assert out["delta"]["materials"] == {"8:33": -6000, "4:2076": -100}
    assert client.xt_writes == 1
    print("  ok  星轮写入一次并回读点亮数 / 战力 / 材料变化")


def test_starwheel_second_step_uses_next_trace_define():
    mod = load_mod()
    pet = starwheel_pet("0:1|1:1#357:0:0|1:0#351:0:0|1:0#355:0:0|1:0#350:0:0")
    client = FakeStarwheelClient(pet=pet)
    preview = mod.run_starwheel_task(client, 9, 1, apply=False, settle_seconds=0)
    assert preview["ok"] is True
    assert preview["plan"]["traceDefineId"] == 357
    assert preview["plan"]["materials"][0]["need"] == 4000
    assert preview["plan"]["materials"][1]["name"] == "聚星精华"
    out = mod.run_starwheel_task(client, 9, 1, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["delta"]["battlePower"] == 190
    assert out["delta"]["materials"] == {"8:33": -4000, "4:2078": -100}
    print("  ok  同链下一条星迹按新的星迹定义与材料扣费")


def test_starwheel_server_reject_no_retry():
    mod = load_mod()
    client = FakeStarwheelClient(pet=starwheel_pet(), reject=True)
    out = mod.run_starwheel_task(client, 9, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["8:33"] == 100000 and client.balances["4:2076"] == 1000
    print("  ok  星轮服务端拒绝时停止且不重试")


def test_stargod_wear_plan_and_blocks():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "starGodPowerBefore": 0,
           "curStarGodPower": 500, "battlePower": 1000, "starGodUniquePack": []}
    slots = [
        {"index": 0, "state": 1, "available": True, "defineId": 10, "level": 2, "quality": 3, "changeable": False},
        {"index": 1, "state": 1, "available": True, "defineId": 0, "level": 1, "quality": 0, "changeable": False},
        {"index": 2, "state": 1, "available": True, "defineId": 67, "level": 1, "quality": 6, "changeable": False,
         "itemInfo": {"name": "气贯星河二", "starGodType": 4, "quality": 6, "changeable": False}},
        {"index": 7, "state": 1, "available": True, "defineId": 79, "level": 1, "quality": 5, "changeable": True},
    ]
    info66 = {"defineId": 66, "name": "气贯星河", "starGodType": 4, "quality": 6, "changeable": False}
    info68 = {"defineId": 68, "name": "低品护体", "starGodType": 9, "quality": 2, "changeable": False}
    info75 = {"defineId": 75, "name": "万变红星", "starGodType": 25, "quality": 6, "changeable": True}
    info71 = {"defineId": 71, "name": "禁忌星神", "starGodType": 5, "quality": 6,
              "changeable": False, "jobBlocked": "exclusion", "orgName": "测试精灵"}
    info70 = {"defineId": 70, "name": "高品护体", "starGodType": 9, "quality": 5, "changeable": False}
    cur10 = {"name": "护体", "starGodType": 9, "quality": 3, "changeable": False}
    dup = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info66, 1)
    assert dup["feasible"] is False and "同类的星神" in dup["errors"][0]
    low = mod.make_stargod_wear_plan(pet, slots, 0, "equip", info68, 1, cur10)
    assert low["feasible"] is False and "只允许装备金色及以上星神" in low["errors"][0]
    purple = mod.make_stargod_wear_plan(
        pet, slots, 1, "equip",
        {"defineId": 69, "name": "紫品星神", "starGodType": 10, "quality": 4, "changeable": False}, 1)
    assert purple["feasible"] is False and "只允许装备金色及以上星神" in purple["errors"][0]
    down = mod.make_stargod_wear_plan(
        pet, slots, 2, "equip",
        {"defineId": 70, "name": "高品护体", "starGodType": 9, "quality": 5, "changeable": False}, 1,
        {"name": "气贯星河二", "starGodType": 4, "quality": 6, "changeable": False})
    assert down["feasible"] is False and "品质比较高" in down["errors"][0]
    change = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info75, 1)
    assert change["feasible"] is False and "只能装备在万变星神格" in change["errors"][0]
    change2 = mod.make_stargod_wear_plan(pet, slots, 0, "equip",
                                         {"defineId": 79, "name": "万变金星", "starGodType": 24,
                                          "quality": 5, "changeable": True}, 1, cur10)
    assert change2["feasible"] is False and "只能装备在万变星神格" in change2["errors"][0]
    change3 = mod.make_stargod_wear_plan(pet, slots, 7, "equip",
                                         {"defineId": 70, "name": "高品护体", "starGodType": 9,
                                          "quality": 5, "changeable": False}, 1,
                                         {"name": "万变金星", "starGodType": 24, "quality": 5, "changeable": True})
    assert change3["feasible"] is False and "万变格只能装备万变" in change3["errors"][0]
    job = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info71, 1)
    assert job["feasible"] is False and "不适合安装" in job["errors"][0]
    unload_ch = mod.make_stargod_wear_plan(pet, slots, 7, "unload", None, 0,
                                           {"name": "万变金星", "starGodType": 24, "quality": 5, "changeable": True})
    assert unload_ch["feasible"] is False and "万变星神格不支持卸下" in unload_ch["errors"][0]
    unload_empty = mod.make_stargod_wear_plan(pet, slots, 1, "unload", None, 0)
    assert unload_empty["feasible"] is False and "没有星神" in unload_empty["errors"][0]
    ok = mod.make_stargod_wear_plan(pet, slots, 0, "equip", info70, 1, cur10)
    assert ok["feasible"] is True and ok["target"]["defineId"] == 70
    assert ok["slotBefore"]["defineId"] == 10
    print("  ok  星神穿戴计划、金色品质下限 / 同类重复 / 降品质 / 万变格 / 职业限制 / 万变不可卸 / 空槽卸下阻断")


def test_stargod_wear_plan_real_live_empty_slot():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "starGodUniquePack": []}
    slots = [
        {"index": 0, "state": 1, "available": True, "defineId": 10, "level": 1,
         "quality": 3, "changeable": False},
        {"index": 1, "state": 0, "available": True, "defineId": 0, "level": 1,
         "quality": 0, "changeable": False},
        {"index": 2, "state": 0, "available": False, "defineId": 0, "level": 0,
         "quality": 0, "changeable": False},
        {"index": 7, "state": 1, "available": True, "defineId": 79, "level": 1,
         "quality": 5, "changeable": True},
    ]
    info66 = {"defineId": 66, "name": "气贯星河", "starGodType": 4,
              "quality": 6, "changeable": False}
    plan = mod.make_stargod_wear_plan(pet, slots, 1, "equip", info66, 1)
    assert plan["feasible"] is True and plan["slotBefore"]["defineId"] == 0
    locked = mod.make_stargod_wear_plan(pet, slots, 2, "equip", info66, 1)
    assert locked["feasible"] is False and "未解锁" in locked["errors"][0]
    print("  ok  真实空槽（state=0/level=1）可装备，未开启槽仍阻断")


def test_stargod_wear_preview_does_not_write():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["target"]["defineId"] == 70
    out2 = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=False, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is False and client.xt_writes == 0
    print("  ok  星神穿戴/卸下只读预览不调用写接口")


def test_stargod_wear_equip_apply_and_readback():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["slot"]["defineId"] == 70
    assert out["after"]["inventory"] == {"70": 0, "10": 2}
    assert out["delta"]["slotDefineId"] == 60
    print("  ok  星神替换写入一次并回读槽位定义 / 目标扣减 / 旧星神回库")


def test_stargod_wear_unload_apply_and_readback():
    mod = load_mod()
    client = FakeStargodWearClient()
    out = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["slot"]["defineId"] == 0
    assert out["after"]["inventory"] == {"10": 1}
    assert out["after"]["starGodUniquePack"] == [10]
    assert out["delta"]["slotDefineId"] == -10 and out["delta"]["uniquePackCount"] == 1
    print("  ok  星神卸下写入一次并回读槽位清空 / 星神进入专用背包")


def test_stargod_wear_unload_blocks_full_unique_pack():
    mod = load_mod()
    client = FakeStargodWearClient(unique_pack=[66, 67, 68, 70])
    out = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["feasible"] is False
    assert "专用背包已满" in out["errors"][0]
    out2 = mod.run_stargod_wear_task(client, 9, 0, "unload", None, apply=False, settle_seconds=0)
    assert out2["ok"] is False and "专用背包已满" in out2["errors"][0]
    print("  ok  星神专用背包已满时只读预览/写入前均阻断")


def test_stargod_unlock_plan_and_blocks():
    mod = load_mod()
    pet = {"id": 145, "raceId": 100, "name": "测试精灵", "starGodUnLockPack": 0,
           "starGodUniquePack": [49, 34, 51, 85]}
    plan = mod.make_stargod_unlock_plan(pet, 2, 90, 0)
    assert plan["feasible"] is True
    assert plan["unlockBefore"] == 0 and plan["unlockAfter"] == 2
    assert plan["capacityBefore"] == 4 and plan["capacityAfter"] == 6
    assert plan["itemCost"] == 40 and plan["itemBalanceAfter"] == 50
    assert plan["diamondCost"] == 0
    no_count = mod.make_stargod_unlock_plan(pet, None, 90, 0)
    assert no_count["feasible"] is False and "--stargod-unlock-count" in no_count["errors"][0]
    too_many = mod.make_stargod_unlock_plan(pet, 29, 90, 0)
    assert too_many["feasible"] is False and "超过上限" in too_many["errors"][0]
    poor = mod.make_stargod_unlock_plan(pet, 2, 39, 0)
    assert poor["feasible"] is False and "摘星神器不足" in poor["errors"][0]
    diamond = mod.make_stargod_unlock_plan(pet, 4, 100, 18)
    assert diamond["feasible"] is False and "钻石不足" in diamond["errors"][0]
    print("  ok  星神专用背包解锁计划与资源/上限阻断")


def test_stargod_unlock_preview_and_apply():
    mod = load_mod()
    client = FakeStargodWearClient(unique_pack=[49, 34, 51, 85])
    client.items = {3090: 90}
    preview = mod.run_stargod_unlock_task(client, 9, 2, apply=False, settle_seconds=0)
    assert preview["ok"] is True and preview["applied"] is False and client.xt_writes == 0
    assert preview["plan"]["itemCost"] == 40
    out = mod.run_stargod_unlock_task(client, 9, 2, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert client.unlock_pack == 2 and client.items[3090] == 50
    assert out["after"]["unlockPack"] == 2 and out["after"]["capacity"] == 6
    assert out["delta"] == {"unlockPack": 2, "itemBalance": -40, "diamondBalance": 0}
    print("  ok  星神专用背包解锁只读预览不写入，写入一次并回读格数与材料扣减")


def test_stargod_unlock_reject_no_retry():
    mod = load_mod()
    client = FakeStargodWearClient(unique_pack=[49, 34, 51, 85], reject=True)
    client.items = {3090: 90}
    out = mod.run_stargod_unlock_task(client, 9, 2, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False and client.xt_writes == 1
    assert "拒绝" in out["errors"][0] and client.items[3090] == 90
    print("  ok  星神专用背包解锁服务端拒绝时停止且不重试")


def test_stargod_wear_reject_no_retry():
    mod = load_mod()
    client = FakeStargodWearClient(reject=True)
    out = mod.run_stargod_wear_task(client, 9, 0, "equip", 70, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    client2 = FakeStargodWearClient(reject=True)
    out2 = mod.run_stargod_wear_task(client2, 9, 0, "unload", None, apply=True, settle_seconds=0)
    assert out2["ok"] is False and out2["applied"] is False and client2.xt_writes == 1
    print("  ok  星神穿戴/卸下服务端拒绝时停止且不重试")


def test_starwheel_twinkle_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_extra_pet()
    plan = mod.make_starwheel_twinkle_plan(pet, [1, 2])
    assert plan["feasible"] is True and plan["twinkleChains"] == [1, 2]
    assert [x["defineId"] for x in plan["twinkleItems"]] == [357, 351]
    unlit = starwheel_extra_pet("0:1|1:1#357:0:0|1:1#351:1:0|1:1#355:1:0|1:1#350:1:0")
    unlit["petAstrolabe"]["chains"][1]["slots"][1]["isLighted"] = False
    p1 = mod.make_starwheel_twinkle_plan(unlit, [1])
    assert p1["feasible"] is False and "尚未点亮" in p1["errors"][0]
    p2 = mod.make_starwheel_twinkle_plan(pet, [0])
    assert p2["feasible"] is False and "没有可闪耀的资深星迹" in p2["errors"][0]
    p3 = mod.make_starwheel_twinkle_plan(pet, [1, 2, 3])
    assert p3["feasible"] is False and "超过上限" in p3["errors"][0]
    tw = starwheel_extra_pet("0:1|1:1#357:1:1|1:1#351:1:0|1:1#355:1:0|1:1#350:1:0")
    # 将嵌套状态也标为已闪耀，模拟真实回读
    tw["petAstrolabe"]["chains"][1]["slots"][1]["isTwinkled"] = True
    p4 = mod.make_starwheel_twinkle_plan(tw, [1])
    assert p4["feasible"] is False and "无需重复设置" in p4["errors"][0]
    p5 = mod.make_starwheel_twinkle_plan(pet, [])
    assert p5["feasible"] is False and "需要 --starwheel-twinkle-chains" in p5["errors"][0]
    print("  ok  星轮闪耀计划、未点亮 / 非资深 / 超上限 / 重复设置 / 空选择阻断")


def test_starwheel_breakthrough_plan_and_blocks():
    mod = load_mod()
    pet = starwheel_extra_pet()
    plan = mod.make_starwheel_breakthrough_plan(pet, {"4:3194": 100}, {"4:3194": "星轮突破石"})
    assert plan["feasible"] is True and plan["materials"][0]["need"] == 60
    unlit = starwheel_extra_pet("0:1|1:0#357:0:0|1:0#351:0:0|1:0#355:0:0|1:0#350:0:0")
    p1 = mod.make_starwheel_breakthrough_plan(unlit, {"4:3194": 100})
    assert p1["feasible"] is False and "需要激活所有非专属星迹" in p1["errors"][0]
    done = starwheel_extra_pet(); done["hasAstrolabeBreakthrough"] = True
    p2 = mod.make_starwheel_breakthrough_plan(done, {"4:3194": 100})
    assert p2["feasible"] is False and "已经突破" in p2["errors"][0]
    no = starwheel_extra_pet(); no["isCanAstrolabeBreakthrough"] = False
    p3 = mod.make_starwheel_breakthrough_plan(no, {"4:3194": 100})
    assert p3["feasible"] is False and "不支持星轮突破" in p3["errors"][0]
    p4 = mod.make_starwheel_breakthrough_plan(pet, {"4:3194": 10}, {"4:3194": "星轮突破石"})
    assert p4["feasible"] is False and "星轮突破石不足" in p4["errors"][0]
    print("  ok  星轮突破计划、未激活 / 已突破 / 不支持 / 突破石不足阻断")


def test_starwheel_twinkle_preview_and_apply():
    mod = load_mod()
    client = FakeStarwheelExtraClient(pet=starwheel_extra_pet())
    out = mod.run_starwheel_twinkle_task(client, 9, "1,2", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    out2 = mod.run_starwheel_twinkle_task(client, 9, "1,2", apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True and client.xt_writes == 1
    assert out2["after"]["twinkledChains"] == [1, 2]
    assert isinstance(out2["after"]["senior"], list) and out2["after"]["maxTwinkleCounts"] >= 0
    assert out2["delta"]["twinkledChains"] == [1, 2]
    print("  ok  星轮闪耀只读预览不写入，写入一次并回读闪耀链")


def test_starwheel_breakthrough_preview_and_apply():
    mod = load_mod()
    client = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), balances={"4:3194": 100})
    out = mod.run_starwheel_breakthrough_task(client, 9, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert client.balances["4:3194"] == 100
    out2 = mod.run_starwheel_breakthrough_task(client, 9, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True and client.xt_writes == 1
    assert out2["after"]["hasAstrolabeBreakthrough"] is True
    assert out2["delta"]["materials"] == {"4:3194": -60}
    assert client.balances["4:3194"] == 40
    print("  ok  星轮突破只读预览不写入，写入一次并回读突破状态与材料扣减")


def test_starwheel_twinkle_breakthrough_reject_no_retry():
    mod = load_mod()
    c1 = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), reject=True)
    o1 = mod.run_starwheel_twinkle_task(c1, 9, "1", apply=True, settle_seconds=0)
    assert o1["ok"] is False and o1["applied"] is False and c1.xt_writes == 1
    c2 = FakeStarwheelExtraClient(pet=starwheel_extra_pet(), balances={"4:3194": 100}, reject=True)
    o2 = mod.run_starwheel_breakthrough_task(c2, 9, apply=True, settle_seconds=0)
    assert o2["ok"] is False and o2["applied"] is False and c2.xt_writes == 1
    assert c2.balances["4:3194"] == 100
    print("  ok  星轮闪耀/突破服务端拒绝时停止且不重试")


def main():
    test_stargod_plan_and_blocks()
    test_stargod_preview_does_not_write()
    test_stargod_apply_and_readback()
    test_stargod_server_reject()
    test_starwheel_parse_state()
    test_starwheel_plan_and_blocks()
    test_starwheel_preview_does_not_write()
    test_starwheel_apply_and_readback()
    test_starwheel_second_step_uses_next_trace_define()
    test_starwheel_server_reject_no_retry()
    test_stargod_wear_plan_and_blocks()
    test_stargod_wear_plan_real_live_empty_slot()
    test_stargod_wear_preview_does_not_write()
    test_stargod_wear_equip_apply_and_readback()
    test_stargod_wear_unload_apply_and_readback()
    test_stargod_wear_unload_blocks_full_unique_pack()
    test_stargod_unlock_plan_and_blocks()
    test_stargod_unlock_preview_and_apply()
    test_stargod_unlock_reject_no_retry()
    test_stargod_wear_reject_no_retry()
    test_starwheel_twinkle_plan_and_blocks()
    test_starwheel_breakthrough_plan_and_blocks()
    test_starwheel_twinkle_preview_and_apply()
    test_starwheel_breakthrough_preview_and_apply()
    test_starwheel_twinkle_breakthrough_reject_no_retry()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
