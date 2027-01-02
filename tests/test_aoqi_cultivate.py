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


def test_browser_helper_delegation():
    mod = load_mod()
    assert mod.find_chromium("/opt/test-chromium") == "/opt/test-chromium"
    api = mod.load_api_module()
    kwargs = api.headless_launch_kwargs("/opt/test-chromium")
    assert kwargs["headless"] is True and kwargs["executable_path"] == "/opt/test-chromium"
    assert "--use-gl=angle" in kwargs["args"]
    assert "--use-angle=swiftshader" in kwargs["args"]
    assert "--enable-unsafe-swiftshader" in kwargs["args"]
    print("  ok  Chromium 查找与无头 SwiftShader 启动参数复用共享接口 helper")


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


class StaticCacheClient:
    """静态配置读取假客户端：分别记录服务调用与页面 eval 次数。"""

    def __init__(self):
        self.calls = []
        self.evals = []

    def call(self, service, method, *args, **kwargs):
        self.calls.append((service, method, args))
        if (service, method) == ("PetDataService", "getPetExpByRaceIdAndLevel"):
            return {"ok": True, "value": 1000}
        if (service, method) == ("AstrolabeService", "getTraceDefine"):
            return {"ok": True, "value": {"defineId": int(args[0]), "name": "测试星迹"}}
        if (service, method) == ("PetDictionaryDataService", "getDataItemByRaceId"):
            return {"ok": True, "value": {"recProficient": 5, "suitProficient": "5,6"}}
        return {"ok": False, "error": f"unexpected {service}.{method}"}

    def eval(self, js):
        self.evals.append(js)
        if "PetBadgeService" in js:
            return {"jobs": {}, "exclusives": {}}
        if "proficientinfo.json" in js:
            return {"id": 123, "name": "测试专精"}
        if "e4p_needexpinfos.json" in js:
            return [{"level": 1, "needExp": 10}]
        if "e4p_provideexpinfos.json" in js:
            return [{"level": 1, "provideValue": 10}]
        return {"error": f"unexpected eval: {js[:40]}"}


def test_static_config_caches_reuse_and_reset():
    mod = load_mod()
    mod.clear_static_caches()
    c = StaticCacheClient()
    assert mod.read_level_exp(c, 100, 1) == 1000
    assert mod.read_level_exp(c, 100, 1) == 1000
    assert sum(1 for s, m, _ in c.calls if m == "getPetExpByRaceIdAndLevel") == 1
    assert mod.read_trace_define(c, 350)["defineId"] == 350
    assert mod.read_trace_define(c, 350)["defineId"] == 350
    assert sum(1 for s, m, _ in c.calls if m == "getTraceDefine") == 1
    cand = mod.read_proficient_candidates(c, 100)
    assert cand["recProficient"] == 5 and mod.read_proficient_candidates(c, 100) == cand
    assert sum(1 for s, m, _ in c.calls if m == "getDataItemByRaceId") == 1
    assert mod.read_badge_defines(c, [1, 2], [621]) == {"jobs": {}, "exclusives": {}}
    assert mod.read_badge_defines(c, [2, 1], [621]) == {"jobs": {}, "exclusives": {}}
    assert sum(1 for js in c.evals if "PetBadgeService" in js) == 1
    assert mod.read_proficient_config(c, 123)["id"] == 123
    assert mod.read_proficient_config(c, 123)["id"] == 123
    assert sum(1 for js in c.evals if "proficientinfo.json" in js) == 1
    assert mod.read_equipment_level_rows(c, 11) == [{"level": 1, "needExp": 10}]
    assert mod.read_equipment_level_rows(c, 11) == [{"level": 1, "needExp": 10}]
    assert sum(1 for js in c.evals if "e4p_needexpinfos.json" in js) == 1
    assert mod.read_equipment_provide_rows(c, 11) == [{"level": 1, "provideValue": 10}]
    assert mod.read_equipment_provide_rows(c, 11) == [{"level": 1, "provideValue": 10}]
    assert sum(1 for js in c.evals if "e4p_provideexpinfos.json" in js) == 1
    mod.clear_static_caches()
    c2 = StaticCacheClient()
    assert mod.read_level_exp(c2, 100, 1) == 1000
    assert len(c2.calls) == 1
    print("  ok  静态配置读取命中进程内缓存，clear_static_caches 可清空重置")


def test_static_config_failures_are_not_cached():
    mod = load_mod()

    class FlakyClient(StaticCacheClient):
        def __init__(self):
            super().__init__()
            self.trace_attempts = 0

        def call(self, service, method, *args, **kwargs):
            self.calls.append((service, method, args))
            if (service, method) == ("AstrolabeService", "getTraceDefine"):
                self.trace_attempts += 1
                if self.trace_attempts == 1:
                    return {"ok": False, "error": "boom"}
                return {"ok": True, "value": {"defineId": int(args[0])}}
            return super().call(service, method, *args, **kwargs)

    c = FlakyClient()
    try:
        mod.read_trace_define(c, 350)
    except RuntimeError:
        pass
    else:
        raise AssertionError("首次读取失败应抛 RuntimeError")
    assert mod.read_trace_define(c, 350)["defineId"] == 350
    assert c.trace_attempts == 2
    print("  ok  静态配置读取失败不缓存，下次调用重新读取")


class BatchTalentClient:
    """支持组合批量读取的天赋培养假客户端，单接口 call 一律拒绝。"""

    def __init__(self, pet=None, gold=20000, dtc=4, mutate=True):
        self.pet = dict(pet or {})
        self.gold = gold
        self.dtc = dtc
        self.mutate = mutate
        self.batch_calls = []
        self.xt_writes = 0

    def call_batch(self, requests):
        self.batch_calls.append(list(requests))
        out = []
        for req in requests:
            if req.get("action") == "xt":
                if req.get("cmd") == "2_1_15_0":
                    out.append({"ok": True, "kind": "xt", "value": {"dtc": self.dtc}})
                else:
                    return {"ok": False, "error": f"unexpected batch xt {req.get('cmd')}"}
                continue
            service, method = req.get("service"), req.get("method")
            args = req.get("args") or []
            if (service, method) == ("PetDataService", "getMyPetByPetId"):
                val = dict(self.pet) if int(args[0]) == int(self.pet["id"]) else None
            elif (service, method) == ("MoneyService", "getMoneyByMoneytpye"):
                val = self.gold if int(args[0]) == 1 else 0
            else:
                return {"ok": False, "error": f"unexpected batch call {service}.{method}"}
            out.append({"ok": True, "value": val})
        return {"ok": True, "kind": "batch", "value": out}

    def call(self, service, method, *args, **kwargs):
        raise AssertionError(f"批量读取应一次完成，不应逐项调用 {service}.{method}")

    def eval(self, js):
        if "2_1_14" in js:
            self.xt_writes += 1
            if self.mutate:
                self.pet["curGiftPower"] = int(self.pet.get("curGiftPower") or 0) + 5
                self.pet["giftDesc"] = "天赋变化后"
                self.gold -= 15000
                self.dtc += 1
            return {"ok": True, "params": {"r": 1}}
        return {"ok": False, "error": "unexpected eval"}


def test_talent_uses_single_batch_before_and_after_write():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    c = BatchTalentClient(pet=pet, gold=20000, dtc=4)
    out = mod.run_talent_task(c, 9, apply=True, settle_seconds=0)
    assert out["ok"] is True and out["applied"] is True
    assert out["after"]["talentPower"] == 14 and out["after"]["goldBalance"] == 5000
    assert out["delta"]["talentPower"] == 5 and out["delta"]["cultivateCountToday"] == 1
    assert len(c.batch_calls) == 2 and c.xt_writes == 1
    assert len(c.batch_calls[0]) == 3 and len(c.batch_calls[1]) == 3
    print("  ok  天赋培养前后各用一次批量读取替代逐项查询")


def test_talent_batch_readback_still_validates_unchanged_state():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    c = BatchTalentClient(pet=pet, gold=20000, dtc=4, mutate=False)
    out = mod.run_talent_task(c, 9, apply=True, settle_seconds=0)
    assert out["applied"] is True and out["ok"] is False
    assert any("今日培养次数未按预期" in e for e in out["errors"])
    assert any("金币未按预期扣减" in e for e in out["errors"])
    assert len(c.batch_calls) == 2 and c.xt_writes == 1
    print("  ok  批量回读仍校验天赋次数与金币扣减")


class EquipmentInfoClient:
    """装备定义静态/动态分离读取假客户端。"""

    def __init__(self):
        self.evals = []

    def call(self, service, method, *args, **kwargs):
        return {"ok": False, "error": "unexpected call"}

    def eval(self, js):
        import re
        self.evals.append(js)
        if "getEquipmentInfoByDefineId" in js and "PetDataService" not in js:
            did = int(re.search(r"const id = (\d+);", js).group(1))
            return {
                "defineId": did, "name": "杀破狼", "desc": "", "canEquip": True,
                "canAbsorbed": False, "equipmentType": 0, "exclusive": True,
                "maxLevel": 6, "idAfterBreak": 2, "breakCostStoneNum": 2,
                "breakTargetName": "天狼",
            }
        if "validateExclusiveByRace" in js:
            pet_id = int(re.search(r"getMyPetByPetId\((\d+)\)", js).group(1))
            return {"exclusiveOk": pet_id != 9, "breakable": pet_id == 9}
        return {"error": "unexpected eval"}


def test_equipment_info_splits_static_cache_and_pet_checks():
    mod = load_mod()
    c = EquipmentInfoClient()
    first = mod.read_equipment_info(c, 1, 9)
    assert first["name"] == "杀破狼" and first["exclusiveOk"] is False
    assert first["breakable"] is True and first["equipable"] is False
    assert len(c.evals) == 2
    second = mod.read_equipment_info(c, 1, 10)
    assert second["exclusiveOk"] is True and second["breakable"] is False
    assert second["equipable"] is True
    assert len(c.evals) == 3, "同 defineId 的静态定义应命中缓存，只重查宠物相关字段"
    assert mod.read_equipment_static_info(c, 1)["breakCostStoneNum"] == 2
    assert len(c.evals) == 3
    mod.clear_static_caches()
    assert mod.read_equipment_static_info(c, 1)["name"] == "杀破狼"
    assert len(c.evals) == 4
    print("  ok  装备定义静态字段缓存复用，仅专属适配/可突破按宠物实时查询")


def test_write_timeout_readback_confirmation():
    mod = load_mod()

    class TimeoutLevelClient(FakeClient):
        def __init__(self, confirmed):
            super().__init__(
                pet={"id": 9, "raceId": 100, "name": "测试精灵", "level": 1, "battlePower": 10},
                exp_pool=1000, exp_table={1: 100, 2: 300})
            self.confirmed = confirmed

        def call(self, service, method, *args, **kwargs):
            if (service, method) == ("PetExpPoolService", "levelUp"):
                if self.confirmed:
                    super().call(service, method, *args, **kwargs)
                else:
                    self.calls.append((service, method, args, kwargs))
                return {"ok": False, "error": "XT timeout"}
            return super().call(service, method, *args, **kwargs)

    out_ok = mod.run_task(TimeoutLevelClient(True), 9, "one", apply=True, settle_seconds=0)
    assert out_ok["ok"] is True and out_ok["applied"] is True
    assert out_ok["writeAttempted"] == 1 and out_ok["writeOk"] == 0
    assert out_ok["ambiguousWrite"] == 1 and out_ok["ambiguousConfirmedWrite"] == 1
    assert out_ok["ambiguousPendingWrite"] == 0
    assert out_ok["verifiedByReadback"] is True and out_ok["warnings"]
    assert out_ok["after"]["level"] == 2 and out_ok["delta"]["level"] == 1

    out_bad = mod.run_task(TimeoutLevelClient(False), 9, "one", apply=True, settle_seconds=0)
    assert out_bad["ok"] is False and out_bad["ambiguousWrite"] == 1
    assert out_bad["ambiguousConfirmedWrite"] == 0 and out_bad["ambiguousPendingWrite"] == 1
    assert out_bad["verifiedByReadback"] is False
    assert any("写后回读未确认成功" in e for e in out_bad["errors"])
    print("  ok  升级写超时：回读生效确认成功，回读未变报不确定失败")


def test_service_write_timeout_and_ambiguous_r_readback():
    mod = load_mod()

    class TimeoutExpClient(FakeClient):
        def call(self, service, method, *args, **kwargs):
            if (service, method) == ("PetExpPoolService", "switchExp"):
                super().call(service, method, *args, **kwargs)
                return {"ok": False, "error": "timeout"}
            return super().call(service, method, *args, **kwargs)

    c1 = TimeoutExpClient(exp_pool=603, exp_fruits={177: 11, 974: 44})
    out1 = mod.run_exp_convert_task(c1, 450000, apply=True, settle_seconds=0)
    assert out1["ok"] is True and out1["applied"] is True
    assert out1["writeAttempted"] == 1 and out1["ambiguousWrite"] == 1
    assert out1["ambiguousConfirmedWrite"] == 1 and out1["ambiguousPendingWrite"] == 0
    assert out1["verifiedByReadback"] is True
    assert out1["after"]["expPool"] > 450000

    class MissingRTalentClient(FakeTalentClient):
        def eval(self, js):
            res = super().eval(js)
            if "2_1_14" in js:
                return {"ok": True, "params": {}}
            return res

    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    c2 = MissingRTalentClient(pet=pet, gold=20000, dtc=4)
    out2 = mod.run_talent_task(c2, 9, apply=True, settle_seconds=0)
    assert out2["ok"] is True and out2["applied"] is True
    assert out2["ambiguousWrite"] == 1 and out2["ambiguousConfirmedWrite"] == 1
    assert out2["verifiedByReadback"] is True and out2["warnings"]

    class DollarTalentClient(FakeTalentClient):
        def eval(self, js):
            res = super().eval(js)
            if "2_1_14" in js:
                return {"ok": True, "params": {"r": 1, "$": 2}}
            return res

    c3 = DollarTalentClient(pet=pet, gold=20000, dtc=4)
    out3 = mod.run_talent_task(c3, 9, apply=True, settle_seconds=0)
    assert out3["ok"] is True and out3["ambiguousWrite"] == 1
    assert out3["ambiguousConfirmedWrite"] == 1 and out3["verifiedByReadback"] is True
    print("  ok  服务写超时/缺 r/$ 回包按不确定写处理并由回读确认")


def test_definite_fail_does_not_readback():
    mod = load_mod()
    pet = {"id": 9, "raceId": 100, "name": "测试精灵", "gift": 4, "curGiftPower": 9,
           "maxGiftPower": 972, "petBuild": {"pro_gifted": {"sequence": "1#2#3"}}}
    client = FakeTalentClient(pet=pet, gold=20000, dtc=4, reject_code=3)
    out = mod.run_talent_task(client, 9, apply=True, settle_seconds=0)
    assert out["ok"] is False and out["applied"] is False
    assert out["writeAttempted"] == 1 and out["writeOk"] == 0
    assert out["ambiguousWrite"] == 0 and out["ambiguousConfirmedWrite"] == 0
    assert out["verifiedByReadback"] is False
    print("  ok  服务端明确拒绝（r!=1）不进入回读确认")


def test_nonfatal_3_dollar_reject_helpers():
    mod = load_mod()
    for fn in (mod.stargod_wear_reject_reason, mod.stargod_reject_reason,
               mod.stargod_unlock_reject_reason, mod.starwheel_reject_reason,
               mod.source_reject_reason, mod.badge_reject_reason,
               mod.proficient_reject_reason, mod.equipment_reject_reason):
        assert fn({"r": 1, "$": "3--117"}) == "", fn.__name__
        assert fn({"r": 1, "$": "1-1000"}) != "", fn.__name__
        assert fn({"r": 2, "$": "3--117"}) != "", fn.__name__
    print("  ok  3 类 $ 提示不阻断养成写回包")


def main():
    test_compute_target_level()
    test_browser_helper_delegation()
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
    test_static_config_caches_reuse_and_reset()
    test_static_config_failures_are_not_cached()
    test_talent_uses_single_batch_before_and_after_write()
    test_talent_batch_readback_still_validates_unchanged_state()
    test_equipment_info_splits_static_cache_and_pet_checks()
    test_write_timeout_readback_confirmation()
    test_service_write_timeout_and_ambiguous_r_readback()
    test_definite_fail_does_not_readback()
    test_nonfatal_3_dollar_reject_helpers()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
