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

    def run_task(self, client, pid, mode, apply=False, settle_seconds=0, timeout_ms=0):
        self.calls.append(("levelup", pid, mode, apply))
        ok = self.left > 0
        if ok:
            self.left -= 1
        return {"ok": ok, "applied": ok, "errors": [] if ok else ["经验池不足"],
                "plan": {"targetLevel": 2}, "after": {"battlePower": 2000}, "delta": {"level": 1}}


class FakePareto:
    def analyze(self, state):
        return {"frontier": [{"petId": 9, "nextActions": [{"op": "levelup"}]}]}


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


def main():
    test_auto_applies_until_blocked_and_respects_apply_flag()
    test_auto_honors_max_actions()
    test_auto_twinkle_fills_new_senior_chain_and_keeps_existing()
    test_auto_proficient_selects_recommended_then_upgrades()
    test_auto_equipment_levelup_and_breakthrough_on_active_slots()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
