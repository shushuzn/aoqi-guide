#!/usr/bin/env python3
"""aoqi-cultivate.py 装备离线回归测试：`python3 tests/test_aoqi_cultivate_equipment.py`。"""
from __future__ import annotations

from cultivate_test_common import (
    FakeEquipmentClient,
    equipment_pet,
    load_mod,
)


def test_equipment_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet()
    info1 = {"defineId": 1, "name": "杀破狼", "equipable": True, "maxLevel": 6}
    info7 = {"defineId": 7, "name": "小源兽宝宝", "equipable": False, "maxLevel": 1}
    rows = [
        {"name": "杀破狼", "level": 1, "totalExp": 0, "costGoldBeen": ""},
        {"name": "杀破狼", "level": 2, "totalExp": 40, "costGoldBeen": "8:33:100"},
        {"name": "杀破狼", "level": 3, "totalExp": 190, "costGoldBeen": "8:33:500"},
    ]
    plan = mod.make_equipment_plan(pet, 0, "equip", info1, None, {"1:6": 2}, [], {}, {})
    assert plan["feasible"] is True and plan["targetEquipment"]["level"] == 6
    assert plan["inventoryCount"] == 2 and plan["materials"] == []
    missing = mod.make_equipment_plan(pet, 0, "equip", info1, 5, {"1:6": 2}, [], {}, {})
    assert missing["feasible"] is False and "仓库中缺少源兽 1 5 星" in missing["errors"][0]
    exp_item = mod.make_equipment_plan(pet, 0, "equip", info7, 1, {"7:1": 5}, [], {}, {})
    assert exp_item["feasible"] is False and "不可装备" in exp_item["errors"][0]
    bad_slot = mod.make_equipment_plan(pet, 3, "equip", info1, 1, {"1:1": 1}, [], {}, {})
    assert bad_slot["feasible"] is False and "装备槽位不合法" in bad_slot["errors"][0]
    equipped = equipment_pet({"defineId": 1, "level": 5, "curExp": 0, "name": "杀破狼"})
    same = mod.make_equipment_plan(equipped, 0, "equip", info1, 5, {"1:5": 1}, [], {}, {})
    assert same["feasible"] is False and "同种源兽不能替换" in same["errors"][0]
    info2 = {"defineId": 2, "name": "灵狐仙", "equipable": True, "maxLevel": 6}
    replace = mod.make_equipment_plan(equipped, 0, "equip", info2, 1, {"2:1": 1}, [],
                                     {"8:33": 5000}, {"8:33": "金豆"})
    assert replace["feasible"] is True and replace["materials"][0]["need"] == 2500
    poor = mod.make_equipment_plan(equipped, 0, "equip", info2, 1, {"2:1": 1}, [],
                                   {"8:33": 1000}, {"8:33": "金豆"})
    assert poor["feasible"] is False and "金豆不足" in poor["errors"][0]
    no_eq = mod.make_equipment_plan(pet, 0, "levelup", None, None, {}, rows, {}, {})
    assert no_eq["feasible"] is False and "没有装备" in no_eq["errors"][0]
    lv1 = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    not_full = mod.make_equipment_plan(lv1, 0, "levelup", None, None, {}, rows, {}, {})
    assert not_full["feasible"] is False and "经验未满" in not_full["errors"][0]
    ready = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    up = mod.make_equipment_plan(ready, 0, "levelup", None, None, {}, rows,
                                 {"8:33": 5000}, {"8:33": "金豆"})
    assert up["feasible"] is True and up["targetLevel"] == 2
    assert up["materials"][0]["need"] == 100 and up["requiredExp"] == 40
    lv2 = equipment_pet({"defineId": 1, "level": 2, "curExp": 190, "name": "杀破狼"})
    up2 = mod.make_equipment_plan(lv2, 0, "levelup", None, None, {}, rows,
                                  {"8:33": 5000}, {"8:33": "金豆"})
    assert up2["feasible"] is True and up2["materials"][0]["need"] == 500
    lv3 = equipment_pet({"defineId": 1, "level": 3, "curExp": 190, "name": "杀破狼"})
    maxed = mod.make_equipment_plan(lv3, 0, "levelup", None, None, {}, rows, {}, {})
    assert maxed["feasible"] is False and "已满星" in maxed["errors"][0]
    print("  ok  装备装配 / 替换 / 升星计划、非法槽位、同种降星与资源不足阻断")


def test_equipment_preview_does_not_write():
    mod = load_mod()
    client = FakeEquipmentClient()
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    print("  ok  装备只读预览不调用写接口")


def test_equipment_equip_apply_and_readback():
    mod = load_mod()
    client = FakeEquipmentClient()
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 1 and out["after"]["equipment"]["level"] == 6
    assert out["delta"]["inventory"]["1:6"] == -1
    assert client.inventory["1:6"] == 1 and client.xt_writes == 1
    print("  ok  装备装配写入一次并回读槽位 / 仓库库存变化")


def test_equipment_levelup_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 1000})
    out = mod.run_equipment_task(client, 9, 0, "levelup", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 1 and out["after"]["equipment"]["level"] == 2
    assert out["delta"]["equipmentLevel"] == 1
    assert out["delta"]["materials"] == {"8:33": -100}
    assert client.xt_writes == 1
    print("  ok  装备升星写入一次并回读星级 / 金豆扣减")


def test_equipment_server_reject_no_retry():
    mod = load_mod()
    client = FakeEquipmentClient(reject=True)
    out = mod.run_equipment_task(client, 9, 0, "equip", 1, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.inventory["1:6"] == 2
    print("  ok  装备服务端拒绝时停止且不重试")


def test_equipment_absorb_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    rows = [
        {"name": "杀破狼", "level": 1, "totalExp": 0, "needExp": 40},
        {"name": "杀破狼", "level": 2, "totalExp": 40, "needExp": 150},
        {"name": "杀破狼", "level": 3, "totalExp": 190, "needExp": 400},
    ]
    infos = {1: {"name": "杀破狼", "canAbsorbed": True}, 7: {"name": "小源兽宝宝", "canAbsorbed": True},
             99: {"name": "不可吸收源兽", "canAbsorbed": False}}
    provides = {1: [{"level": 1, "provideType": 0, "provideValue": 10}],
                7: [{"level": 1, "provideType": 0, "provideValue": 100}],
                99: [{"level": 1, "provideType": 0, "provideValue": 100}]}
    specs = [{"defineId": 1, "level": 1, "count": 1}, {"defineId": 7, "level": 1, "count": 1}]
    inv = {"1:1": 3, "7:1": 2}
    plan = mod.make_equipment_plan(pet, 0, "absorb", None, None, inv, rows, {}, {},
                                   absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert plan["feasible"] is True and plan["providedExp"] == 110
    assert plan["remainingExp"] == 40 and plan["expAfterPreview"] == 40
    assert len(plan["absorbMaterials"]) == 2
    partial = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:1": 1}, rows, {}, {},
                                      absorb_specs=[{"defineId": 1, "level": 1, "count": 1}],
                                      provide_rows_map=provides, material_infos=infos)
    assert partial["feasible"] is True and partial["providedExp"] == 10
    assert partial["expAfterPreview"] == 10 and partial["remainingExp"] == 40
    high = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:3": 1}, rows, {}, {},
                                   absorb_specs=[{"defineId": 1, "level": 3, "count": 1}],
                                   provide_rows_map=provides, material_infos=infos)
    assert high["feasible"] is False and "星级高于当前装备星级" in high["errors"][0]
    non = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"99:1": 1}, rows, {}, {},
                                  absorb_specs=[{"defineId": 99, "level": 1, "count": 1}],
                                  provide_rows_map=provides, material_infos=infos)
    assert non["feasible"] is False and "不可吸收" in non["errors"][0]
    shortage = mod.make_equipment_plan(pet, 0, "absorb", None, None, {"1:1": 0}, rows, {}, {},
                                       absorb_specs=[{"defineId": 1, "level": 1, "count": 2}],
                                       provide_rows_map=provides, material_infos=infos)
    assert shortage["feasible"] is False and "数量不足" in shortage["errors"][0]
    full = equipment_pet({"defineId": 1, "level": 1, "curExp": 40, "name": "杀破狼"})
    full_plan = mod.make_equipment_plan(full, 0, "absorb", None, None, inv, rows, {}, {},
                                        absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert full_plan["feasible"] is False and "经验已满" in full_plan["errors"][0]
    empty = equipment_pet()
    empty_plan = mod.make_equipment_plan(empty, 0, "absorb", None, None, inv, rows, {}, {},
                                         absorb_specs=specs, provide_rows_map=provides, material_infos=infos)
    assert empty_plan["feasible"] is False and "没有装备" in empty_plan["errors"][0]
    print("  ok  装备吸收经验计划、部分吸收、高星 / 不可吸收 / 数量不足 / 满经验 / 空槽阻断")


def test_equipment_absorb_preview_does_not_write():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3, "7:1": 2})
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=False, settle_seconds=0,
                                 equipment_materials="1:1,7:1")
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["providedExp"] == 110
    print("  ok  装备吸收经验只读预览不调用写接口")


def test_equipment_absorb_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3, "7:1": 2})
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=True, settle_seconds=0,
                                 equipment_materials="1:1,1:1,7:1")
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["curExp"] == 40
    assert out["after"]["equipment"]["level"] == 1
    assert out["delta"]["equipmentCurExp"] == 40
    assert out["delta"]["inventory"] == {"1:1": -2, "7:1": -1}
    assert client.xt_writes == 1
    print("  ok  装备吸收经验写入一次并回读 curExp / 仓库库存变化")


def test_equipment_absorb_reject_no_retry():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 1, "curExp": 0, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, inventory={"1:1": 3}, reject=True)
    out = mod.run_equipment_task(client, 9, 0, "absorb", None, None, apply=True, settle_seconds=0,
                                 equipment_materials="1:1")
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.inventory["1:1"] == 3
    print("  ok  装备吸收经验服务端拒绝时停止且不重试")


def test_equipment_breakthrough_plan_and_blocks():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    info = {"defineId": 1, "name": "杀破狼", "breakable": True, "idAfterBreak": 11,
            "breakCostStoneNum": 20, "breakTargetName": "神·杀破狼"}
    plan = mod.make_equipment_plan(pet, 0, "breakthrough", info, None, {}, [], {"4:1350": 30},
                                   {"4:1350": "突破石"})
    assert plan["feasible"] is True
    assert plan["targetEquipment"]["defineId"] == 11
    assert plan["targetEquipment"]["name"] == "神·杀破狼"
    assert plan["targetLevel"] == 2 and plan["currentExp"] == 5
    assert plan["materials"][0]["key"] == "4:1350" and plan["materials"][0]["need"] == 20
    no_stone = mod.make_equipment_plan(pet, 0, "breakthrough", info, None, {}, [], {"4:1350": 5},
                                       {"4:1350": "突破石"})
    assert no_stone["feasible"] is False and "突破石不足" in no_stone["errors"][0]
    bad_pet = mod.make_equipment_plan(pet, 0, "breakthrough",
                                      {**info, "breakable": False, "idAfterBreak": 11},
                                      None, {}, [], {"4:1350": 30}, {"4:1350": "突破石"})
    assert bad_pet["feasible"] is False and "不满足突破条件" in bad_pet["errors"][0]
    no_target = mod.make_equipment_plan(pet, 0, "breakthrough",
                                        {**info, "idAfterBreak": 0},
                                        None, {}, [], {"4:1350": 30}, {"4:1350": "突破石"})
    assert no_target["feasible"] is False and "不可突破" in no_target["errors"][0]
    empty = mod.make_equipment_plan(equipment_pet(), 0, "breakthrough", info, None, {}, [],
                                    {"4:1350": 30}, {"4:1350": "突破石"})
    assert empty["feasible"] is False and "没有装备" in empty["errors"][0]
    print("  ok  装备突破计划、突破石不足 / 适配不满足 / 无突破目标 / 空槽阻断")


def test_equipment_breakthrough_preview_does_not_write():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50})
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False and client.xt_writes == 0
    assert out["plan"]["targetEquipment"]["defineId"] == 11
    assert client.balances["4:1350"] == 50
    print("  ok  装备突破只读预览不调用写接口")


def test_equipment_breakthrough_apply_and_readback():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50})
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["equipment"]["defineId"] == 11
    assert out["after"]["equipment"]["name"] == "神·杀破狼"
    assert out["after"]["equipment"]["level"] == 2 and out["after"]["equipment"]["curExp"] == 5
    assert out["delta"]["equipmentDefineId"] == 10
    assert out["delta"]["materials"] == {"4:1350": -20}
    assert client.xt_writes == 1
    print("  ok  装备突破写入一次并回读定义变更 / 星级经验保持 / 突破石扣减")


def test_equipment_breakthrough_reject_no_retry():
    mod = load_mod()
    pet = equipment_pet({"defineId": 1, "level": 2, "curExp": 5, "name": "杀破狼"})
    client = FakeEquipmentClient(pet=pet, balances={"8:33": 0, "4:1350": 50}, reject=True)
    out = mod.run_equipment_task(client, 9, 0, "breakthrough", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "拒绝" in out["errors"][0] and client.xt_writes == 1
    assert client.balances["4:1350"] == 50
    print("  ok  装备突破服务端拒绝时停止且不重试")


def main():
    test_equipment_plan_and_blocks()
    test_equipment_preview_does_not_write()
    test_equipment_equip_apply_and_readback()
    test_equipment_levelup_apply_and_readback()
    test_equipment_server_reject_no_retry()
    test_equipment_absorb_plan_and_blocks()
    test_equipment_absorb_preview_does_not_write()
    test_equipment_absorb_apply_and_readback()
    test_equipment_absorb_reject_no_retry()
    test_equipment_breakthrough_plan_and_blocks()
    test_equipment_breakthrough_preview_does_not_write()
    test_equipment_breakthrough_apply_and_readback()
    test_equipment_breakthrough_reject_no_retry()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
