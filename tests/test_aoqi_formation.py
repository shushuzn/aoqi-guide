#!/usr/bin/env python3
"""aoqi-formation.py 阵型方案管理接口包装测试。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-formation.py")
    spec = importlib.util.spec_from_file_location("aoqi_formation_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def raw_state(cfid=1, cpid=0):
    return {
        "fis": {
            "cfid": cfid,
            "fl": [
                {"id": 1, "lv": 5, "ps": "101#102#0#0#0#0#0#0#0", "p": 0, "n": "常规阵"},
                {"id": 2, "lv": 3, "ps": "201#202#0#0#0#0#0#0#0", "p": 0, "n": ""},
            ],
        },
        "plan17": {
            "cpid": cpid,
            "fl": [
                {"id": 17, "lv": 2, "ps": "301#302#0#0#0#0#0#0#0", "p": 0, "n": "方案A"},
                {"id": 17, "lv": 2, "ps": "401#402#0#0#0#0#0#0#0", "p": 1, "n": "方案B"},
            ],
        },
    }


def test_state_normalization_and_summary():
    mod = load_mod()
    st = mod.normalize_state(raw_state())
    assert st["currentFormationId"] == 1 and st["currentPlan"] == 0
    assert mod.normalize_state(raw_state() | {"r": 1, "$": "3--117"})["currentFormationId"] == 1
    try:
        mod.normalize_state(raw_state() | {"r": 1, "$": "1-1000"})
        raise AssertionError("1 类 $ 应报错")
    except RuntimeError:
        pass
    assert st["currentGroup"] is None
    assert len(st["formations"]) == 4
    assert st["formations"][0]["current"] is True
    assert st["formations"][1]["current"] is False
    assert st["formations"][2]["source"] == "plan" and st["formations"][2]["groupKey"] == 17
    summary = mod.summarize_state(st)
    assert summary["count"] == 4 and summary["normalCount"] == 2 and summary["planCount"] == 2
    assert summary["current"]["formationId"] == 1
    assert summary["groups"]["17"]["count"] == 2

    st2 = mod.normalize_state(raw_state(cfid=17, cpid=1))
    assert st2["currentFormationId"] == 17 and st2["currentPlan"] == 1
    assert st2["currentGroup"] == 17
    cur = [f for f in st2["formations"] if f["current"]]
    assert len(cur) == 1 and cur[0]["formationId"] == 17 and cur[0]["plan"] == 1
    print("  ok  阵型状态归一化与当前方案标记")


def test_switch_and_rename_plans():
    mod = load_mod()
    st = mod.normalize_state(raw_state())
    p = mod.make_switch_plan(st, 17, 1)
    assert p["allowed"] is True and p["needsWrite"] is True
    assert p["request"] == {
        "type": "xt", "ext": "PJXExtension", "cmd": "2_2_11",
        "payload": {"id": 17, "p": 1},
    }
    # 同一 formationId 多方案时要求 --plan
    amb = mod.make_switch_plan(st, 17, None)
    assert amb["allowed"] is False and len(amb["candidates"]) == 2
    assert any("--plan" in x for x in amb["blockedReasons"])
    # 已是当前方案阻断
    cur = mod.make_switch_plan(st, 1, 0)
    assert cur["allowed"] is False and any("已是当前" in x for x in cur["blockedReasons"])
    # 找不到目标阻断
    missing = mod.make_switch_plan(st, 99, 0)
    assert missing["allowed"] is False and any("找不到" in x for x in missing["blockedReasons"])

    rn = mod.make_rename_plan(st, 17, 0, "新方案")
    assert rn["allowed"] is True and rn["needsWrite"] is True
    assert rn["request"]["cmd"] == "2_2_19"
    assert rn["request"]["payload"] == {"id": 17, "p": 0, "n": "新方案"}
    assert mod.make_rename_plan(st, 17, 0, "   ")["allowed"] is False
    assert mod.make_rename_plan(st, 17, 0, "a\nb")["allowed"] is False
    assert mod.make_rename_plan(st, 17, None, "新方案")["allowed"] is False
    print("  ok  切换/改名计划与阻断条件")


def test_response_error_and_js_contract():
    mod = load_mod()
    assert mod.response_error({"r": 1}, "switch") is None
    assert mod.response_error({}, "switch") is None
    assert mod.response_error({"r": 0}, "switch") is None
    assert "超时" in mod.response_error({"__timeout": True}, "switch")
    err = mod.response_error({"r": 1, "$": 2}, "switch")
    assert err is not None and "服务端异常" in err
    assert mod.response_error({"r": 1, "$": "3--117"}, "switch") is None
    assert mod.response_error({"r": 0}, "rename") is not None
    assert mod.response_error({"r": 1}, "rename") is None
    assert "敏感文字" in mod.response_error({"r": 104}, "rename")
    assert "改名失败" in mod.response_error({"r": -1}, "rename")
    read_js = mod.build_read_js()
    assert "2_2_10" in read_js and "PJXExtension" in read_js
    write_js = mod.build_write_js("2_2_19", {"id": 17, "p": 0, "n": "新方案"})
    assert "2_2_19" in write_js and "PJXExtension" in write_js and "新方案" in write_js
    print("  ok  回包判定与 JS 构造")


def test_live_switch_rename_and_readback():
    mod = load_mod()
    td = tempfile.mkdtemp()
    out_path = os.path.join(td, "formation.json")

    class FakeClient:
        state = None
        calls = []
        rename_code = 1
        switch_no_change = False

        def __init__(self, **kwargs):
            pass

        def connect(self):
            pass

        def __enter__(self):
            return self

        def close(self):
            pass

        def eval(self, js):
            if "const cmd = '2_2_10'" in js:
                self.calls.append("read")
                return json.loads(json.dumps(self.state))
            if "2_2_11" in js:
                self.calls.append("switch")
                if not self.switch_no_change:
                    self.state["fis"]["cfid"] = 17
                    self.state["plan17"]["cpid"] = 1
                return {"r": 1}
            if "2_2_19" in js:
                self.calls.append("rename")
                if self.rename_code != 1:
                    return {"r": self.rename_code}
                self.state["plan17"]["fl"][0]["n"] = "新方案"
                return {"r": 1, "id": 17, "p": 0, "n": "新方案"}
            raise AssertionError("unexpected eval: " + js[:120])

    mod.load_api_module = lambda: type("FakeAPI", (), {"AQLibClient": FakeClient})

    def run(argv, rename_code=1, switch_no_change=False):
        FakeClient.calls = []
        FakeClient.rename_code = rename_code
        FakeClient.switch_no_change = switch_no_change
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = mod.main(argv + ["--out", out_path])
        with open(out_path, encoding="utf-8") as f:
            return rc, json.load(f)

    # 只读 list
    FakeClient.state = raw_state()
    rc, data = run(["--op", "list"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == ["read"]
    assert data["summary"]["count"] == 4 and data["summary"]["current"]["formationId"] == 1

    # switch 预览不发写
    rc, data = run(["--op", "switch", "--formation-id", "17", "--plan", "1"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == ["read"]
    assert data["summary"]["request"]["payload"] == {"id": 17, "p": 1}

    # switch 写入：写前重读 + 写 + 写后回读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "switch", "--formation-id", "17", "--plan", "1",
                    "--apply", "--user-said", "切换到方案B"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["read", "read", "switch", "read"]
    assert data["stateAfter"]["currentFormationId"] == 17
    assert data["stateAfter"]["currentPlan"] == 1
    assert data["stateAfter"]["current"]["name"] == "方案B"

    # 回读不一致阻断
    FakeClient.state = raw_state()
    FakeClient.switch_no_change = True
    rc, data = run(["--op", "switch", "--formation-id", "17", "--plan", "1",
                    "--apply", "--user-said", "切换到方案B"], switch_no_change=True)
    assert rc == 1 and data["verified"] is False and data["ok"] is False
    assert any("回读" in x for x in data["errors"])

    # rename 预览 + 写入 + 回读
    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--formation-id", "17", "--plan", "0", "--name", "新方案"])
    assert rc == 0 and data["readOnly"] is True and FakeClient.calls == ["read"]
    assert data["plan"]["request"]["payload"] == {"id": 17, "p": 0, "n": "新方案"}

    FakeClient.state = raw_state()
    rc, data = run(["--op", "rename", "--formation-id", "17", "--plan", "0", "--name", "新方案",
                    "--apply", "--user-said", "改名"])
    assert rc == 0 and data["applied"] is True and data["verified"] is True
    assert FakeClient.calls == ["read", "read", "rename", "read"]
    assert data["stateAfter"]["current"]["formationId"] == 1
    changed = [f for f in data["stateAfter"]["formations"] if f["formationId"] == 17 and f["plan"] == 0][0]
    assert changed["name"] == "新方案"

    # 敏感名称 104 不重试、不回读
    FakeClient.state = raw_state()
    FakeClient.rename_code = 104
    rc, data = run(["--op", "rename", "--formation-id", "17", "--plan", "0", "--name", "敏感",
                    "--apply", "--user-said", "改名"], rename_code=104)
    assert rc == 1 and data["ok"] is False and FakeClient.calls == ["read", "read", "rename"]
    assert any("敏感文字" in x for x in data["errors"])

    # 写前状态变化：目标已是当前方案时阻断且不发写请求
    FakeClient.state = raw_state(cfid=17, cpid=1)
    rc, data = run(["--op", "switch", "--formation-id", "17", "--plan", "1",
                    "--apply", "--user-said", "切换"])
    assert rc == 0 and data.get("blocked") is True and FakeClient.calls == ["read"]
    print("  ok  切换/改名实时写入门禁、回读与失败即停")


def test_cli_guards():
    mod = load_mod()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert mod.main(["--op", "switch", "--apply"]) == 2
        assert mod.main(["--op", "switch", "--formation-id", "17", "--apply"]) == 2
        assert mod.main(["--op", "rename", "--formation-id", "17", "--name", "x", "--apply"]) == 2
        assert mod.main(["--op", "rename", "--formation-id", "17"]) == 2
        assert mod.main(["--op", "list", "--out", os.path.join(ROOT, "bad.json")]) == 2
    print("  ok  CLI 写入门禁与仓库外输出约束")


if __name__ == "__main__":
    test_state_normalization_and_summary()
    test_switch_and_rename_plans()
    test_response_error_and_js_contract()
    test_live_switch_rename_and_readback()
    test_cli_guards()
    print("aoqi-formation 测试全部通过")