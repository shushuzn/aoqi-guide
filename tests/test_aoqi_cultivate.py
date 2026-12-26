#!/usr/bin/env python3
"""aoqi-cultivate.py 的目标等级、预览阻断与写入回读逻辑离线回归测试。"""
from __future__ import annotations

import importlib.util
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


def main():
    test_compute_target_level()
    test_make_plan_blocks_full_and_insufficient_exp()
    test_preview_does_not_write()
    test_apply_and_readback()
    test_insufficient_exp_blocks_write()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()