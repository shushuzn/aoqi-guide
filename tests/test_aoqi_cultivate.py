#!/usr/bin/env python3
"""aoqi-cultivate.py 等级/天赋/经验转换离线回归测试：`python3 tests/test_aoqi_cultivate.py`。"""
from __future__ import annotations

from cultivate_test_common import (
    FakeClient,
    FakeTalentClient,
    FakeTalentStarClient,
    load_mod,
    talent_star_pet,
)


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


def test_talent_star_plan_and_blocks():
    mod = load_mod()
    pet = talent_star_pet()
    plan = mod.make_talent_star_plan(pet, "star-exchange", 0, 1, 5000, 100)
    assert plan["feasible"] is True and plan["starsBefore"][0] == 2
    no_src = mod.make_talent_star_plan(pet, "star-exchange", 1, 2, 5000, 100)
    assert no_src["feasible"] is False and "没有可分配的星能" in no_src["errors"][0]
    same = mod.make_talent_star_plan(pet, "star-exchange", 0, 0, 5000, 100)
    assert same["feasible"] is False and "不能相同" in same["errors"][0]
    poor = mod.make_talent_star_plan(pet, "star-exchange", 0, 1, 5000, 10)
    assert poor["feasible"] is False and any("钻石" in e for e in poor["errors"])
    recombine = mod.make_talent_star_plan(pet, "star-recombine", None, None, 1000, 0)
    assert recombine["feasible"] is True
    no_gold = mod.make_talent_star_plan(pet, "star-recombine", None, None, 10, 100)
    assert no_gold["feasible"] is False and "金币不足" in no_gold["errors"][0]
    print("  ok  天赋双星星能分配/重组预览与阻断")


def test_talent_star_preview_does_not_write():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert client.xt_writes == 0 and client.diamond == 100
    out2 = mod.run_talent_star_task(client, 9, "star-recombine", None, None, apply=False, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is False and client.xt_writes == 0
    print("  ok  天赋双星只读预览不调用 2_1_27 写接口")


def test_talent_star_exchange_apply_and_readback():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["after"]["stars"][0] == 1 and out["after"]["stars"][1] == 2
    assert out["delta"]["diamondBalance"] == -20
    assert out["delta"]["stars"][0] == -1 and out["delta"]["stars"][1] == 1
    print("  ok  天赋双星星能分配写入一次并回读星数/钻石变化")


def test_talent_star_recombine_apply_and_readback():
    mod = load_mod()
    client = FakeTalentStarClient()
    out = mod.run_talent_star_task(client, 9, "star-recombine", None, None, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True and client.xt_writes == 1
    assert out["delta"]["goldBalance"] == -1000
    assert out["after"]["starsSequence"] != out["plan"]["starsSequenceBefore"]
    print("  ok  天赋双星星能重组写入一次并回读星能序列/金币变化")


def test_talent_star_reject_no_retry():
    mod = load_mod()
    client = FakeTalentStarClient(reject_code=3)
    out = mod.run_talent_star_task(client, 9, "star-exchange", 0, 1, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False and client.xt_writes == 1
    assert "不重试" in out["errors"][0]
    print("  ok  天赋双星服务端拒绝时只上报一次且不重试")


def test_exp_convert_plan_and_blocks():
    mod = load_mod()
    items = [
        {"id": 177, "name": "20万经验果", "count": 11, "switchExp": 200000},
        {"id": 974, "name": "10万经验果", "count": 44, "switchExp": 100000},
        {"id": 6, "name": "大经验果", "count": 45, "switchExp": 3000},
    ]
    plan = mod.make_exp_convert_plan(603, items, 450000)
    assert plan["feasible"] is True and plan["totalGain"] == 600000
    assert [(x["id"], x["take"]) for x in plan["selected"]] == [(177, 3)]
    assert plan["payload"] == "177:3"
    poor = mod.make_exp_convert_plan(603, items, 99999999)
    assert poor["feasible"] is False and "经验果不足" in poor["errors"][0]
    zero = mod.make_exp_convert_plan(603, items, 0)
    assert zero["feasible"] is False and "必须为正数" in zero["errors"][0]
    print("  ok  经验果转换计划、贪心选择与不足阻断")


def test_exp_convert_preview_apply_and_readback():
    mod = load_mod()
    c1 = FakeClient(exp_pool=603, exp_fruits={177: 11, 974: 44})
    out = mod.run_exp_convert_task(c1, 450000, apply=False, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is False
    assert not any(m == "switchExp" for _, m, _, _ in c1.calls)
    c2 = FakeClient(exp_pool=603, exp_fruits={177: 11, 974: 44})
    out2 = mod.run_exp_convert_task(c2, 450000, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True
    assert c2.exp_pool == 600603 and c2.exp_fruits[177] == 8 and c2.exp_fruits[974] == 44
    assert out2["after"]["expPool"] == 600603
    assert out2["delta"]["expPool"] == 600000
    assert sum(1 for _, m, _, _ in c2.calls if m == "switchExp") == 1
    print("  ok  经验果转换预览不写入，写入一次并回读经验池与库存")


def test_exp_convert_read_failure_not_zero():
    mod = load_mod()
    c = FakeClient(exp_pool=603, exp_fruits={177: 11})
    c.eval = lambda js: {"ok": False, "errors": ["读取失败：4:177 20万经验果"]}
    out = mod.run_exp_convert_task(c, 1000, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert "读取失败" in out["errors"][0]
    assert not any(m == "switchExp" for _, m, _, _ in c.calls)
    print("  ok  经验果读取失败时阻断并保留错误，不当成 0")


def test_levelup_auto_convert_exp():
    mod = load_mod()
    c = FakeClient(pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                   exp_pool=10, exp_table={1: 100, 2: 300}, exp_fruits={177: 1})
    preview = mod.run_task(c, 9, "one", apply=False, settle_seconds=0, auto_convert_exp=True)
    assert preview["ok"] is True and preview["applied"] is False
    assert preview["plan"]["feasible"] is True
    assert preview["expConvert"]["plan"]["totalGain"] == 200000
    assert not any(m in ("switchExp", "levelUp") for _, m, _, _ in c.calls)
    out = mod.run_task(c, 9, "one", apply=True, settle_seconds=0, auto_convert_exp=True)
    assert out["ok"] is True and out["applied"] is True
    assert out["expConvert"]["applied"] is True
    assert out["after"]["level"] == 2 and c.exp_pool == 200010 - 200
    assert c.exp_fruits[177] == 0
    assert sum(1 for _, m, _, _ in c.calls if m == "switchExp") == 1
    assert sum(1 for _, m, _, _ in c.calls if m == "levelUp") == 1
    print("  ok  升级经验池不足时自动转换经验果并完成升级")


class SinglePetClient:
    """支持 getMyPetByPetId 单只读取的假客户端。"""

    def __init__(self, pet):
        self.pet = pet
        self.calls = []

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args, kwargs))
        if (service, method) == ("PetDataService", "getMyPetByPetId"):
            return {"ok": True, "value": dict(self.pet) if int(args[0]) == int(self.pet["id"]) else None}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        return {"ok": False, "error": "unexpected eval"}


class BatchMaterialClient:
    """支持批量 eval 读取余额、逐项 getMaterialById 查询名称的假客户端。"""

    def __init__(self):
        self.calls = []
        self.balances = {"8:33": 5000, "4:2078": 63}
        self.names = {"8:33": "金豆", "4:2078": "聚星精华"}

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args))
        if method == "getMaterialById":
            prefix = "8" if service == "MoneyService" else "4"
            mid = int(args[0])
            return {"ok": True, "value": {"id": mid, "name": self.names.get(f"{prefix}:{mid}", "")}}
        raise AssertionError(f"不应逐项调用余额接口：{service}.{method}")

    def eval(self, js):
        import json as _json
        import re
        m = re.search(r"const pairs = (\[\[.*?\]\]);", js)
        pairs = _json.loads(m.group(1))
        items = {f"{t}:{i}": self.balances.get(f"{t}:{i}", 0) for t, i in pairs}
        return {"ok": True, "items": items, "errors": []}


def test_read_pet_uses_single_pet_api_without_list_fallback():
    mod = load_mod()
    c = SinglePetClient({"id": 9, "level": 3})
    pet = mod.read_pet(c, 9)
    assert pet["level"] == 3
    assert [(s, m) for s, m, _, _ in c.calls] == [("PetDataService", "getMyPetByPetId")]
    assert mod.read_pet(c, 10) is None
    assert len(c.calls) == 2
    print("  ok  read_pet 优先单只读取，不存在时直接返回 None")


def test_read_pet_falls_back_when_single_api_unavailable():
    mod = load_mod()
    c = FakeClient(pet={"id": 9, "level": 2})
    pet = mod.read_pet(c, 9)
    assert pet["level"] == 2
    assert ("PetDataService", "getMyPets") in [(s, m) for s, m, _, _ in c.calls]
    print("  ok  read_pet 单只接口不可用时回退整包读取")


def test_read_materials_batches_quantities_and_caches_names():
    mod = load_mod()
    c = BatchMaterialClient()
    balances, names = mod.read_materials(c, [(8, 33), (4, 2078), (4, 2078)])
    assert balances == {"8:33": 5000, "4:2078": 63}
    assert names == {"8:33": "金豆", "4:2078": "聚星精华"}
    assert [m for _, m, _ in c.calls] == ["getMaterialById", "getMaterialById"]
    second_balances, second_names = mod.read_materials(c, [(4, 2078)], timeout_ms=1)
    assert second_balances == {"4:2078": 63} and second_names == {"4:2078": "聚星精华"}
    assert len(c.calls) == 2
    print("  ok  read_materials 单次批量读余额并在进程内缓存材料名")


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
    test_talent_star_plan_and_blocks()
    test_talent_star_preview_does_not_write()
    test_talent_star_exchange_apply_and_readback()
    test_talent_star_recombine_apply_and_readback()
    test_talent_star_reject_no_retry()
    test_exp_convert_plan_and_blocks()
    test_exp_convert_preview_apply_and_readback()
    test_exp_convert_read_failure_not_zero()
    test_levelup_auto_convert_exp()
    test_read_pet_uses_single_pet_api_without_list_fallback()
    test_read_pet_falls_back_when_single_api_unavailable()
    test_read_materials_batches_quantities_and_caches_names()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
