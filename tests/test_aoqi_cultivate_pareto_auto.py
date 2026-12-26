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


def main():
    test_auto_applies_until_blocked_and_respects_apply_flag()
    test_auto_honors_max_actions()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
