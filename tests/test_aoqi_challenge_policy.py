#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挑战同阵刷关全局策略（aoqi.challenge_policy）离线测试。"""
from __future__ import annotations

import ast
import importlib.util
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def load_policy():
    from aoqi import challenge_policy
    return challenge_policy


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
    assert mod.require_same_lineup_tries(10, flag="--same-lineup-tries") == 10
    try:
        mod.require_same_lineup_tries(9, flag="--same-lineup-tries")
    except ValueError as exc:
        assert "--same-lineup-tries" in str(exc) and "不得低于 10" in str(exc), exc
    else:
        raise AssertionError("require_same_lineup_tries 应拒绝低于 10 的参数")
    msg = mod.exhaustion_message("秩序之塔第30层", 10)
    assert "同阵连续 10 次挑战失败" in msg and "官方通用挑战攻略" in msg
    print("  ok  全局同阵刷关策略校验、强制取值与统一错误文案")


def test_scripts_use_shared_policy():
    targets = (
        (os.path.join(ROOT, "aoqi", "seasonpves4_cli.py"),),
        (os.path.join(ROOT, "aoqi", "newbietraining.py"),),
        (os.path.join(ROOT, "scripts", "aoqi-newbietraining-loop.py"),
         os.path.join(ROOT, "aoqi", "newbietraining_loop_runner.py")),
    )
    for paths in targets:
        text = "\n".join(open(path, encoding="utf-8").read() for path in paths)
        name = os.path.basename(paths[0])
        assert any(
            isinstance(node, ast.ImportFrom)
            and any(alias.name == "challenge_policy" for alias in node.names)
            for node in ast.walk(ast.parse(text))
        ), name
        assert "CHALLENGE_POLICY.validate_same_lineup_tries" in text, name
        assert "CHALLENGE_POLICY.require_same_lineup_tries" in text, name
        assert not re.search(r"if args\.(?:same_lineup_tries|max_fail_attempts)\s*<\s*\d+", text), name
        assert not re.search(r"max\(\s*1\s*,\s*int\((?:getattr\(args,\s*)?[\"']?same_lineup_tries", text), name
    print("  ok  挑战脚本统一复用全局策略模块且核心路径无本地阈值兜底")


def test_attempt_ledger_excludes_repeated_lineup():
    import tempfile
    mod = load_policy()
    key = mod.challenge_lineup_key({"pets": [{"id": 265}, {"id": 264}]})
    assert key == "264-265"
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, ".aoqi-challenge-attempts.json")
        ledger = mod.load_attempt_ledger(path)
        assert ledger["entries"] == []
        entry = mod.record_exhausted_lineup(
            path, activity="seasonpves4", tower_id=0, floor=30,
            lineup_key=key, attempts=10, tower_name="秩序之塔",
        )
        assert entry["key"] == "seasonpves4:0:30:264-265" and entry["exhausted"] is True
        ledger = mod.load_attempt_ledger(path)
        hit = mod.find_exhausted_lineup(
            ledger, activity="seasonpves4", tower_id=0, floor=30, lineup_key=key,
        )
        assert hit and hit["attempts"] == 10
        assert mod.find_exhausted_lineup(
            ledger, activity="seasonpves4", tower_id=0, floor=31, lineup_key=key,
        ) is None
        assert mod.find_exhausted_lineup(
            ledger, activity="seasonpves4", tower_id=0, floor=30, lineup_key="154-999",
        ) is None
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        try:
            mod.load_attempt_ledger(path)
        except ValueError as exc:
            assert "不是合法 JSON" in str(exc), exc
        else:
            raise AssertionError("损坏的尝试台账应 fail-closed 报错")
    print("  ok  已刷满失败阵容写入仓库外台账并在同关同阵容命中阻断")


def test_loop_core_rejects_below_ten():
    import types
    path = os.path.join(ROOT, "scripts", "aoqi-newbietraining-loop.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_policy_loop_core", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    try:
        mod.run_loop(types.SimpleNamespace(same_lineup_tries=9))
    except ValueError as exc:
        assert "--same-lineup-tries" in str(exc) and "不得低于 10" in str(exc), exc
    else:
        raise AssertionError("run_loop 应拒绝低于 10 的同阵刷关次数")
    print("  ok  闭环核心函数拒绝低于 10 的同阵刷关次数")


def main():
    test_policy_validation()
    test_scripts_use_shared_policy()
    test_loop_core_rejects_below_ten()
    test_attempt_ledger_excludes_repeated_lineup()
    print("aoqi.challenge_policy tests passed")


if __name__ == "__main__":
    main()
