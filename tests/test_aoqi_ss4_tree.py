#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-ss4-tree.py 离线回归：配置校验、状态解析、升级/方案计划门禁、回读判定与 CLI。"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-ss4-tree.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_ss4_tree_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_info(*, level=8, exp=234560, points=1, use=0, plans=None):
    plans = plans if plans is not None else [{"name": "", "nodes": []} for _ in range(10)]
    return {
        "r": 1, "level": level, "exp": exp, "points": points, "use": use,
        "config": copy.deepcopy(plans),
    }


def write_state(payload):
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return path


def test_config_and_state_parse():
    mod = load_mod()
    cfg = mod.load_config()
    assert cfg["expItemId"] == 3303 and cfg["pointInterval"] == 5 and cfg["pointLimit"] == 32
    assert len(cfg["layers"]) == 5 and len(cfg["nodes"]) == 38 and len(cfg["levels"]) == 180
    assert cfg["levels"][0]["expAccumulate"] == 0 and cfg["levels"][-1]["level"] == 180
    state = mod.parse_state(
        {"info": make_info(), "item3303": 197613,
         "serverNow": 1798689600000}, cfg)
    assert state["level"] == 8 and state["exp"] == 234560 and state["points"] == 1
    assert state["pointsAtLevel"] == 1 and state["expRemaining"] == 5440
    assert state["item3303"] == 197613 and state["use"] == 0 and len(state["plans"]) == 10
    assert state["today"] == "20261231"
    for bad in (
        {"r": 0, "level": 8, "exp": 1, "points": 1, "use": 0, "config": make_info()["config"]},
        make_info(level=0),
        make_info(use=10),
        make_info(plans=[{"name": "", "nodes": []}] * 9),
        make_info(plans=[{"name": "", "nodes": [{"talentId": 999, "talentLv": 1}]}] + make_info()["config"][1:]),
        make_info(plans=[{"name": "", "nodes": [{"talentId": 111, "talentLv": 9}]}] + make_info()["config"][1:]),
    ):
        try:
            mod.parse_state({"info": bad, "item3303": 1, "serverNow": 1798689600000}, cfg)
        except mod.StateError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形状态：{bad!r}")


def test_upgrade_plan_gates():
    mod = load_mod()
    cfg = mod.load_config()
    state = mod.parse_state({"info": make_info(), "item3303": 197613, "serverNow": 1798689600000}, cfg)

    class Args:
        times = 3
        plan_id = 0
        name = "S4方案"
        nodes = ""
        use_plan = True

    plan = mod.build_plan("upgrade", state, cfg, Args())
    assert plan["allowed"] is True
    assert plan["request"] == {"cmd": "1008_20261231_sds1", "payload": {}}
    assert plan["times"] == 3
    Args.times = 501
    assert mod.build_plan("upgrade", state, cfg, Args())["allowed"] is False
    Args.times = 3
    no_item = dict(state, item3303=0)
    blocked = mod.build_plan("upgrade", no_item, cfg, Args())
    assert blocked["allowed"] is False and "4:3303" in blocked["blockedReasons"][0]
    missing_item = dict(state, item3303=None)
    assert mod.build_plan("upgrade", missing_item, cfg, Args())["allowed"] is False
    max_state = dict(state, level=180, exp=8970000, expRemaining=0)
    assert mod.build_plan("upgrade", max_state, cfg, Args())["allowed"] is False


def test_save_plan_gates_and_evaluation():
    mod = load_mod()
    cfg = mod.load_config()
    state = mod.parse_state({"info": make_info(), "item3303": 197613, "serverNow": 1798689600000}, cfg)

    class Args:
        times = 1
        plan_id = 0
        name = "S4方案"
        nodes = "111:1"
        use_plan = True

    plan = mod.build_plan("save-plan", state, cfg, Args())
    assert plan["allowed"] is True and plan["evaluation"]["spent"] == 1
    assert plan["request"] == {
        "cmd": "1008_20261231_sds2",
        "payload": {"id": 0, "use": 0, "name": "S4方案",
                    "nodes": [{"talentId": 111, "talentLv": 1}]},
    }
    Args.nodes = "111:2"
    assert mod.build_plan("save-plan", state, cfg, Args())["allowed"] is False
    Args.nodes = "121:1"
    blocked = mod.build_plan("save-plan", state, cfg, Args())
    assert blocked["allowed"] is False and any("第 2 层" in e for e in blocked["blockedReasons"])
    Args.nodes = "111:1,121:1"
    over = mod.build_plan("save-plan", state, cfg, Args())
    assert over["allowed"] is False and any("点数超限" in e for e in over["blockedReasons"])
    rich = dict(state, points=5)
    Args.nodes = "111:3,121:2"
    assert mod.build_plan("save-plan", rich, cfg, Args())["allowed"] is True
    Args.name = ""
    assert mod.build_plan("save-plan", rich, cfg, Args())["allowed"] is False
    Args.name = "12345678"
    assert mod.build_plan("save-plan", rich, cfg, Args())["allowed"] is False
    Args.name = "S4方案"
    Args.nodes = "999:1"
    assert mod.build_plan("save-plan", rich, cfg, Args())["allowed"] is False
    Args.nodes = "111:1,111:1"
    assert mod.build_plan("save-plan", rich, cfg, Args())["allowed"] is False
    Args.nodes = "clear"
    cleared = mod.build_plan("save-plan", rich, cfg, Args())
    assert cleared["allowed"] is True and cleared["request"]["payload"]["nodes"] == []
    maxed = dict(state, points=12)
    Args.nodes = "311:3,312:4,322:1"
    no_prereq = mod.build_plan("save-plan", maxed, cfg, Args())
    assert no_prereq["allowed"] is False and any("前置" in e for e in no_prereq["blockedReasons"])
    Args.nodes = "311:3,312:5,322:1"
    assert mod.build_plan("save-plan", maxed, cfg, Args())["allowed"] is True


def test_readback_and_cli_offline():
    mod = load_mod()
    cfg = mod.load_config()
    before = mod.parse_state({"info": make_info(), "item3303": 197613, "serverNow": 1798689600000}, cfg)
    after = mod.parse_state({
        "info": make_info(level=9, exp=240000, points=1),
        "item3303": 197612, "serverNow": 1798689600000,
    }, cfg)

    class Args:
        times = 1
        plan_id = 0
        name = "S4方案"
        nodes = "121:3,122:1,123:3,111:3,112:1"
        use_plan = True

    # 升级成功与回读一致
    write_out = {
        "appliedCount": 1, "applied": True,
        "attempts": [{"index": 1, "ok": True, "expBefore": 234560, "expAfter": 240000}],
    }
    mod.evaluate_readback("upgrade", {"allowed": True}, before, after, write_out)
    assert write_out["ok"] is True and write_out["verified"] is True
    assert write_out["expGained"] == 5440 and write_out["item3303Consumed"] == 1

    # 道具未减少 = 回读失败
    bad_after = copy.deepcopy(after)
    bad_after["item3303"] = 197613
    bad = dict(write_out, attempts=copy.deepcopy(write_out["attempts"]), errors=[])
    mod.evaluate_readback("upgrade", {"allowed": True}, before, bad_after, bad)
    assert bad["ok"] is False and any("4:3303" in e for e in bad["errors"])

    # 方案保存成功与名称/节点不一致
    plan = mod.build_plan("save-plan", before, cfg, Args())
    # 用 10 点方案不满足当前 1 点，构造 1 点方案用于回读
    Args.nodes = "111:2"
    plan = mod.build_plan("save-plan", before, cfg, Args())
    assert plan["allowed"] is False
    Args.nodes = "111:1"
    plan = mod.build_plan("save-plan", before, cfg, Args())
    after_plan = mod.parse_state({
        "info": make_info(plans=[{"name": "S4方案", "nodes": [{"talentId": 111, "talentLv": 1}]}] + make_info()["config"][1:]),
        "item3303": 197613, "serverNow": 1798689600000,
    }, cfg)
    save_out = {"applied": True, "errors": []}
    mod.evaluate_readback("save-plan", plan, before, after_plan, save_out)
    assert save_out["ok"] is True and save_out["verifiedByReadback"] is True
    bad_plan_state = mod.parse_state({
        "info": make_info(plans=[{"name": "错名", "nodes": [{"talentId": 111, "talentLv": 1}]}] + make_info()["config"][1:]),
        "item3303": 197613, "serverNow": 1798689600000,
    }, cfg)
    save_bad = {"applied": True, "errors": []}
    mod.evaluate_readback("save-plan", plan, before, bad_plan_state, save_bad)
    assert save_bad["ok"] is False and any("名称不符" in e for e in save_bad["errors"])

    js = mod.build_state_js(5000)
    assert "1008_20261231_sds0" in js and "ItemService" in js and "getMyItemQuantityById(3303)" in js
    aj = mod.build_action_js(mod.CMD_UPGRADE, {}, 5000)
    assert "1008_20261231_sds1" in aj and "sendXtMessage" in aj
    sj = mod.build_action_js(mod.CMD_SAVE, {"id": 0, "use": 0, "name": "S4方案", "nodes": []}, 5000)
    assert "1008_20261231_sds2" in sj and '"name": "S4方案"' in sj
    assert mod.build_state_js(0) == mod.build_state_js(1)
    assert mod.build_action_js(mod.CMD_UPGRADE, {}, 0) == mod.build_action_js(mod.CMD_UPGRADE, {}, 1)

    state_path = write_state({"info": make_info(), "item3303": 197613, "serverNow": 1798689600000})
    out_path = os.path.join(tempfile.mkdtemp(), "out.json")
    try:
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "等级 8/180" in r.stdout
        r = run_cli(["--op", "upgrade", "--times", "2", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "1008_20261231_sds1" in r.stdout
        r = run_cli(["--op", "save-plan", "--plan-id", "0", "--name", "S4方案", "--nodes", "111:1",
                     "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0 and "1008_20261231_sds2" in r.stdout
        r = run_cli(["--op", "upgrade", "--apply", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
        r = run_cli(["--op", "upgrade", "--apply", "--user-said", "测试", "--offline",
                     "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path,
                     "--out", os.path.join(ROOT, "tmp-out.json")])
        assert r.returncode == 2 and "仓库外" in r.stderr
        r = run_cli(["--op", "info", "--wait-ms", "0", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 2
    finally:
        for p in (state_path, out_path):
            try:
                os.unlink(p)
            except OSError:
                pass
