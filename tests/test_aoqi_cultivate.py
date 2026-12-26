#!/usr/bin/env python3
"""aoqi-cultivate.py 的目标等级、预览阻断与写入回读逻辑离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-cultivate.py")
    spec = importlib.util.spec_from_file_location("aoqi_cultivate_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeClient:
    """最小接口客户端：按方法名返回固定结构，并记录写调用。"""

    def __init__(self, pet=None, exp_pool=1000, exp_table=None):
        self.pet = dict(pet or {})
        self.exp_pool = exp_pool
        self.exp_table = dict(exp_table or {})
        self.calls = []

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetExpPoolService", "getInfo"):
            return {"ok": True, "kind": "callback"}
        if (service, method) == ("PetExpPoolService", "getMyExp"):
            return {"ok": True, "value": self.exp_pool}
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [dict(self.pet)]}
        if (service, method) == ("PetDataService", "getPetExpByRaceIdAndLevel"):
            return {"ok": True, "value": self.exp_table.get(args[1], 0)}
        if (service, method) == ("PetExpPoolService", "levelUp"):
            kind = args[1]
            cur = self.exp_table.get(self.pet["level"], 0)
            mod = load_mod()
            target = mod.compute_target_level(self.pet["level"], kind)
            cost = max(0, self.exp_table.get(target, 0) - cur)
            self.pet["level"] = target
            self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 100
            self.exp_pool -= cost
            return {"ok": True, "kind": "callback", "callbackArgs": [[]]}
        return {"ok": False, "error": f"unexpected {service}.{method}"}


class FakeTalentClient:
    """最小天赋培养接口客户端：模拟只读查询与 XT 天赋培养响应。"""

    def __init__(self, pet=None, gold=20000, dtc=4, reject_code=None):
        self.pet = dict(pet or {})
        self.gold = gold
        self.dtc = dtc
        self.reject_code = reject_code
        self.calls = []
        self.xt_writes = 0

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [dict(self.pet)]}
        if (service, method) == ("MoneyService", "getMoneyByMoneytpye"):
            return {"ok": True, "value": self.gold}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_1_15_0" in js:
            return {"ok": True, "params": {"dtc": self.dtc}}
        if "2_1_14" in js:
            self.xt_writes += 1
            if self.reject_code is not None:
                return {"ok": True, "params": {"r": self.reject_code}}
            self.pet["curGiftPower"] = int(self.pet.get("curGiftPower") or 0) + 5
            self.pet["giftDesc"] = "天赋变化后"
            self.gold -= 15000
            self.dtc += 1
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


class FakeStargodClient:
    """最小星神槽升级客户端：模拟只读查询与 2_4_2 响应。"""

    def __init__(self, pet=None, qty=10000, reject=False):
        self.pet = json.loads(json.dumps(pet or {}))
        self.qty = qty
        self.reject = reject
        self.calls = []
        self.xt_writes = 0

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPets"):
            return {"ok": True, "value": [json.loads(json.dumps(self.pet))]}
        if (service, method) == ("StarGodItemService", "getMyItemQuantityById"):
            return {"ok": True, "value": self.qty}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        if "2_4_2" not in js:
            return {"ok": False, "error": "unexpected eval"}
        self.xt_writes += 1
        if self.reject:
            return {"ok": True, "params": {"r": 74}}
        import re
        slot_id = int(re.search(r'"slotId":\s*(\d+)', js).group(1))
        mode_type = int(re.search(r'"type":\s*(\d+)', js).group(1))
        slots = self.pet["starGod"]["slots"]
        slot = next(x for x in slots if x["index"] == slot_id)
        max_level = int(self.pet["dictData"]["stargodSlotMaxLevel"])
        before = int(slot["level"])
        target = max_level if mode_type == 2 else min(before + 1, max_level)
        cost = sum(load_mod().STARGOD_SLOT_UPGRADE_COST[before:target])
        slot["level"] = target
        self.qty -= cost
        self.pet["curStarGodPower"] = int(self.pet.get("curStarGodPower") or 0) + 100
        self.pet["battlePower"] = int(self.pet.get("battlePower") or 0) + 100
        return {"ok": True, "params": {"r": 1}}


def test_compute_target_level():
    mod = load_mod()
    assert mod.compute_target_level(1, "one") == 2
    assert mod.compute_target_level(1, "ten") == 11
    assert mod.compute_target_level(1, "max") == 120
    assert mod.compute_target_level(120, "one") == 120
    assert mod.compute_target_level(115, "ten") == 120
    print("  ok  升级目标等级计算（one / ten / max 与满级截断）")


def test_make_plan_blocks_full_and_insufficient_exp():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10}
    plan = mod.make_plan(pet, "one", 1000, 100, 300)
    assert plan["targetLevel"] == 2 and plan["expCost"] == 200 and plan["feasible"] is True
    full = mod.make_plan({**pet, "level": 120}, "max", 1000, 0, 0)
    assert full["feasible"] is False and "满级" in full["errors"][0]
    poor = mod.make_plan(pet, "ten", 50, 100, 600)
    assert poor["feasible"] is False and "经验池不足" in poor["errors"][0]
    print("  ok  预览计划计算与满级 / 经验不足阻断")


def test_preview_does_not_write():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=1000, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["expCost"] == 200 and out["plan"]["targetLevel"] == 2
    assert not any(m == "levelUp" for _, m, _, _ in client.calls)
    print("  ok  预览模式不调用写接口")


def test_apply_and_readback():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=1000, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["level"] == 2 and out["after"]["expPool"] == 800
    assert out["delta"]["level"] == 1 and out["delta"]["expPool"] == -200
    assert sum(1 for _, m, _, _ in client.calls if m == "levelUp") == 1
    print("  ok  写入一次并回读等级 / 战力 / 经验池变化")


def test_insufficient_exp_blocks_write():
    mod = load_mod()
    client = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                        exp_pool=10, exp_table={1: 100, 2: 300})
    out = mod.run_task(client, 9, "one", apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert not any(m == "levelUp" for _, m, _, _ in client.calls)
    print("  ok  经验不足时不调用写接口")


def test_talent_plan_and_blocks():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9, "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    plan = mod.make_talent_plan(pet, 20000, 4)
    assert plan["goldCost"] == 15000 and plan["feasible"] is True
    assert plan["sequence"] == "1#2#3" and plan["talentPower"] == 9
    perfect = mod.make_talent_plan({**pet, "isGiftPerfect": True}, 20000, 4)
    assert perfect["feasible"] is False and "无需继续" in perfect["errors"][0]
    limit = mod.make_talent_plan(pet, 20000, 999)
    assert limit["feasible"] is False and "次数已达上限" in limit["errors"][0]
    poor = mod.make_talent_plan(pet, 100, 4)
    assert poor["feasible"] is False and "金币不足" in poor["errors"][0]
    high = mod.make_talent_plan({**pet, "gift": 6}, 1000, 4)
    assert high["goldCost"] == 1000 and high["feasible"] is True
    print("  ok  天赋培养消耗、满天赋 / 次数 / 金币阻断")


def test_talent_preview_does_not_write():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4)
    out = mod.run_talent_task(client, 9, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert out["plan"]["goldCost"] == 15000
    assert client.xt_writes == 0
    print("  ok  天赋只读预览不调用写接口")


def test_talent_apply_and_readback():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["talentPower"] == 14
    assert out["after"]["goldBalance"] == 5000
    assert out["after"]["cultivateCountToday"] == 5
    assert out["delta"]["talentPower"] == 5 and out["delta"]["goldBalance"] == -15000
    assert client.xt_writes == 1
    print("  ok  天赋写入一次并回读天赋战力 / 金币 / 今日次数")


def test_talent_insufficient_gold_blocks_write():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=10, dtc=4)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert client.xt_writes == 0
    print("  ok  天赋金币不足时不调用写接口")


def test_talent_server_reject_no_retry():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4, reject_code=3)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "不重试" in out["errors"][0] and client.xt_writes == 1
    assert client.gold == 20000 and client.dtc == 4
    print("  ok  服务端今日疲惫拒绝时只上报一次且不重试")


def stargod_pet():
    slots = [{"index": i, "state": 0, "defineId": 0, "level": 1, "quality": 0, "changeable": False}
             for i in range(8)]
    slots[0] = {"index": 0, "state": 1, "defineId": 10, "level": 1, "quality": 3, "changeable": False}
    slots[7] = {"index": 7, "state": 1, "defineId": 79, "level": 1, "quality": 5, "changeable": True}
    return {"id": 9, "raceId": 100, "name": "测试精灵", "battlePower": 1000,
            "curStarGodPower": 140, "dictData": {"stargodSlotMaxLevel": 8},
            "starGod": {"slots": slots}}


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
    print("  ok  星神槽升级计划、锁定 / 满级 / 资源不足阻断")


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


def main():
    test_compute_target_level()
    test_make_plan_blocks_full_and_insufficient_exp()
    test_preview_does_not_write()
    test_apply_and_readback()
    test_insufficient_exp_blocks_write()
    test_talent_plan_and_blocks()
    test_talent_preview_does_not_write()
    test_talent_apply_and_readback()
    test_talent_insufficient_gold_blocks_write()
    test_talent_server_reject_no_retry()
    test_stargod_plan_and_blocks()
    test_stargod_preview_does_not_write()
    test_stargod_apply_and_readback()
    test_stargod_server_reject()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()