#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挑战同阵刷关全局策略（scripts/aoqi-challenge-policy.py）离线测试。"""
from __future__ import annotations

import importlib.util
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD_PATH = os.path.join(ROOT, "scripts", "aoqi-challenge-policy.py")


def load_policy():
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_test", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_policy_validation():
    mod = load_policy()
    assert mod.SAME_LINEUP_MIN_TRIES == 10 and mod.SAME_LINEUP_DEFAULT_TRIES == 10
    assert mod.validate_same_lineup_tries(10, flag="--same-lineup-tries") is None
    assert mod.validate_same_lineup_tries(10, flag="--max-fail-attempts", maximum=100) is None
    for bad in (1, 9, 0):
        err = mod.validate_same_lineup_tries(bad, flag="--max-fail-attempts", maximum=100)
        assert err == "错误：--max-fail-attempts 不得低于 10（同阵刷关至少 10 次）且不超过 100", (bad, err)
        err = mod.validate_same_lineup_tries(bad, flag="--same-lineup-tries")
        assert err == "错误：--same-lineup-tries 不得低于 10（同阵刷关至少 10 次）", (bad, err)
    assert mod.validate_same_lineup_tries(101, flag="--max-fail-attempts", maximum=100) == "错误：--max-fail-attempts 不得超过 100"
    msg = mod.exhaustion_message("秩序之塔第30层", 10)
    assert "同阵连续 10 次挑战失败" in msg and "官方通用挑战攻略" in msg
    print("  ok  全局同阵刷关策略校验与统一错误文案")


def test_scripts_use_shared_policy():
    scripts = ("aoqi-seasonpves4.py", "aoqi-newbietraining.py", "aoqi-newbietraining-loop.py")
    for name in scripts:
        path = os.path.join(ROOT, "scripts", name)
        text = open(path, encoding="utf-8").read()
        assert "aoqi-challenge-policy.py" in text, name
        assert "CHALLENGE_POLICY.validate_same_lineup_tries" in text, name
        assert not re.search(r"if args\.(?:same_lineup_tries|max_fail_attempts)\s*<\s*\d+", text), name
    print("  ok  挑战脚本统一复用全局策略模块")


def main():
    test_policy_validation()
    test_scripts_use_shared_policy()
    print("aoqi-challenge-policy tests passed")


if __name__ == "__main__":
    main()
