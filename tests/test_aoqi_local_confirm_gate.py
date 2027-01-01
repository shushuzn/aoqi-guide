#!/usr/bin/env python3
"""所有关卡挑战统一本地确认硬门禁回归：缺失确认文件必须零连接拦截。"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")
FIXTURE = os.path.join(HERE, "fixtures", "local_confirm.json")


def run(script, argv):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script)] + argv,
                          capture_output=True, text=True, timeout=20)


def run_gate(argv):
    return subprocess.run([sys.executable, "-m", "aoqi.local_confirm_gate"] + argv,
                          cwd=ROOT, capture_output=True, text=True, timeout=20)


def test_gate_cli_valid_and_invalid():
    r = run_gate(["--confirm-file", FIXTURE, "--stage-id", "wen1", "--json"])
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    assert doc["ok"] is True and doc["summary"]["confirmed"] is True
    bad = os.path.join(tempfile.mkdtemp(), "bad.json")
    json.dump({"confirmed": False, "verdict": "failed"}, open(bad, "w", encoding="utf-8"))
    r2 = run_gate(["--confirm-file", bad])
    assert r2.returncode == 2 and "阻断" in r2.stdout


def test_challenge_wrappers_missing_confirm_block_before_connect():
    td = tempfile.mkdtemp()
    out = os.path.join(td, "out.json")
    cases = [
        ("aoqi-lingchuwen.py", ["--op", "fight", "--stage", "1", "--apply", "--user-said", "挑战", "--out", out]),
        ("aoqi-seasonpves4.py", ["--op", "challenge", "--apply", "--user-said", "挑战", "--out", out]),
        ("aoqi-newbietraining.py", ["--op", "challenge", "--apply", "--user-said", "挑战", "--out", out]),
        ("aoqi-arena.py", ["--op", "fight", "--target-rank", "1", "--apply", "--user-said", "挑战", "--out", out]),
        ("aoqi-lingchuzhengli.py", ["--op", "fight", "--stage", "1", "--apply", "--user-said", "挑战", "--out", out]),
    ]
    for script, argv in cases:
        r = run(script, argv)
        assert r.returncode == 2, (script, r.returncode, r.stderr)
        assert "本地模拟确认门禁未通过" in r.stderr, (script, r.stderr)
        assert not os.path.exists(out), script


def test_generic_challenge_execute_once_requires_confirm_file():
    spec = importlib.util.spec_from_file_location("aoqi_challenge_gate_test", os.path.join(SCRIPTS, "aoqi-challenge.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    td = tempfile.mkdtemp()
    plan_path = os.path.join(td, "plan.json")
    plan = {
        "stage": "wanhua1", "title": "测试", "entry": ["测试入口"], "user_named_pages": ["测试入口"],
        "lineup": [{"cell": 0, "sid": "318831"}],
        "request": {"type": "xt", "ext": "ActivityExt", "cmd": "1_1_1", "payload": {}},
    }
    json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False)
    fp = mod.plan_hash(mod.validate_plan(plan))
    try:
        mod.execute_once(plan_path, fp, "确认", os.path.join(td, "r.json"), sender=lambda p: {"ok": True})
    except mod.PlanError as exc:
        assert "本地模拟确认门禁未通过" in str(exc)
    else:
        raise AssertionError("通用挑战缺少确认文件应被拦截")


if __name__ == "__main__":
    test_gate_cli_valid_and_invalid()
    print("  ok  统一门禁 CLI 校验 confirmed 文档并拒绝非 confirmed")
    test_challenge_wrappers_missing_confirm_block_before_connect()
    print("  ok  各挑战包装缺少 --confirm-file 时连接前 exit 2 零写入")
    test_generic_challenge_execute_once_requires_confirm_file()
    print("  ok  aoqi-challenge 通用单次挑战同样强制确认文件")
