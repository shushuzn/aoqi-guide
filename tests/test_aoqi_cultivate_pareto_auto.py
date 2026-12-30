#!/usr/bin/env python3
"""aoqi-cultivate-pareto-auto.py 自动培养循环控制回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod(name, filename):
    path = os.path.join(SCRIPTS, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeCult:
    def __init__(self):
        self.calls = []
        self.left = 1

    def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                 auto_convert_exp=False):
        self.calls.append(("levelup", pid, mode, apply, auto_convert_exp))
        ok = self.left > 0
        if ok:
            self.left -= 1
        return {"ok": ok, "applied": ok, "errors": [] if ok else ["经验池不足"],
                "plan": {"targetLevel": 2}, "after": {"battlePower": 2000}, "delta": {"level": 1}}


class FakePareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "levelup"}]}]}

    def state_freshness(self, state, max_age):
        return {}


def sample_state():
    return {"pets": [{"id": 9, "name": "测试精灵"}]}


def test_auto_applies_until_blocked_and_respects_apply_flag():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_test", "aoqi-cultivate-pareto-auto.py")
    cult = FakeCult()
    out = mod.run_auto(object(), cult, FakePareto(), sample_state(), apply=True,
                       settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 1
    assert [c[2] for c in cult.calls] == ["max"]
    assert all(c[3] is True for c in cult.calls)
    assert all(c[4] is True for c in cult.calls)
    assert out["actions"][0]["applied"] is True
    print("  ok  自动培养执行一次满级写入后停止该操作")


def test_auto_honors_max_actions():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_test2", "aoqi-cultivate-pareto-auto.py")
    cult = FakeCult()
    cult.left = 5
    out = mod.run_auto(object(), cult, FakePareto(), sample_state(), apply=True,
                       settle_seconds=0, max_actions=1)
    assert out["actionCount"] == 1
    assert out["stopReasons"] and "动作上限" in out["stopReasons"][0]
    print("  ok  自动培养达到动作上限后停止")



class EmptyPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": []}]}



class TwinkleCult:
    def __init__(self):
        self.calls = []

    def read_pet(self, client, pid, timeout_ms=0):
        return {"id": pid}

    def starwheel_twinkle_meta(self, pet):
        return {
            "hasStructure": True, "maxCount": 2, "twinkledChains": [1],
            "senior": {
                1: {"isLighted": True, "isTwinkled": True},
                2: {"isLighted": True, "isTwinkled": False},
                3: {"isLighted": True, "isTwinkled": False},
            },
        }

    def run_starwheel_twinkle_task(self, client, pid, chains_raw, apply=False,
                                   settle_seconds=0, timeout_ms=0):
        self.calls.append(("starwheel-twinkle", pid, chains_raw, apply))
        return {"ok": True, "applied": apply, "errors": [], "plan": {"twinkleChains": [1, 2]},
                "after": {"battlePower": 2100}, "delta": {"twinkledChains": [2]}}


def test_auto_twinkle_fills_new_senior_chain_and_keeps_existing():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_twinkle", "aoqi-cultivate-pareto-auto.py")
    cult = TwinkleCult()
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "astrolabe": {"chainCount": 1, "slotCount": 2, "lightedCount": 2}}]}
    out = mod.run_auto(object(), cult, EmptyPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == [("starwheel-twinkle", 9, "1,2", True)]
    assert out["actionCount"] == 1
    assert out["actions"][0]["op"] == "starwheel-twinkle"
    assert mod.choose_twinkle_chains({"hasStructure": True, "maxCount": 1, "twinkledChains": [1],
                                      "senior": {2: {"isLighted": True, "isTwinkled": False}}}) is None
    print("  ok  自动培养补足星轮闪耀并保留原有已闪耀链")


class ProfCult:
    def __init__(self):
        self.calls = []
        self.upgrades_left = 1

    def read_proficient_candidates(self, client, race_id, timeout_ms=0):
        return {"raceId": race_id, "recProficient": 2, "suitProficient": [1, 2, 3]}

    def run_proficient_task(self, client, pid, action, mode, proficient_id, keep_level,
                            apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((action, pid, proficient_id, apply))
        if action == "select":
            return {"ok": True, "applied": apply, "errors": [],
                    "plan": {"action": "select", "proficientId": proficient_id, "mode": mode},
                    "after": {"battlePower": 2100}}
        ok = self.upgrades_left > 0
        if ok:
            self.upgrades_left -= 1
        return {"ok": ok, "applied": apply and ok, "errors": [] if ok else ["专精已满级"],
                "plan": {"action": "upgrade", "proficientId": proficient_id, "mode": mode},
                "after": {"battlePower": 2200}}


def test_auto_proficient_selects_recommended_then_upgrades():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_prof", "aoqi-cultivate-pareto-auto.py")
    cult = ProfCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "raceId": 1009,
                       "proficient": {"id": 0, "maxPower": 200}}]}
    out = mod.run_auto(object(), cult, EmptyPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert [c[0] for c in cult.calls] == ["select", "upgrade", "upgrade"]
    assert cult.calls[0][2] == 2
    assert out["actionCount"] == 2
    print("  ok  自动培养专精优先选官方推荐并继续升级")


class EquipCult:
    def __init__(self):
        self.calls = []
        self.levelup_left = 1

    def run_equipment_task(self, client, pid, slot, action, define_id, level,
                           apply=False, settle_seconds=0, timeout_ms=0, equipment_materials=None):
        self.calls.append((action, pid, slot, apply))
        if action == "levelup":
            ok = self.levelup_left > 0
            if ok:
                self.levelup_left -= 1
        else:
            ok = True
        return {"ok": ok, "applied": apply and ok, "errors": [] if ok else ["源兽经验未满"],
                "plan": {"action": action, "slot": slot}, "after": {"battlePower": 2300}}


def test_auto_equipment_levelup_and_breakthrough_on_active_slots():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_equip", "aoqi-cultivate-pareto-auto.py")
    cult = EquipCult()
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "equipment": {"slots": [{"slotState": 1, "equipment": {"id": 5, "level": 1}}]}}]}
    out = mod.run_auto(object(), cult, EmptyPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert [(c[0], c[2]) for c in cult.calls] == [("levelup", 0), ("levelup", 0), ("breakthrough", 0)]
    assert out["actionCount"] == 2
    print("  ok  自动培养对已有装备槽位执行升星后突破")


class FrontierPareto:
    def __init__(self, ops):
        self.ops = ops

    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": op} for op in self.ops]}]}

    def state_freshness(self, state, max_age):
        return {}


class EquipCandidateCult:
    def __init__(self):
        self.calls = []
        self.leveled = set()
        self.broke = set()

    def run_equipment_task(self, client, pid, slot, action, define_id, level,
                           apply=False, settle_seconds=0, timeout_ms=0, equipment_materials=None):
        self.calls.append((action, pid, slot, define_id, level, apply))
        if action == "levelup":
            if slot in self.leveled:
                return {"ok": False, "applied": False, "errors": ["已满级"]}
            self.leveled.add(slot)
        if action == "breakthrough":
            if slot in self.broke:
                return {"ok": False, "applied": False, "errors": ["已突破"]}
            self.broke.add(slot)
        return {"ok": True, "applied": apply, "errors": [],
                "plan": {"action": action, "slot": slot, "defineId": define_id, "level": level},
                "after": {"battlePower": 2300}}


class WeightedEquipPareto:
    def analyze(self, state):
        return {"frontier": [{
            "petId": 9,
            "priorityActions": [
                {"op": "equipment", "slot": 1,
                 "args": ["--slot", "1", "--equipment-action", "levelup"],
                 "priorityScore": 20.0},
                {"op": "equipment", "slot": 0,
                 "args": ["--slot", "0", "--equipment-action", "levelup"],
                 "priorityScore": 50.0},
            ],
            "nextActions": [{"op": "equipment"}],
        }]}


def test_auto_equipment_active_slots_follow_weighted_priority():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_equip_order", "aoqi-cultivate-pareto-auto.py")
    cult = EquipCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "equipment": {"slots": [
        {"slotState": 1, "equipment": {"id": 5, "level": 1}},
        {"slotState": 1, "equipment": {"id": 6, "level": 1}},
    ]}}]}
    mod.run_auto(object(), cult, WeightedEquipPareto(), state, apply=True,
                 settle_seconds=0, max_actions=10)
    levelups = [c for c in cult.calls if c[0] == "levelup"]
    assert levelups and levelups[0][2] == 0
    print("  ok  装备已装备槽位执行顺序按加权 priorityScore 排序")


def test_auto_equips_unique_equipment_candidate_in_empty_slot():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_equip_fill", "aoqi-cultivate-pareto-auto.py")
    cult = EquipCandidateCult()
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "equipment": {"effective": True, "slots": [{"slotState": 1, "equipment": None}],
                                     "candidates": [{"defineId": 7, "name": "唯一源兽", "maxLevel": 3,
                                                     "levels": [3, 2], "count": 2}]}}]}
    out = mod.run_auto(object(), cult, FrontierPareto(["equipment"]), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls[0] == ("equip", 9, 0, 7, 3, True)
    assert ("levelup", 9, 0, None, None, True) in cult.calls
    assert ("breakthrough", 9, 0, None, None, True) in cult.calls
    assert out["actionCount"] == 3

    cult2 = EquipCandidateCult()
    state["pets"][0]["equipment"]["slots"] = [{"slotState": 1, "equipment": None}]
    state["pets"][0]["equipment"]["candidates"].append(
        {"defineId": 8, "name": "第二源兽", "maxLevel": 1, "levels": [1], "count": 1})
    out2 = mod.run_auto(object(), cult2, FrontierPareto(["equipment"]), state, apply=True,
                        settle_seconds=0, max_actions=10)
    assert cult2.calls[0] == ("equip", 9, 0, 7, 3, True)
    assert out2["actionCount"] == 3
    print("  ok  空装备槽按最高星级装配并在同轮继续升星/突破")


def test_auto_twinkle_uses_snapshot_senior_without_live_read():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_twinkle_snapshot", "aoqi-cultivate-pareto-auto.py")

    class SnapshotTwinkleCult:
        def __init__(self):
            self.calls = []

        def read_pet(self, client, pid, timeout_ms=0):
            raise AssertionError("快照已有资深星迹信息时不应读取实时星轮")

        def run_starwheel_twinkle_task(self, client, pid, chains_raw, apply=False,
                                       settle_seconds=0, timeout_ms=0):
            self.calls.append((pid, chains_raw, apply))
            return {"ok": True, "applied": apply, "errors": [], "delta": {"battlePower": 10}}

    cult = SnapshotTwinkleCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 2, "slotCount": 4, "lightedCount": 4, "twinkledCount": 1,
        "maxTwinkleCounts": 2,
        "chains": [{"index": 1, "slots": [{}, {}]}, {"index": 2, "slots": [{}, {}]}],
        "senior": [
            {"chainIndex": 1, "slotIndex": 1, "isLighted": True, "isTwinkled": True},
            {"chainIndex": 2, "slotIndex": 1, "isLighted": True, "isTwinkled": False},
        ],
    }}]}
    out = mod.run_auto(object(), cult, EmptyPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == [(9, "1,2", True)]
    assert out["actionCount"] == 1

    cult2 = SnapshotTwinkleCult()
    state["pets"][0]["astrolabe"]["maxTwinkleCounts"] = 1
    out2 = mod.run_auto(object(), cult2, EmptyPareto(), state, apply=True,
                        settle_seconds=0, max_actions=10)
    assert cult2.calls == [] and out2["actionCount"] == 0
    print("  ok  星轮闪耀优先用快照资深星迹判断，无可闪耀时不读实时星轮")


class StargodWearCult:
    def __init__(self):
        self.calls = []

    def run_stargod_wear_task(self, client, pid, slot, action, define_id, apply=False,
                              settle_seconds=0, timeout_ms=0):
        self.calls.append((action, pid, slot, define_id, apply))
        return {"ok": True, "applied": apply, "errors": [],
                "plan": {"action": action, "slot": slot, "defineId": define_id},
                "after": {"battlePower": 2400}}


class StargodEquipPareto:
    def analyze(self, state):
        return {"frontier": [{
            "petId": 9, "nextActions": [{"op": "stargod"}],
            "details": {"stargodEquipTarget": {"slot": 0, "defineId": 31}},
        }]}


def test_auto_equips_stargod_from_snapshot_target():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_stargod_equip", "aoqi-cultivate-pareto-auto.py")
    cult = StargodWearCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"slots": [
        {"index": 0, "state": 1, "defineId": 0, "level": 0, "quality": 0},
    ]}}]}
    out = mod.run_auto(object(), cult, StargodEquipPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == [("equip", 9, 0, 31, True)]
    assert out["actionCount"] == 1
    print("  ok  快照发现唯一适配星神时自动穿戴")


class NoCallCult:
    def run_talent_task(self, *args, **kwargs):
        raise AssertionError("余额预检不足时不应调用天赋接口")

    def run_stargod_task(self, *args, **kwargs):
        raise AssertionError("余额预检不足时不应调用星神升级接口")


def test_auto_preflight_skips_insufficient_balances():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_preflight", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "talent": {"level": 0},
                       "powerBreakdown": {"giftPower": 800, "maxGiftPower": 972},
                       "stargod": {"maxLevel": 8, "slots": [
                           {"index": 0, "state": 1, "defineId": 11, "level": 1, "quality": 6}]}}],
             "balances": {"gold": 500, "items": {"90": 100}}}
    out = mod.run_auto(object(), NoCallCult(), FrontierPareto(["talent", "stargod"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0 and out["preflightSkipped"] == 2
    reasons = {b["op"] for b in out["preflightBlocks"]}
    assert reasons == {"talent", "stargod"}
    print("  ok  扫描余额预检不足时不调用天赋与星神接口")


class StarwheelAfterCult:
    def __init__(self):
        self.calls = []

    def read_pet(self, client, pid, timeout_ms=0):
        raise AssertionError("星轮点亮结果已回传 senior，不再实时读取")

    def run_starwheel_task(self, client, pid, chain, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append(("starwheel", pid, apply))
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2200, "maxTwinkleCounts": 2, "senior": [
                    {"chainIndex": 1, "slotIndex": 1, "defineId": 101, "isLighted": True, "isTwinkled": True},
                    {"chainIndex": 2, "slotIndex": 1, "defineId": 102, "isLighted": True, "isTwinkled": False},
                ]}, "delta": {"lightedCount": 1}}

    def run_starwheel_twinkle_task(self, client, pid, chains_raw, apply=False,
                                   settle_seconds=0, timeout_ms=0):
        self.calls.append(("twinkle", pid, chains_raw, apply))
        return {"ok": True, "applied": apply, "errors": [], "plan": {"twinkleChains": [1, 2]},
                "after": {"battlePower": 2210}, "delta": {"twinkledChains": [2]}}


def test_auto_uses_starwheel_result_senior_for_twinkle():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_starwheel_after", "aoqi-cultivate-pareto-auto.py")
    cult = StarwheelAfterCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 2, "slotCount": 4, "lightedCount": 3, "twinkledCount": 1, "maxTwinkleCounts": 2,
        "chains": [{"index": 1, "slots": [{}, {}]}, {"index": 2, "slots": [{}, {}]}],
        "senior": [{"chainIndex": 1, "slotIndex": 1, "isLighted": True, "isTwinkled": True}],
    }}]}
    out = mod.run_auto(object(), cult, FrontierPareto(["starwheel"]), state, apply=True,
                       settle_seconds=0, max_actions=10, max_loops_per_op=1)
    assert cult.calls == [("starwheel", 9, True), ("twinkle", 9, "1,2", True)]
    assert out["actionCount"] == 2
    print("  ok  星轮点亮结果回传 senior 后直接用于闪耀判断")


def test_allocate_action_caps_weights_actions_and_benefit():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_caps", "aoqi-cultivate-pareto-auto.py")
    frontier = [
        {"petId": 1, "nextActions": [{"op": "levelup", "priorityScore": 0.1}]},
        {"petId": 2, "nextActions": [{"op": "stargod", "priorityScore": 0.7},
                                     {"op": "badge", "priorityScore": 0.2},
                                     {"op": "source", "priorityScore": 0.2},
                                     {"op": "equipment", "priorityScore": 0.1}]},
    ]
    caps = mod.allocate_action_caps(frontier, 5)
    assert sum(caps.values()) == 5 and caps[2] > caps[1]
    print("  ok  多精灵动作预算按可行动动作数与最高收益分加权分配")


class PriorityScheduleCult:
    def __init__(self):
        self.calls = []

    def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                 auto_convert_exp=False):
        self.calls.append(("levelup", mode))
        return {"ok": False, "applied": False, "errors": ["经验不足"]}

    def run_source_task(self, client, pid, part, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append(("source", part, mode))
        return {"ok": False, "applied": False, "errors": ["材料不足"]}

    def run_talent_task(self, client, pid, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append(("talent",))
        return {"ok": False, "applied": False, "errors": ["金币不足"]}


class PrioritySchedulePareto:
    def analyze(self, state):
        return {"frontier": [{
            "petId": 9,
            "nextActions": [{"op": "levelup"}, {"op": "source"}, {"op": "talent"}],
            "priorityActions": [
                {"op": "levelup", "priorityScore": 10},
                {"op": "source", "priorityScore": 100},
                {"op": "talent", "priorityScore": 999},
            ],
        }]}


def test_schedule_orders_blocks_by_priority_and_keeps_talent_last():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_schedule", "aoqi-cultivate-pareto-auto.py")
    cult = PriorityScheduleCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "talent": {"level": 1},
                       "powerBreakdown": {"giftPower": 100, "maxGiftPower": 1000}}]}
    out = mod.run_auto(object(), cult, PrioritySchedulePareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert out["ok"] is True
    # 源兽(100) 先于等级(10)，金币天赋即使分数最高也固定最后
    assert [c[0] for c in cult.calls] == ["source", "source", "source", "source",
                                          "levelup", "talent"]
    # 等级 max 返回经验不足后不再依次探测 ten / one
    assert [c for c in cult.calls if c[0] == "levelup"] == [("levelup", "max")]
    print("  ok  各培养块按优先级调度，天赋固定最后且经验不足不再多模式探测")


class StargodEquipThenUpgradeCult:
    STARGOD_SLOT_UPGRADE_COST = (0, 960, 960, 1920, 3840, 3840, 5800, 6900)

    def __init__(self):
        self.calls = []

    def run_stargod_wear_task(self, client, pid, slot, action, define_id, apply=False,
                              settle_seconds=0, timeout_ms=0):
        self.calls.append(("equip", slot, define_id))
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2400}}

    def run_stargod_task(self, client, pid, slot, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append(("upgrade", slot, mode))
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2500}}


class StargodTargetsPareto:
    def analyze(self, state):
        return {"frontier": [{
            "petId": 9, "nextActions": [{"op": "stargod"}],
            "details": {"stargodEquipTargets": [
                {"slot": 0, "defineId": 31, "quality": 6},
                {"slot": 1, "defineId": 32, "quality": 6},
            ]},
        }]}


def test_auto_stargod_equip_updates_slots_and_upgrades_same_round():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sg_equip", "aoqi-cultivate-pareto-auto.py")
    cult = StargodEquipThenUpgradeCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"maxLevel": 8, "slots": [
        {"index": 0, "state": 1, "defineId": 0, "level": 0, "quality": 0},
        {"index": 1, "state": 1, "defineId": 0, "level": 0, "quality": 0},
    ]}}]}
    out = mod.run_auto(object(), cult, StargodTargetsPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls[:2] == [("equip", 0, 31), ("equip", 1, 32)]
    assert ("upgrade", 0, "max") in cult.calls and ("upgrade", 1, "max") in cult.calls
    assert out["actionCount"] >= 4
    print("  ok  多空星神槽按类型配对穿戴后同轮继续升级")


class NoCallPreflightCult:
    def read_pet(self, *a, **k):
        return {}

    def run_starwheel_task(self, *a, **k):
        raise AssertionError("星轮金豆为 0 时不应调用点亮接口")

    def run_starwheel_breakthrough_task(self, *a, **k):
        raise AssertionError("星轮突破石为 0 时不应调用突破接口")

    def run_badge_task(self, *a, **k):
        raise AssertionError("元魂材料为 0 时不应调用元魂接口")

    def run_proficient_task(self, *a, **k):
        raise AssertionError("潜能果为 0 时不应调用专精接口")

    def run_equipment_task(self, *a, **k):
        raise AssertionError("装备养成材料为 0 时不应调用装备接口")


def test_preflight_skips_all_subsystem_calls_when_balances_zero():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_zero_preflight", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "astrolabe": {"canBreakthrough": True, "breakthrough": False,
                                     "chainCount": 0, "slotCount": 0},
                       "yuanhun": {"slotLength": 1, "slots": [
                           {"jobLevel": 0, "jobMaxLevel": 5, "exclusiveId": 0,
                            "isActivateExclusive": False}]},
                       "proficient": {"id": 1, "maxPower": 100},
                       "equipment": {"slots": [
                           {"slotState": 1, "equipment": {"id": 5, "level": 1}}],
                           "candidates": []}}],
             "balances": {"gold": 0, "goldBean": 0,
                          "items": {"90": 0, "1350": 0, "1384": 0, "1098": 0, "3194": 0}}}
    ops = ["starwheel", "starwheel-breakthrough", "badge", "proficient", "equipment"]
    out = mod.run_auto(object(), NoCallPreflightCult(), FrontierPareto(ops), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    ops_hit = {b["op"] for b in out["preflightBlocks"]}
    assert {"starwheel", "starwheel-breakthrough", "badge",
            "equipment-levelup", "equipment-breakthrough", "proficient"} <= ops_hit
    print("  ok  扫描余额预检覆盖星轮/元魂/专精/装备，余额为零时不调用写接口")


def test_blocked_cache_rejects_repo_inside_path():
    mod = load_mod("aoqi_cultivate_pareto_auto_blocked_guard", "aoqi-cultivate-pareto-auto.py")
    inside = os.path.join(ROOT, "blocked-cache-inside-test.json")
    try:
        mod.save_blocked_cache(inside, {"x": "timeout"}, {"savedAt": 1})
    except ValueError as e:
        assert "仓库外" in str(e), str(e)
    else:
        raise AssertionError("阻断缓存写入仓库内路径必须被拒绝")
    assert not os.path.exists(inside)
    src_path = os.path.join(SCRIPTS, "aoqi-cultivate-pareto-auto.py")
    src = open(src_path, encoding="utf-8").read()
    assert 'label="--blocked-cache"' in src and "assert_outside_repo" in src
    print("  ok  阻断缓存仓库内路径被拒绝，--blocked-cache 走共享仓库外校验")


def test_persistent_blocked_cache_roundtrip_and_balance_invalidation():
    import json as _json
    import tempfile
    mod = load_mod("aoqi_cultivate_pareto_auto_for_cache_io", "aoqi-cultivate-pareto-auto.py")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "blocked.json")
        cache = {"stargod:9:0:step": "微灵星元不足"}
        meta = {"stargod:9:0:step": {"savedAt": 1000.0, "balanceHash": "aaa"}}
        mod.save_blocked_cache(path, cache, meta)
        loaded, lmeta = mod.load_blocked_cache(path, ttl_hours=24, now=1001.0)
        assert loaded == cache and lmeta["stargod:9:0:step"]["balanceHash"] == "aaa"
        assert mod.filter_blocked_cache(loaded, lmeta, "aaa", ttl_hours=24, now=1001.0) == cache
        assert mod.filter_blocked_cache(loaded, lmeta, "bbb", ttl_hours=24, now=1001.0) == {}
        assert mod.filter_blocked_cache(loaded, lmeta, "aaa", ttl_hours=24,
                                        now=1000.0 + 25 * 3600) == {}
        data = _json.load(open(path, encoding="utf-8"))
        assert data["entries"]["stargod:9:0:step"]["reason"] == "微灵星元不足"
    print("  ok  阻断缓存持久化读取、余额指纹失效与 TTL 过期")




def test_blocked_cache_malformed_entries_ignored_not_crash():
    import json as _json
    import tempfile
    mod = load_mod("aoqi_cultivate_pareto_auto_for_cache_corrupt", "aoqi-cultivate-pareto-auto.py")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "blocked.json")
        for raw in ("{bad", "[]", '{"schema": "aoqi-cultivate-blocked-cache/1", "entries": {}}'):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(raw)
            assert mod.load_blocked_cache(path, ttl_hours=24, now=1001.0) == ({}, {})
        with open(path, "w", encoding="utf-8") as fh:
            _json.dump({"schema": "aoqi-cultivate-blocked-cache/2", "entries": {
                "ok": {"reason": "材料不足", "savedAt": 1000, "balanceHash": "aaa"},
                "badSaved": {"reason": "坏时间", "savedAt": "bad"},
                "notDict": "bad",
                "nan": {"reason": "NaN", "savedAt": "nan"},
            }}, fh)
        loaded, meta = mod.load_blocked_cache(path, ttl_hours=24, now=1001.0)
        assert list(loaded) == ["ok"] and loaded["ok"] == "材料不足"
        assert set(meta) == {"ok"}
        assert mod.filter_blocked_cache({"a": "r"}, {"a": {"savedAt": "bad"}}, "") == {}
        assert mod.filter_blocked_cache({"a": "r"}, {"a": "bad"}, "") == {}
        assert mod.filter_blocked_cache("bad", "bad", "") == {}
    print("  ok  阻断缓存损坏条目/非法 schema 安全忽略，不因坏时间戳崩溃")


class PartialScan:
    def __init__(self):
        self.calls = []

    def build_scan_js(self, eras, throttle_ms, pet_ids=None):
        self.calls.append(list(pet_ids) if pet_ids else None)
        return "js"


class PartialClient:
    def __init__(self, scan):
        self.scan = scan
        self.eval_calls = 0

    def eval(self, js):
        self.eval_calls += 1
        if self.scan.calls[-1]:
            return {"pets": [{"id": 9, "name": "测试精灵"}], "balances": {"gold": 100}}
        return {"pets": [{"id": 9, "name": "测试精灵"}, {"id": 10, "name": "旁观精灵"}],
                "balances": {"gold": 100}}


def test_run_rounds_partial_rescan_and_preflight_audit():
    import tempfile
    mod = load_mod("aoqi_cultivate_pareto_auto_for_partial_scan", "aoqi-cultivate-pareto-auto.py")
    scan = PartialScan()
    client = PartialClient(scan)
    cult = SequenceCult()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "blocked.json")
        out = mod.run_rounds(client, cult, FakePareto(), scan, ["灵初"], apply=True,
                             settle_seconds=0, max_actions=10, max_rounds=3,
                             blocked_cache_path=path)
        assert scan.calls[0] is None and scan.calls[1] == [9]
        assert "attemptCount" in out and "preflightSkipped" in out
        assert os.path.exists(path)
    print("  ok  多轮第二轮起按上轮写入精灵局部重扫，并输出尝试/预检审计字段")


def test_run_rounds_aggregates_preflight_audit():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_round_preflight", "aoqi-cultivate-pareto-auto.py")

    class ProfPareto:
        def analyze(self, state):
            return {"frontier": [{"petId": 9, "nextActions": [{"op": "proficient"}]}]}

        def state_freshness(self, state, max_age):
            return {}

    class ProfClient:
        def eval(self, js):
            return {"pets": [{"id": 9, "name": "测试精灵", "proficient": {"id": 1},
                              "powerBreakdown": {"proficientPower": 0,
                                                 "maxProficientPower": 100}}],
                    "balances": {"items": {"1098": 0}}}

    class ProfScan:
        def build_scan_js(self, eras, throttle_ms):
            return "js"

    class ProfCult:
        def run_proficient_task(self, *a, **k):
            raise AssertionError("潜能果为 0 时不应调用专精写入")

    out = mod.run_rounds(ProfClient(), ProfCult(), ProfPareto(), ProfScan(), ["灵初"],
                         apply=True, settle_seconds=0, max_actions=10, max_rounds=0,
                         blocked_cache_path=None)
    assert out["preflightSkipped"] == 1
    assert out["preflightBlocks"] and out["preflightBlocks"][0]["op"] == "proficient"
    assert out["preflightBlocks"][0]["round"] == 1
    assert out["rounds"][0]["preflightSkipped"] == 1
    print("  ok  多轮结果聚合 preflight 跳过次数与阻断明细")


def test_attempt_budget_stops_non_cacheable_retries():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_attempt_budget", "aoqi-cultivate-pareto-auto.py")

    class RetryCult:
        def __init__(self):
            self.calls = 0

        def run_source_task(self, client, pid, part, mode, apply=False, settle_seconds=0, timeout_ms=0):
            self.calls += 1
            return {"ok": False, "applied": False, "errors": ["星迹未点亮"]}

    cult = RetryCult()
    state = {"pets": [{"id": 9, "name": "测试精灵"}]}
    out = mod.run_auto(object(), cult, FrontierPareto(["source"]), state, apply=True,
                       settle_seconds=0, max_actions=20, max_attempts=3)
    assert cult.calls == 3 and out["attemptCount"] == 3 and out["maxAttempts"] == 3
    assert any("尝试上限" in r for r in out["stopReasons"])
    print("  ok  非缓存失败探测受尝试上限约束")


def test_cacheable_block_error_classification():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_cache_rules", "aoqi-cultivate-pareto-auto.py")
    assert mod.is_cacheable_block_error(["微灵星元不足：需要 960，当前 681"])
    assert mod.is_cacheable_block_error(["元魂已满级：7/7"])
    assert mod.is_cacheable_block_error(["今日金币培养次数已达上限：5/5"])
    assert not mod.is_cacheable_block_error(["请求超时"])
    assert not mod.is_cacheable_block_error(["回读不一致：战力变化"])
    assert not mod.is_cacheable_block_error(["需要激活所有非专属星迹后突破"])
    assert not mod.is_cacheable_block_error([])
    print("  ok  阻断错误缓存分类只覆盖持久阻断")


def test_blocked_cache_skips_repeated_insufficient_probes():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_blocked_cache", "aoqi-cultivate-pareto-auto.py")
    cult = FakeCult()
    cult.left = 0
    cache = {}
    first = mod.run_auto(object(), cult, FakePareto(), sample_state(), apply=True,
                         settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert first["actionCount"] == 0
    assert [c[2] for c in cult.calls] == ["max"]
    assert len(cache) == 1
    calls_before = len(cult.calls)
    second = mod.run_auto(object(), cult, FakePareto(), sample_state(), apply=True,
                          settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert second["actionCount"] == 0
    assert second["skippedBlocked"] == 1
    assert len(cult.calls) == calls_before
    assert second["skippedByOp"] == {"levelup": 1}
    print("  ok  经验池不足阻断仅探测 max 并跨轮缓存")


def test_transient_error_is_not_cached():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_transient", "aoqi-cultivate-pareto-auto.py")

    class TimeoutCult(FakeCult):
        def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                     auto_convert_exp=False):
            self.calls.append(("levelup", pid, mode, apply, auto_convert_exp))
            return {"ok": False, "applied": False, "errors": ["请求超时"]}

    cult = TimeoutCult()
    cache = {}
    for _ in range(2):
        out = mod.run_auto(object(), cult, FakePareto(), sample_state(), apply=True,
                           settle_seconds=0, max_actions=10, blocked_cache=cache)
        assert out["actionCount"] == 0
        assert out["skippedBlocked"] == 0
    assert len(cult.calls) == 6
    assert cache == {}
    print("  ok  超时异常不写入阻断缓存")


class StarCult:
    STARGOD_SLOT_UPGRADE_COST = [0] * 8

    def __init__(self):
        self.calls = []

    def run_stargod_task(self, client, pid, slot, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((slot, mode))
        return {"ok": False, "applied": False, "errors": ["微灵星元不足：需要 960，当前 681"]}

    def read_stargod_slots_live(self, client, pid, timeout_ms=0):
        raise AssertionError("快照已有星神槽时不应回退实时读取")


def test_stargod_uses_snapshot_and_skips_max_slots():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_stargod_snapshot", "aoqi-cultivate-pareto-auto.py")
    cult = StarCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"slots": [
        {"index": 0, "state": 1, "level": 8, "isMaxLevel": True, "quality": 6},
        {"index": 1, "state": 1, "level": 5, "isMaxLevel": False, "quality": 6},
    ]}}]}
    cache = {}
    out = mod.run_auto(object(), cult, FrontierPareto(["stargod"]), state, apply=True,
                       settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert cult.calls == [(1, "max"), (1, "step")]
    assert out["actionCount"] == 0
    second = mod.run_auto(object(), cult, FrontierPareto(["stargod"]), state, apply=True,
                          settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert second["skippedBlocked"] == 2
    assert cult.calls == [(1, "max"), (1, "step")]
    print("  ok  星神优先用快照跳过满级槽并缓存材料阻断")


class SequenceCult:
    """按调用顺序返回：max 成功 → max/ten/one 阻断 → 后续轮全部命中缓存。"""

    def __init__(self):
        self.calls = []

    def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                 auto_convert_exp=False):
        self.calls.append(mode)
        idx = len(self.calls)
        plan = {"maxLevel": (1, 2, 3, 4, 5)[idx - 1]} if idx <= 5 else "blocked"
        if idx == 1:
            return {"ok": True, "applied": True, "errors": [], "plan": plan,
                    "after": {"battlePower": 2000}, "delta": {"level": 1}}
        if idx == 3:
            return {"ok": True, "applied": True, "errors": [], "plan": plan,
                    "after": {"battlePower": 2100}, "delta": {"level": 1}}
        return {"ok": False, "applied": False, "errors": ["材料不足"], "plan": plan}


class FakeScan:
    def __init__(self):
        self.js_calls = []

    def build_scan_js(self, eras, throttle_ms):
        self.js_calls.append((tuple(eras), throttle_ms))
        return "scan"


class FakeClient:
    def __init__(self):
        self.eval_calls = 0

    def eval(self, js):
        self.eval_calls += 1
        return sample_state()


def test_run_rounds_reuses_session_and_blocked_cache():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_rounds", "aoqi-cultivate-pareto-auto.py")
    cult = SequenceCult()
    client = FakeClient()
    scan = FakeScan()
    out = mod.run_rounds(client, cult, FakePareto(), scan, ["灵初"], apply=True,
                         settle_seconds=0, max_actions=10, max_rounds=0)
    assert out["roundCount"] == 3
    assert out["actionCount"] == 2
    assert [r["actionCount"] for r in out["rounds"]] == [1, 1, 0]
    assert [r["skippedBlocked"] for r in out["rounds"]] == [0, 0, 1]
    assert out["skippedBlocked"] == 1
    assert out["blockedCacheSize"] == 3
    assert client.eval_calls == 3
    assert cult.calls == ["max", "max", "ten", "ten", "one"]
    assert scan.js_calls == [(("灵初",), 0)] * 3
    print("  ok  多轮复用登录会话、共享阻断缓存且无写入时停止")


def test_run_rounds_single_round_default_and_action_cap():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_round_cap", "aoqi-cultivate-pareto-auto.py")

    class AlwaysOkCult:
        def __init__(self):
            self.calls = []

        def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                     auto_convert_exp=False):
            self.calls.append(mode)
            return {"ok": True, "applied": True, "errors": [],
                    "after": {"battlePower": 2000}, "delta": {"level": 1}}

    one = mod.run_rounds(FakeClient(), AlwaysOkCult(), FakePareto(), FakeScan(), ["灵初"],
                         apply=True, settle_seconds=0, max_actions=10, max_rounds=1)
    assert one["roundCount"] == 1
    assert one["actionCount"] == 1

    capped = mod.run_rounds(FakeClient(), AlwaysOkCult(), FakePareto(), FakeScan(), ["灵初"],
                            apply=True, settle_seconds=0, max_actions=2, max_rounds=0)
    assert capped["roundCount"] == 2
    assert capped["actionCount"] == 2
    assert any("动作上限" in r for r in capped["stopReasons"])
    print("  ok  多轮模式尊重单轮与跨轮动作上限")


class MultiPareto:
    def analyze(self, state):
        return {
            "frontier": [{"petId": 9, "nextActions": [{"op": "levelup"}]}],
            "allRecords": [
                {"petId": 9, "raceId": 1, "name": "前沿精灵", "nextActions": [{"op": "levelup"}]},
                {"petId": 246, "raceId": 2, "name": "目标精灵", "nextActions": [{"op": "levelup"}]},
            ],
        }

    def state_freshness(self, state, max_age):
        return {}


def test_pet_ids_filter_progress_and_action_callback():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_petids", "aoqi-cultivate-pareto-auto.py")
    cult = FakeCult()
    seen_progress, actions_done = [], []
    state = {"pets": [{"id": 9, "name": "前沿精灵"}, {"id": 246, "name": "目标精灵"}]}
    out = mod.run_auto(object(), cult, MultiPareto(), state, apply=True,
                       settle_seconds=0, max_actions=5, pet_ids=[246],
                       progress=seen_progress.append, on_action=lambda: actions_done.append(1))
    assert out["frontierPetIds"] == [246]
    assert out["actionCount"] == 1
    assert [c[1] for c in cult.calls] == [246] * len(cult.calls)
    assert len(seen_progress) == len(out["actions"]) and seen_progress[0]["petId"] == 246
    assert len(actions_done) == len(out["actions"])
    try:
        mod.run_auto(object(), cult, MultiPareto(), state, apply=True,
                     settle_seconds=0, max_actions=5, pet_ids=[999])
        raise AssertionError("不存在的目标精灵应报错")
    except ValueError as exc:
        assert "999" in str(exc)
    print("  ok  指定精灵过滤、逐步进度与动作回调")


def test_stop_signal_saves_partial_checkpoint():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_stop", "aoqi-cultivate-pareto-auto.py")
    cult = FakeCult()
    cult.left = 10
    stop = {"flag": False}
    checkpoints = []

    def on_progress(entry):
        if entry.get("applied"):
            stop["flag"] = True

    out = mod.run_rounds(FakeClient(), cult, MultiPareto(), FakeScan(), ["灵初"],
                         apply=True, settle_seconds=0, max_actions=10, max_rounds=0,
                         pet_ids=[246], progress=on_progress,
                         checkpoint=lambda part: checkpoints.append(part),
                         should_stop=lambda: stop["flag"])
    assert out["interrupted"] is True
    assert out["actionCount"] == 1
    assert any("终止信号" in r for r in out["stopReasons"])
    assert checkpoints and checkpoints[-1]["partial"] is True
    assert checkpoints[-1]["actionCount"] == 1
    assert len(checkpoints[-1]["actions"]) == 1
    print("  ok  终止信号在当前动作后停止并保存检查点")


class TalentPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "talent"}]}]}


class TalentTargetCult:
    def __init__(self, powers):
        self.powers = list(powers)
        self.calls = []

    def run_talent_task(self, client, pid, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((pid, apply))
        idx = len(self.calls) - 1
        power = self.powers[min(idx, len(self.powers) - 1)]
        return {"ok": True, "applied": apply, "errors": [], "plan": {"petId": pid},
                "after": {"talentPower": power, "maxTalentPower": 972},
                "delta": {"talentPower": 1}}


def target_state(gift_power=800):
    return {"pets": [{"id": 9, "name": "测试精灵",
                      "powerBreakdown": {"giftPower": gift_power, "maxGiftPower": 972}}]}



class TalentCult:
    def __init__(self):
        self.calls = []

    def run_talent_task(self, *args, **kwargs):
        self.calls.append(("talent", args, kwargs))
        raise AssertionError("自动培养不得调用金币天赋随机重随")


def test_auto_talent_stops_at_default_target():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_talent_target", "aoqi-cultivate-pareto-auto.py")
    cult = TalentTargetCult([820, 880, 899, 900])
    out = mod.run_auto(object(), cult, TalentPareto(), target_state(800), apply=True,
                       settle_seconds=0, max_actions=10)
    assert len(cult.calls) == 4
    assert out["actionCount"] == 4
    assert out["talentTarget"] == 900
    assert out["actions"][-1]["afterTalentPower"] == 900
    assert any("达到目标 900" in r for r in out["stopReasons"])
    assert mod.build_parser().parse_args([]).talent_target == 900
    print("  ok  金币天赋默认目标值为 900 并达到后立即停止")


def test_auto_skips_talent_at_default_target():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_talent", "aoqi-cultivate-pareto-auto.py")
    cult = TalentCult()
    out = mod.run_auto(object(), cult, TalentPareto(), target_state(900), apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == []
    assert out["actionCount"] == 0
    assert out["talentTarget"] == 900
    print("  ok  金币天赋当前值达到 900 时不再培养")


def test_auto_skips_talent_when_gift_is_perfect_or_max_match():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_talent_quality", "aoqi-cultivate-pareto-auto.py")
    for flag in ("isGiftPerfect", "isGiftMaxMatch"):
        state = target_state(800)
        state["pets"][0]["talent"] = {flag: True}
        cult = TalentCult()
        out = mod.run_auto(object(), cult, TalentPareto(), state, apply=True,
                           settle_seconds=0, max_actions=10)
        assert cult.calls == []
        assert out["actionCount"] == 0
        assert any("跳过金币随机培养" in r for r in out["stopReasons"])
    assert mod.build_parser().parse_args([]).pet_action_cap == 0
    assert mod.build_parser().parse_args(["--pet-action-cap", "3"]).pet_action_cap == 3
    print("  ok  天赋已极品/完美匹配时跳过金币随机重随")


class TwoTalentPareto:
    def analyze(self, state):
        return {"frontier": [
            {"petId": 9, "nextActions": [{"op": "talent"}]},
            {"petId": 246, "nextActions": [{"op": "talent"}]},
        ]}


def test_auto_fair_shares_actions_across_frontier_pets():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_fair_share", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [
        {"id": 9, "name": "甲", "powerBreakdown": {"giftPower": 800, "maxGiftPower": 972}},
        {"id": 246, "name": "乙", "powerBreakdown": {"giftPower": 800, "maxGiftPower": 972}},
    ]}
    cult = TalentTargetCult([820, 880, 899, 900])
    out = mod.run_auto(object(), cult, TwoTalentPareto(), state, apply=True,
                       settle_seconds=0, max_actions=4)
    assert out["petActionCap"] == 2
    assert [a["petId"] for a in out["actions"]] == [9, 9, 246, 246]
    assert out["actionCount"] == 4
    print("  ok  多精灵前沿按数量均分动作预算，避免首只精灵吃满上限")


def test_auto_talent_stops_on_regression_or_flat_and_caches():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_talent_guard", "aoqi-cultivate-pareto-auto.py")
    cache = {}
    cult = TalentTargetCult([790, 920])
    out = mod.run_auto(object(), cult, TalentPareto(), target_state(800), apply=True,
                       settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert len(cult.calls) == 1
    assert out["actionCount"] == 1
    assert any("回退" in r for r in out["stopReasons"])
    assert "talent:9" in cache
    again = mod.run_auto(object(), cult, TalentPareto(), target_state(800), apply=True,
                         settle_seconds=0, max_actions=10, blocked_cache=cache)
    assert len(cult.calls) == 1
    assert again["skippedBlocked"] == 1

    flat = TalentTargetCult([800, 900])
    out_flat = mod.run_auto(object(), flat, TalentPareto(), target_state(800), apply=True,
                            settle_seconds=0, max_actions=10)
    assert len(flat.calls) == 1
    assert any("未提升" in r for r in out_flat["stopReasons"])
    print("  ok  金币天赋回退或持平立即停止并写入跨轮阻断缓存")


class OrderPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [
            {"op": "talent"}, {"op": "starwheel"}]}]}


class OrderCult:
    def __init__(self):
        self.calls = []

    def run_starwheel_task(self, client, pid, chain, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append("starwheel")
        return {"ok": False, "applied": False, "errors": ["材料不足"]}

    def run_starwheel_breakthrough_task(self, client, pid, apply=False,
                                        settle_seconds=0, timeout_ms=0):
        self.calls.append("breakthrough")
        return {"ok": False, "applied": False, "errors": ["材料不足"]}

    def run_talent_task(self, client, pid, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append("talent")
        return {"ok": True, "applied": apply, "errors": [],
                "plan": {"petId": pid}, "after": {"talentPower": 900, "maxTalentPower": 972},
                "delta": {"talentPower": 100}}


def test_auto_runs_deterministic_ops_before_random_talent():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_order", "aoqi-cultivate-pareto-auto.py")
    cult = OrderCult()
    out = mod.run_auto(object(), cult, OrderPareto(), target_state(800), apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == ["starwheel", "talent"]
    assert out["actions"][-1]["op"] == "talent"
    print("  ok  确定性培养项先于随机金币天赋执行")


class SourceCult:
    def __init__(self):
        self.calls = []
        self.star_calls = 0

    def run_source_task(self, client, pid, part, mode, apply=False,
                        settle_seconds=0, timeout_ms=0):
        self.calls.append((part, mode))
        if mode == "max":
            return {"ok": False, "applied": False, "errors": ["材料不足"], "plan": {"petId": pid, "part": part}}
        if part == "star" and self.star_calls == 0:
            self.star_calls += 1
            return {"ok": True, "applied": apply, "errors": [], "plan": {"petId": pid, "part": part},
                    "after": {"starLevel": 2, "stageLevel": 1}, "delta": {"battlePower": 10}}
        return {"ok": False, "applied": False, "errors": ["材料不足"], "plan": {"petId": pid, "part": part}}


class SourcePareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "source"}]}]}


def test_auto_cultivates_source_star_and_stage():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_source", "aoqi-cultivate-pareto-auto.py")
    cult = SourceCult()
    out = mod.run_auto(object(), cult, SourcePareto(), target_state(900), apply=True,
                       settle_seconds=0, max_actions=10, max_loops_per_op=2)
    assert cult.calls[0] == ("star", "max") and cult.calls[1] == ("star", "step")
    assert ("star", "step") in cult.calls and ("stage", "max") in cult.calls
    assert ("stage", "step") in cult.calls
    assert any(a.get("op") == "source" and a.get("applied") for a in out["actions"])
    print("  ok  源兽神觉先试升满再逐级培养星级与阶数")


class WeightedSourcePareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [
            {"op": "source", "args": ["--source-part", "star", "--source-mode", "max"],
             "priorityScore": 20.0},
            {"op": "source", "args": ["--source-part", "stage", "--source-mode", "max"],
             "priorityScore": 30.0},
        ]}]}


def test_auto_source_part_order_follows_weighted_priority_score():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_source_order", "aoqi-cultivate-pareto-auto.py")
    assert mod._source_parts_in_priority_order(WeightedSourcePareto().analyze({})["frontier"][0]) == [
        "stage", "star"]
    assert mod._source_parts_in_priority_order({"nextActions": [{"op": "source"}]}) == [
        "star", "stage"]
    cult = SourceCult()
    mod.run_auto(object(), cult, WeightedSourcePareto(), target_state(900), apply=True,
                 settle_seconds=0, max_actions=10, max_loops_per_op=1)
    source_parts = [part for part, _mode in cult.calls]
    assert source_parts.index("stage") < source_parts.index("star")
    print("  ok  源兽升星/升阶同块执行顺序按加权 priorityScore 排序")


class BreakthroughPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "starwheel-breakthrough"}]}]}


class BreakthroughCult:
    def __init__(self):
        self.calls = []

    def run_starwheel_breakthrough_task(self, client, pid, apply=False,
                                        settle_seconds=0, timeout_ms=0):
        self.calls.append("breakthrough")
        return {"ok": False, "applied": False, "errors": ["材料不足"], "plan": {"petId": pid}}


def test_auto_cultivates_starwheel_breakthrough_without_unlit_action():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_breakthrough", "aoqi-cultivate-pareto-auto.py")
    cult = BreakthroughCult()
    state = target_state(900)
    state["pets"][0]["astrolabe"] = {
        "chainCount": 0, "canBreakthrough": True, "breakthrough": False}
    mod.run_auto(object(), cult, BreakthroughPareto(), state, apply=True,
                 settle_seconds=0, max_actions=10)
    assert cult.calls == ["breakthrough"]
    print("  ok  无未点亮星迹时仍会执行星轮突破")



class BadgePareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "badge"}]}]}


class BadgeCult:
    def __init__(self):
        self.calls = []

    def run_badge_task(self, client, pid, slot, action, apply=False,
                       settle_seconds=0, timeout_ms=0):
        self.calls.append((slot, action))
        return {"ok": False, "applied": False, "errors": ["元魂已满级"],
                "plan": {"petId": pid, "slot": slot, "action": action}}


def test_auto_traverses_badge_slots_from_snapshot():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_badge", "aoqi-cultivate-pareto-auto.py")
    cult = BadgeCult()
    state = target_state(900)
    state["pets"][0]["yuanhun"] = {"slotLength": 3, "slots": [{}, {}, {}]}
    mod.run_auto(object(), cult, BadgePareto(), state, apply=True,
                 settle_seconds=0, max_actions=10)
    assert (2, "upgrade") in cult.calls and (2, "activate") in cult.calls
    print("  ok  元魂槽按快照 slotLength 遍历而非硬编码两槽")


class WeightedBadgePareto:
    def analyze(self, state):
        return {"frontier": [{
            "petId": 9,
            "priorityActions": [
                {"op": "badge", "args": ["--slot", "1", "--badge-action", "upgrade"],
                 "priorityScore": 28.5714},
                {"op": "badge", "args": ["--slot", "1", "--badge-action", "activate"],
                 "priorityScore": 50.0},
                {"op": "badge", "args": ["--slot", "0", "--badge-action", "upgrade"],
                 "priorityScore": 20.0},
            ],
            "nextActions": [{"op": "badge"}],
        }]}


def test_auto_badge_actions_follow_weighted_priority():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_badge_order", "aoqi-cultivate-pareto-auto.py")
    cult = BadgeCult()
    state = target_state(900)
    state["pets"][0]["yuanhun"] = {"slotLength": 2, "slots": [
        {"jobId": 1, "jobLevel": 1, "jobMaxLevel": 5},
        {"jobId": 2, "jobLevel": 1, "jobMaxLevel": 5},
    ]}
    mod.run_auto(object(), cult, WeightedBadgePareto(), state, apply=True,
                 settle_seconds=0, max_actions=10)
    assert cult.calls[:3] == [(1, "activate"), (1, "upgrade"), (0, "upgrade")]
    print("  ok  元魂觉醒/升级与多槽执行顺序按加权 priorityScore 排序")


def test_auto_skips_known_max_or_no_exclusive_badge_slots():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_badge_skip", "aoqi-cultivate-pareto-auto.py")
    cult = BadgeCult()
    state = target_state(900)
    state["pets"][0]["yuanhun"] = {
        "slotLength": 2, "slots": [
            {"jobId": 1, "jobLevel": 7, "jobMaxLevel": 7, "exclusiveId": 0,
             "isActivateExclusive": False},
            {"jobId": 2, "jobLevel": 3, "jobMaxLevel": 7, "exclusiveId": 622,
             "isActivateExclusive": False},
        ]}
    mod.run_auto(object(), cult, BadgePareto(), state, apply=True,
                 settle_seconds=0, max_actions=10)
    assert all(slot != 0 for slot, _ in cult.calls)
    assert (1, "upgrade") in cult.calls and (1, "activate") in cult.calls
    print("  ok  元魂已知满级或无专属槽位不再无效探测")


class NoReadTwinkleCult:
    def read_pet(self, client, pid, timeout_ms=0):
        raise AssertionError("已满闪耀时不应再读取实时星轮")


def test_auto_skips_twinkle_probe_when_maxed():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_twinkle_skip", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵",
                       "astrolabe": {"chainCount": 2, "slotCount": 4, "lightedCount": 4,
                                     "twinkledCount": 2, "maxTwinkleCounts": 2}}]}
    out = mod.run_auto(object(), NoReadTwinkleCult(), EmptyPareto(), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    print("  ok  星轮闪耀已满时跳过实时读取")


class StargodDeltaCult:
    STARGOD_SLOT_UPGRADE_COST = (0, 960, 960, 1920, 3840, 3840, 5800, 6900)

    def __init__(self):
        self.calls = []

    def run_stargod_task(self, client, pid, slot, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((slot, mode))
        return {"ok": True, "applied": True, "errors": [], "plan": {"slot": slot},
                "after": {"battlePower": 2100},
                "delta": {"starItemBalance": -960, "battlePower": 100}}


def test_auto_stargod_balance_delta_stops_repeat_attempts_in_same_round():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sg_delta", "aoqi-cultivate-pareto-auto.py")
    cult = StargodDeltaCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"maxLevel": 8, "slots": [
        {"index": 0, "state": 1, "defineId": 31, "level": 1, "quality": 6},
        {"index": 1, "state": 1, "defineId": 32, "level": 1, "quality": 6},
    ]}}], "balances": {"items": {"90": 1500}}}
    out = mod.run_auto(object(), cult, FrontierPareto(["stargod"]), state, apply=True,
                       settle_seconds=0, max_actions=10)
    assert cult.calls == [(0, "step")]
    assert out["actionCount"] == 1
    assert out["preflightSkipped"] == 2
    assert state["balances"]["items"]["90"] == 1500
    print("  ok  星神同轮按 delta 扣减本地余额并预检后续槽位")


class NoStarwheelCallCult:
    def run_starwheel_task(self, *a, **k):
        raise AssertionError("聚星石与聚星精华均为 0 时不应调用星轮点亮接口")

    def run_starwheel_breakthrough_task(self, *a, **k):
        raise AssertionError("星迹未全部点亮时不应调用星轮突破接口")


def test_auto_starwheel_preflight_skips_empty_2076_2078():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sw_mats", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 2, "slotCount": 4, "lightedCount": 2, "twinkledCount": 1,
        "maxTwinkleCounts": 1, "chains": [{"index": 1, "slots": [{}, {}]}, {"index": 2, "slots": [{}, {}]}],
        "senior": [{"chainIndex": 1, "slotIndex": 1, "isLighted": True, "isTwinkled": True}],
    }}], "balances": {"goldBean": 1000, "items": {"2076": 0, "2078": 0}}}
    out = mod.run_auto(object(), NoStarwheelCallCult(), FrontierPareto(["starwheel"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "starwheel"]
    assert blocks and "2076=0" in blocks[0]["reason"] and "2078=0" in blocks[0]["reason"]
    print("  ok  扫描余额显示聚星石与聚星精华均为 0 时跳过星轮点亮探测")


def test_auto_starwheel_breakthrough_preflight_requires_all_slots_lighted():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sw_break_preflight", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 2, "slotCount": 4, "lightedCount": 2, "twinkledCount": 1,
        "maxTwinkleCounts": 1, "canBreakthrough": True, "breakthrough": False,
        "chains": [{"index": 1, "slots": [{}, {}]}, {"index": 2, "slots": [{}, {}]}],
        "senior": [{"chainIndex": 1, "slotIndex": 1, "isLighted": True, "isTwinkled": True}],
    }}], "balances": {"goldBean": 1000, "items": {"2076": 10, "2078": 0, "3194": 5}}}
    out = mod.run_auto(object(), NoStarwheelCallCult(), FrontierPareto(["starwheel-breakthrough"]),
                       state, apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "starwheel-breakthrough"]
    assert blocks and "星迹未全部点亮：2/4" in blocks[0]["reason"]
    print("  ok  星迹未全部点亮时预检跳过星轮突破")


class StarwheelLightDeltaCult:
    def __init__(self):
        self.calls = []

    def run_starwheel_task(self, client, pid, chain, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append("light")
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2200},
                "afterSenior": [{"chainIndex": 1, "slotIndex": 1, "isLighted": True, "isTwinkled": True}],
                "afterMaxTwinkleCounts": 1,
                "delta": {"lightedCount": 1}}

    def run_starwheel_breakthrough_task(self, client, pid, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append("breakthrough")
        return {"ok": True, "applied": apply, "errors": [], "plan": {}, "after": {"battlePower": 2300}}


def test_auto_starwheel_light_delta_unlocks_same_round_breakthrough():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sw_delta", "aoqi-cultivate-pareto-auto.py")
    cult = StarwheelLightDeltaCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 2, "slotCount": 4, "lightedCount": 3, "twinkledCount": 1,
        "maxTwinkleCounts": 1, "canBreakthrough": True, "breakthrough": False,
        "chains": [{"index": 1, "slots": [{}, {}]}, {"index": 2, "slots": [{}, {}]}],
        "senior": [],
    }}], "balances": {"goldBean": 100, "items": {"2076": 5, "2078": 0, "3194": 2}}}
    out = mod.run_auto(object(), cult, FrontierPareto(["starwheel", "starwheel-breakthrough"]),
                       state, apply=True, settle_seconds=0, max_actions=10, max_loops_per_op=1)
    assert cult.calls == ["light", "breakthrough"]
    assert out["actionCount"] == 2
    assert not [b for b in out["preflightBlocks"] if b["op"] == "starwheel-breakthrough"]
    print("  ok  星轮点亮 delta 更新快照后同轮允许星轮突破")


def test_blocked_cache_permanent_survives_balance_change_and_classification():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_block_kind", "aoqi-cultivate-pareto-auto.py")
    cache = {"badge:9": "元魂已满级：7/7", "levelup:9": "经验池不足"}
    meta = {"badge:9": {"savedAt": 1000.0, "balanceHash": "aaa", "kind": "permanent"},
            "levelup:9": {"savedAt": 1000.0, "balanceHash": "aaa", "kind": "resource"}}
    kept = mod.filter_blocked_cache(cache, meta, "bbb", ttl_hours=24, now=1001.0)
    assert kept == {"badge:9": "元魂已满级：7/7"}
    assert mod.classify_block_error(["元魂已满级：7/7"]) == "permanent"
    assert mod.classify_block_error(["微灵星元不足：需要 960，当前 681"]) == "resource"
    assert mod.classify_block_error(["需要激活所有非专属星迹后突破"]) is None
    assert mod.classify_block_error(["请求超时"]) is None
    print("  ok  阻断缓存区分永久态与资源不足，余额变化只失效资源不足")


class TwoPetOrderPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 1, "nextActions": [{"op": "levelup"}]},
                             {"petId": 2, "nextActions": [{"op": "levelup"}]}]}

    def state_freshness(self, state, max_age):
        return {}


class PetOrderCult:
    def __init__(self):
        self.pids = []

    def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0,
                 auto_convert_exp=False):
        self.pids.append(pid)
        return {"ok": True, "applied": apply, "errors": [], "plan": {"targetLevel": 2},
                "after": {"battlePower": 2000}, "delta": {"level": 1}}


def test_auto_priority_pet_ids_reorders_frontier():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_priority", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 1, "name": "甲"}, {"id": 2, "name": "乙"}]}
    first = PetOrderCult()
    mod.run_auto(object(), first, TwoPetOrderPareto(), state, apply=True,
                 settle_seconds=0, max_actions=1, priority_pet_ids=[2])
    assert first.pids == [2]
    second = PetOrderCult()
    mod.run_auto(object(), second, TwoPetOrderPareto(), state, apply=True,
                 settle_seconds=0, max_actions=1)
    assert second.pids == [1]
    print("  ok  指定优先精灵后前沿重排到前面")


class BadgePermanentCult:
    def __init__(self):
        self.calls = 0

    def run_badge_task(self, client, pid, slot, action, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls += 1
        return {"ok": False, "applied": False, "errors": ["元魂已满级：7/7"], "plan": {}}


class BadgeOnlyPareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "badge"}]}]}

    def state_freshness(self, state, max_age):
        return {}


class StaticStateClient:
    def eval(self, js):
        return {"pets": [{"id": 9, "name": "测试精灵",
                          "yuanhun": {"slotLength": 1, "slots": [
                              {"jobLevel": 0, "jobMaxLevel": 5, "exclusiveId": 0}]}}],
                "balances": {"gold": 100, "items": {"1384": 1}}}


class StaticScan:
    def build_scan_js(self, eras, throttle_ms):
        return "js"


def test_run_rounds_persists_permanent_block_kind_and_zero_write_reason():
    import tempfile
    mod = load_mod("aoqi_cultivate_pareto_auto_for_round_kind", "aoqi-cultivate-pareto-auto.py")
    cult = BadgePermanentCult()
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "blocked.json")
        out = mod.run_rounds(StaticStateClient(), cult, BadgeOnlyPareto(), StaticScan(), ["灵初"],
                             apply=True, settle_seconds=0, max_actions=10, max_rounds=2,
                             blocked_cache_path=path)
        assert cult.calls == 1
        assert out["actionCount"] == 0
        assert out["rounds"][0]["stopReasons"] == ["本轮无可执行写入（尝试 1 次未写入）"]
        assert out["stopReasons"][-1] == "本轮无可执行写入（尝试 1 次未写入）"
        loaded, meta = mod.load_blocked_cache(path, ttl_hours=24)
        assert loaded and "badge:9:0" in loaded
        assert meta["badge:9:0"]["kind"] == "permanent"
    print("  ok  多轮阻断缓存持久化永久态 kind 并记录零写入停止原因")


def test_write_json_atomic(tmp_path=None):
    mod = load_mod("aoqi_cultivate_pareto_auto_for_atomic", "aoqi-cultivate-pareto-auto.py")
    import json
    import tempfile
    d = tempfile.mkdtemp()
    path = os.path.join(d, "out.json")
    mod.write_json_atomic(path, {"ok": True, "n": 1})
    with open(path, encoding="utf-8") as fh:
        assert json.load(fh) == {"ok": True, "n": 1}
    assert not os.path.exists(path + ".tmp")
    print("  ok  结果 JSON 原子写入")


class ExactStarwheelCult:
    def __init__(self):
        self.calls = []
        self.reads = []

    def read_trace_define(self, client, define_id, timeout_ms=0):
        self.reads.append(int(define_id))
        return {"defineId": int(define_id)}

    def parse_light_up_cost(self, define):
        return [(4, 2078, 100)] if int(define["defineId"]) == 350 else [(4, 2078, 500)]

    def run_starwheel_task(self, client, pid, chain, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((pid, apply))
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2200}, "afterSenior": [],
                "afterMaxTwinkleCounts": 0, "delta": {"lightedCount": 1}}


def test_auto_starwheel_exact_preflight_updates_next_slot_cost():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_exact_sw", "aoqi-cultivate-pareto-auto.py")
    cult = ExactStarwheelCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "astrolabe": {
        "chainCount": 1, "slotCount": 2, "lightedCount": 0, "twinkledCount": 0,
        "maxTwinkleCounts": 0, "canBreakthrough": False, "breakthrough": False,
        "chains": [{"index": 1, "slots": [
            {"slotIndex": 1, "defineId": 350, "isLighted": False},
            {"slotIndex": 2, "defineId": 351, "isLighted": False},
        ]}],
        "senior": [],
    }}], "balances": {"goldBean": 100, "items": {"2076": 5, "2078": 100}}}
    out = mod.run_auto(object(), cult, FrontierPareto(["starwheel"]), state,
                       apply=True, settle_seconds=0, max_actions=10, max_loops_per_op=10)
    assert cult.calls == [(9, True)]
    assert out["actionCount"] == 1
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "starwheel"]
    assert blocks and "星迹 351" in blocks[0]["reason"]
    assert "需要 500，当前 100" in blocks[0]["reason"]
    assert 350 in cult.reads and 351 in cult.reads
    print("  ok  星轮点亮后按下一槽位 defineId 精确预检材料缺口")


class ExactSourceCult:
    def parse_source_material(self, raw):
        parts = [int(x) for x in str(raw).split(":")]
        assert len(parts) == 4
        return tuple(parts)

    def run_source_task(self, *args, **kwargs):
        raise AssertionError("源兽下一级消耗材料不足时不应调用升级接口")


def test_auto_source_preflight_uses_next_star_and_stage_cost():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_exact_source", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "sourceBeast": {"slots": [{
        "defineId": 1107, "starLevel": 1, "stageLevel": 2,
        "nextStarCost": ["24:107:1:1"], "nextStageCost": ["24:107:2:1"],
    }]}}], "balances": {"sourceItems": {"107": 0}}}
    out = mod.run_auto(object(), ExactSourceCult(), FrontierPareto(["source"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0 and out["preflightSkipped"] == 2
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "source"]
    assert len(blocks) == 2
    assert all("24:107 不足" in b["reason"] and "当前 0" in b["reason"] for b in blocks)
    assert any("需要 1" in b["reason"] for b in blocks)
    assert any("需要 2" in b["reason"] for b in blocks)
    print("  ok  源兽按下一级星级/阶数消耗精确预检材料缺口")


class ExactBadgeCult:
    def parse_badge_cost_strings(self, raw):
        out = []
        for token in str(raw).split("#"):
            if token:
                out.append(tuple(int(x) for x in token.split(":")))
        return out

    def run_badge_task(self, *args, **kwargs):
        raise AssertionError("元魂觉醒材料不足时不应调用觉醒接口")


def test_auto_badge_activate_preflight_uses_material_string():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_exact_badge", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "yuanhun": {
        "slotLength": 1, "slots": [{
            "jobId": 1, "jobLevel": 7, "jobMaxLevel": 7,
            "exclusiveId": 621, "isActivateExclusive": False,
            "exclusive": {"materialStrToActivate": "4:1444:1"},
        }]}}], "balances": {"gold": 1000, "items": {"1444": 0}}}
    out = mod.run_auto(object(), ExactBadgeCult(), FrontierPareto(["badge"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "badge-activate"]
    assert blocks and "4:1444 不足：需要 1，当前 0" in blocks[0]["reason"]
    print("  ok  元魂觉醒按扫描消耗串精确预检材料缺口")


class StargodStepCostCult:
    STARGOD_SLOT_UPGRADE_COST = (0, 960, 960, 1920, 3840, 3840, 5800, 6900)

    def __init__(self):
        self.calls = []
        self.level = 2

    def run_stargod_task(self, client, pid, slot, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((slot, mode))
        if mode == "max":
            return {"ok": False, "applied": False, "errors": ["材料不足"], "plan": {}}
        cost = self.STARGOD_SLOT_UPGRADE_COST[self.level]
        self.level += 1
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2100},
                "delta": {"slotLevel": 1, "starItemBalance": -cost, "battlePower": 100}}


class LowQualityStarCult:
    STARGOD_SLOT_UPGRADE_COST = (0, 960, 960, 1920, 3840, 3840, 5800, 6900)

    def __init__(self):
        self.calls = []

    def run_stargod_task(self, client, pid, slot, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append((slot, mode))
        return {"ok": True, "applied": apply, "errors": [], "plan": {},
                "after": {"battlePower": 2100}, "delta": {"slotLevel": 1}}


def test_auto_stargod_skips_low_quality_slots():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sg_quality", "aoqi-cultivate-pareto-auto.py")
    cult = LowQualityStarCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"maxLevel": 8, "slots": [
        {"index": 0, "state": 1, "defineId": 31, "level": 2, "quality": 4},
        {"index": 1, "state": 1, "defineId": 32, "level": 2, "quality": 5},
    ]}}], "balances": {"items": {"90": 50000}}}
    out = mod.run_auto(object(), cult, FrontierPareto(["stargod"]), state,
                       apply=True, settle_seconds=0, max_actions=10, max_loops_per_op=1)
    assert cult.calls == [(1, "max")]
    assert out["actionCount"] == 1
    print("  ok  自动培养只升级金色及以上星神槽，跳过紫品及以下")


def test_auto_stargod_step_updates_cost_after_level_gain():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_sg_step_cost", "aoqi-cultivate-pareto-auto.py")
    cult = StargodStepCostCult()
    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {"maxLevel": 8, "slots": [
        {"index": 0, "state": 1, "defineId": 31, "level": 2, "quality": 6},
    ]}}], "balances": {"items": {"90": 3000}}}
    out = mod.run_auto(object(), cult, FrontierPareto(["stargod"]), state,
                       apply=True, settle_seconds=0, max_actions=10, max_loops_per_op=10)
    assert cult.calls == [(0, "step"), (0, "step")]
    assert out["actionCount"] == 2
    assert state["pets"][0]["stargod"]["slots"][0]["level"] == 4
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "stargod"]
    assert blocks and "需要 3840，当前 120" in blocks[-1]["reason"]
    print("  ok  星神逐级升级后按新等级更新下一步成本并在余额不足时停止")


def test_auto_badge_upgrade_preflight_uses_material_string():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_badge_upgrade", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "yuanhun": {
        "slotLength": 1, "slots": [{
            "jobId": 1, "jobLevel": 3, "jobMaxLevel": 7,
            "nextUpgradeMaterial": "4:1384:2#8:1:500",
            "exclusiveId": 0, "isActivateExclusive": False,
        }]}}], "balances": {"gold": 1000, "items": {"1384": 1}}}
    out = mod.run_auto(object(), ExactBadgeCult(), FrontierPareto(["badge"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "badge"]
    assert blocks and "4:1384 不足：需要 2，当前 1" in blocks[0]["reason"]
    assert not [b for b in out["preflightBlocks"] if b["op"] == "badge-activate"]
    print("  ok  元魂升级按扫描下一级消耗串精确预检材料缺口")


class ExactEquipmentCult:
    def __init__(self):
        self.calls = []

    def read_equipment_level_rows(self, client, define_id):
        return [
            {"level": 1, "totalExp": 0, "costGoldBeen": ""},
            {"level": 2, "totalExp": 40, "costGoldBeen": "8:33:500"},
        ]

    def parse_proficient_cost_strings(self, raw):
        return [tuple(int(x) for x in token.split(":"))
                for token in str(raw).split("#") if token]

    def read_equipment_static_info(self, client, define_id, timeout_ms=0):
        return {"defineId": define_id, "idAfterBreak": 2, "breakCostStoneNum": 2}

    def run_equipment_task(self, *args, **kwargs):
        raise AssertionError("升星金豆或突破石不足时不应调用装备接口")


def test_auto_equipment_preflight_uses_level_cost_and_break_stone():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_equip_exact", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "equipment": {"slots": [{
        "slotState": 1, "equipment": {"defineId": 1, "level": 1, "curExp": 40},
    }]}}], "balances": {"goldBean": 100, "items": {"1350": 1}}}
    out = mod.run_auto(object(), ExactEquipmentCult(), FrontierPareto(["equipment"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0 and out["preflightSkipped"] == 2
    blocks = {b["op"]: b["reason"] for b in out["preflightBlocks"]}
    assert "source" not in blocks
    assert "8:33 不足：需要 500，当前 100" in blocks["equipment-levelup"]
    assert "装备突破石不足：需要 2，当前 1" in blocks["equipment-breakthrough"]
    print("  ok  装备升星按配置金豆消耗、突破按静态突破石数量精确预检")


def test_auto_equipment_levelup_blocks_when_exp_not_full():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_equip_exp", "aoqi-cultivate-pareto-auto.py")
    state = {"pets": [{"id": 9, "name": "测试精灵", "equipment": {"slots": [{
        "slotState": 1, "equipment": {"defineId": 1, "level": 1, "curExp": 0},
    }]}}], "balances": {"goldBean": 1000, "items": {"1350": 10}}}
    out = mod.run_auto(object(), ExactEquipmentCult(), FrontierPareto(["equipment"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "equipment-levelup"]
    assert blocks and "源兽经验未满：0/40" in blocks[0]["reason"]
    assert out["actionCount"] == 0
    print("  ok  装备经验未满时预检跳过升星")




def test_preflight_fail_closed_on_read_and_parse_errors():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_preflight_errors", "aoqi-cultivate-pareto-auto.py")

    class RaiseCult:
        def read_trace_define(self, *a, **k):
            raise RuntimeError("trace boom")

        def parse_light_up_cost(self, *a, **k):
            raise ValueError("parse trace boom")

        def parse_source_material(self, *a, **k):
            raise ValueError("source boom")

        def parse_badge_cost_strings(self, *a, **k):
            raise ValueError("badge boom")

        def read_equipment_level_rows(self, *a, **k):
            raise RuntimeError("equip rows boom")

        def read_equipment_static_info(self, *a, **k):
            raise RuntimeError("equip info boom")

    cult = RaiseCult()
    raw_ast = {"chains": [{"slots": [{"isLighted": False, "defineId": 777}]}]}
    reason = mod._starwheel_preflight_reason(raw_ast, {}, cult, object(), 0)
    assert reason and "失败" in reason and "trace boom" in reason
    reason = mod._source_preflight_reason({"nextStarCost": ["bad-cost"]}, "star", {}, cult)
    assert reason and "失败" in reason and "bad-cost" in reason
    reason = mod._badge_upgrade_preflight_reason({"nextUpgradeMaterial": "bad-cost"}, {}, cult)
    assert reason and "失败" in reason and "bad-cost" in reason
    reason = mod._badge_activate_preflight_reason(
        {"exclusive": {"materialStrToActivate": "bad-cost"}}, {}, cult)
    assert reason and "失败" in reason and "bad-cost" in reason
    slot = {"equipment": {"defineId": 5, "level": 1}}
    reason = mod._equipment_level_preflight_reason(slot, {}, cult, object(), 0)
    assert reason and "失败" in reason and "equip rows boom" in reason
    reason = mod._equipment_breakthrough_preflight_reason(slot, {}, cult, object(), 0)
    assert reason and "失败" in reason and "equip info boom" in reason

    class BadRowsCult:
        def read_equipment_level_rows(self, *a, **k):
            return ["bad"]

        def parse_proficient_cost_strings(self, *a, **k):
            raise ValueError("cost boom")

    reason = mod._equipment_level_preflight_reason(slot, {}, BadRowsCult(), object(), 0)
    assert reason and "第 0 项" in reason
    print("  ok  库存预检读取/解析异常不再放行，返回明确阻断原因")




def test_auto_stargod_live_read_error_records_preflight_block():
    mod = load_mod("aoqi_cultivate_pareto_auto_for_stargod_read_error", "aoqi-cultivate-pareto-auto.py")

    class LiveFailCult:
        STARGOD_SLOT_UPGRADE_COST = [0] * 8

        def read_stargod_slots_live(self, client, pid, timeout_ms=0):
            raise RuntimeError("live slot boom")

        def run_stargod_task(self, *a, **k):
            raise AssertionError("实时槽位读取失败时不应调用星神写接口")

    state = {"pets": [{"id": 9, "name": "测试精灵", "stargod": {}}]}
    out = mod.run_auto(object(), LiveFailCult(), FrontierPareto(["stargod"]), state,
                       apply=True, settle_seconds=0, max_actions=10)
    assert out["actionCount"] == 0 and out["preflightSkipped"] == 1
    blocks = [b for b in out["preflightBlocks"] if b["op"] == "stargod"]
    assert blocks and "星神实时槽位读取失败" in blocks[0]["reason"] and "live slot boom" in blocks[0]["reason"]

    class BadShapeCult(LiveFailCult):
        def read_stargod_slots_live(self, client, pid, timeout_ms=0):
            return "bad-shape"

    out2 = mod.run_auto(object(), BadShapeCult(), FrontierPareto(["stargod"]), state,
                        apply=True, settle_seconds=0, max_actions=10)
    assert out2["actionCount"] == 0 and out2["preflightSkipped"] == 1
    assert "返回格式非法" in out2["preflightBlocks"][0]["reason"]
    print("  ok  星神实时槽位读取异常/格式非法记录 preflightBlocks 且不调用写接口")


def main():
    test_auto_applies_until_blocked_and_respects_apply_flag()
    test_auto_honors_max_actions()
    test_auto_twinkle_fills_new_senior_chain_and_keeps_existing()
    test_auto_proficient_selects_recommended_then_upgrades()
    test_auto_equipment_levelup_and_breakthrough_on_active_slots()
    test_auto_equipment_active_slots_follow_weighted_priority()
    test_auto_equips_unique_equipment_candidate_in_empty_slot()
    test_auto_twinkle_uses_snapshot_senior_without_live_read()
    test_auto_equips_stargod_from_snapshot_target()
    test_auto_preflight_skips_insufficient_balances()
    test_auto_uses_starwheel_result_senior_for_twinkle()
    test_allocate_action_caps_weights_actions_and_benefit()
    test_schedule_orders_blocks_by_priority_and_keeps_talent_last()
    test_auto_stargod_equip_updates_slots_and_upgrades_same_round()
    test_preflight_skips_all_subsystem_calls_when_balances_zero()
    test_blocked_cache_rejects_repo_inside_path()
    test_persistent_blocked_cache_roundtrip_and_balance_invalidation()
    test_run_rounds_partial_rescan_and_preflight_audit()
    test_run_rounds_aggregates_preflight_audit()
    test_attempt_budget_stops_non_cacheable_retries()
    test_cacheable_block_error_classification()
    test_blocked_cache_skips_repeated_insufficient_probes()
    test_transient_error_is_not_cached()
    test_stargod_uses_snapshot_and_skips_max_slots()
    test_run_rounds_reuses_session_and_blocked_cache()
    test_run_rounds_single_round_default_and_action_cap()
    test_pet_ids_filter_progress_and_action_callback()
    test_stop_signal_saves_partial_checkpoint()
    test_auto_talent_stops_at_default_target()
    test_auto_skips_talent_at_default_target()
    test_auto_talent_stops_on_regression_or_flat_and_caches()
    test_auto_skips_talent_when_gift_is_perfect_or_max_match()
    test_auto_fair_shares_actions_across_frontier_pets()
    test_auto_runs_deterministic_ops_before_random_talent()
    test_auto_cultivates_source_star_and_stage()
    test_auto_source_part_order_follows_weighted_priority_score()
    test_auto_cultivates_starwheel_breakthrough_without_unlit_action()
    test_auto_traverses_badge_slots_from_snapshot()
    test_auto_badge_actions_follow_weighted_priority()
    test_auto_skips_known_max_or_no_exclusive_badge_slots()
    test_auto_skips_twinkle_probe_when_maxed()
    test_auto_stargod_balance_delta_stops_repeat_attempts_in_same_round()
    test_auto_starwheel_preflight_skips_empty_2076_2078()
    test_auto_starwheel_breakthrough_preflight_requires_all_slots_lighted()
    test_auto_starwheel_light_delta_unlocks_same_round_breakthrough()
    test_blocked_cache_permanent_survives_balance_change_and_classification()
    test_auto_priority_pet_ids_reorders_frontier()
    test_run_rounds_persists_permanent_block_kind_and_zero_write_reason()
    test_write_json_atomic()
    test_auto_starwheel_exact_preflight_updates_next_slot_cost()
    test_auto_source_preflight_uses_next_star_and_stage_cost()
    test_auto_badge_activate_preflight_uses_material_string()
    test_auto_stargod_step_updates_cost_after_level_gain()
    test_auto_stargod_skips_low_quality_slots()
    test_auto_badge_upgrade_preflight_uses_material_string()
    test_auto_equipment_preflight_uses_level_cost_and_break_stone()
    test_auto_equipment_levelup_blocks_when_exp_not_full()
    test_preflight_fail_closed_on_read_and_parse_errors()
    test_auto_stargod_live_read_error_records_preflight_block()
    test_blocked_cache_malformed_entries_ignored_not_crash()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
