#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-eternalbattlefield.py 离线回归：状态解析、挑战计划门禁、载荷、回读判定与 CLI。"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-eternalbattlefield.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_eternalbattlefield_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_raw(*, p0=False, dp0=None, wk2_progress=None, wk2_damage=None):
    dp0 = list(dp0 or [False, False])
    wk2_progress = list(wk2_progress or [0, 0])
    wk2_damage = list(wk2_damage or [0, 0])
    return {
        "r": 1,
        "fo": True,
        "battle24": {
            "lvl": {
                "p": 0,
                "pets": [False, False, False, True, True, False],
                "pm": [p0, False, False, False, False, False],
                "sublvl0": {"dp": dp0},
                "sublvl1": {"dp": [False, False, False]},
                "sublvl2": {"dp": [False, False, False]},
                "sublvl3": {"dp": [False, False, False]},
                "sublvl4": {"dp": [False, False, False]},
                "sublvl5": {"dp": [False] * 6, "ps0": 0, "rh0": 0, "sp0": ""},
            },
            "wc": {
                "c0": {"progress": [0, 0], "damage": [0, 0], "pets": [False, False]},
                "c1": {"progress": [0, 0], "damage": [0, 0], "pets": [False, True]},
                "c2": {"progress": wk2_progress, "damage": wk2_damage, "pets": [True, False]},
            },
        },
    }


def test_parse_info_and_metadata():
    mod = load_mod()
    state = mod.parse_info_response(make_raw())
    assert state["open"] is True and state["currentCampaign"] == 24
    camp = state["campaigns"][0]
    assert camp["passedCount"] == 0 and camp["ownedPetCount"] == 2
    assert len(camp["bigLevels"]) == 6
    assert [b["index"] for b in camp["bigLevels"]] == [0, 1, 2, 3, 4, 5]
    assert camp["bigLevels"][0]["unlocked"] is True
    assert camp["bigLevels"][1]["unlocked"] is False
    assert camp["bigLevels"][0]["subLevels"][0]["subLevelId"] == 326
    assert camp["bigLevels"][0]["subLevels"][0]["teamId"] == 33989
    assert camp["bigLevels"][0]["subLevels"][0]["bossHp"] == 100000000
    assert state["nextFight"] == {"campaign": 24, "bigLevel": 0, "subLevel": 0,
                                 "subLevelId": 326, "teamId": 33989,
                                 "bossHp": 100000000, "buffIds": [44, 48]}
    weeks = {w["week"]: w for w in camp["weeks"]}
    assert sorted(weeks) == [0, 1, 2]
    assert weeks[2]["featuredPets"] == [7758, 7779]
    assert weeks[2]["maxProgress"] == 8 and weeks[2]["progressCount"] == 0
    assert camp["featuredPets"] == [7744, 7748, 7752, 7758, 7763, 7779]
    try:
        mod.parse_info_response({"r": 0})
    except RuntimeError:
        pass
    else:
        raise AssertionError("r=0 应报错")


def test_plan_rules_and_payloads():
    mod = load_mod()
    state = mod.parse_info_response(make_raw())
    info = mod.build_plan("info", state, campaign=24)
    assert info["allowed"] is True and info["kind"] == "info"
    p = mod.build_plan("fight", state, campaign=24, big_level=0, sub_level=0)
    assert p["allowed"] is True and p["buff"] == 44
    assert p["request"]["cmd"] == "1008_20240705_ebf4"
    assert p["request"]["payload"] == {"bi": 24, "lvl": 0, "slvl": 0, "t": 44}
    p48 = mod.build_plan("fight", state, campaign=24, big_level=0, sub_level=1, buff=48)
    assert p48["allowed"] is True and p48["request"]["payload"]["t"] == 48
    assert mod.build_plan("fight", state, campaign=24, big_level=0, sub_level=0, buff=45)["allowed"] is False
    assert mod.build_plan("fight", state, campaign=24, big_level=1, sub_level=0)["allowed"] is False
    assert mod.build_plan("fight", state, campaign=24, big_level=0, sub_level=2)["allowed"] is False
    state_p1 = mod.parse_info_response(make_raw(dp0=[True, False]))
    assert mod.build_plan("fight", state_p1, campaign=24, big_level=0, sub_level=0)["allowed"] is False
    assert mod.build_plan("fight", state_p1, campaign=24, big_level=0, sub_level=1)["allowed"] is True
    state_pass0 = mod.parse_info_response(make_raw(p0=True, dp0=[True, True]))
    assert mod.build_plan("fight", state_pass0, campaign=24, big_level=1, sub_level=0)["allowed"] is True

    w = mod.build_plan("week-fight", state, campaign=24, week=2, sub_level=0)
    assert w["allowed"] is True
    assert w["request"]["cmd"] == "1008_20240705_ebf7"
    assert w["request"]["payload"] == {"bi": 24, "lvl": 2, "slvl": 0}
    assert mod.build_plan("week-fight", state, campaign=24, week=3, sub_level=0)["allowed"] is False
    assert mod.build_plan("week-fight", state, campaign=24, week=2, sub_level=2)["allowed"] is False

    c = mod.build_plan("claim-progress", state, campaign=24)
    assert c["allowed"] is True
    assert c["request"]["cmd"] == "1008_20240705_ebf2"
    assert c["request"]["payload"] == {"bi": 24, "star": -1}
    assert mod.build_plan("claim-progress", state, campaign=24, star=-2)["allowed"] is False


def test_action_js_and_protocol_constants():
    mod = load_mod()
    js = mod.build_action_js(mod.CMD_FIGHT, {"bi": 24, "lvl": 0, "slvl": 0, "t": 44}, 5000)
    assert "1008_20240705_ebf4" in js and "sendXtMessage" in js and "getNewChangeSetId" in js
    assert '"bi": 24' in js and '"t": 44' in js and "payload.ci = ci" in js
    st = mod.build_state_js(5000)
    assert "1008_20240705_ebf0" in st and "removeEventListener" in st
    assert mod.build_state_js(0) == mod.build_state_js(1)
    assert mod.build_action_js(mod.CMD_FIGHT, {"bi": 24, "lvl": 0, "slvl": 0, "t": 44}, 0) == mod.build_action_js(mod.CMD_FIGHT, {"bi": 24, "lvl": 0, "slvl": 0, "t": 44}, 1)
    assert mod.main(["--wait-ms", "0"]) == 2
    assert mod.CAMPAIGN_META[24]["bigLevels"][5]["subLevelIds"] == [368, 369, 370, 371, 372, 373]
    assert mod.CAMPAIGN_META[24]["bigLevels"][4]["needPassLv"] == [2, 3]
    assert mod.CAMPAIGN_META[24]["weeks"][2]["featuredPets"] == [7758, 7779]


def test_outcome_verification():
    mod = load_mod()
    plan = mod.build_plan("fight", mod.parse_info_response(make_raw()), campaign=24, big_level=0, sub_level=0)
    before = mod.parse_info_response(make_raw())
    after_pass = mod.parse_info_response(make_raw(dp0=[True, False]))
    out = mod.evaluate_outcome("fight", plan, before, after_pass,
                               {"r": 1, "damage": 100000000, "br": {"win": 0}})
    assert out["passed"] is True and out["verified"] is True and out["errors"] == []
    assert out["verifiedByReadback"] is True
    out_fail = mod.evaluate_outcome("fight", plan, before, before,
                                    {"r": 1, "damage": 50000000, "br": {"win": 1}})
    assert out_fail["passed"] is False and out_fail["verified"] is True
    assert out_fail["bossHp"] == 100000000 and out_fail["damagePct"] == 50.0
    assert out_fail["damageGap"] == 50000000 and out_fail["stopAfterFailure"] is True
    assert "禁止自动连续重试或切换增益连打" in out_fail["failurePolicy"]
    assert out["damagePct"] == 100.0 and out["damageGap"] == 0 and out["stopAfterFailure"] is False
    out_bad = mod.evaluate_outcome("fight", plan, before, before, {"r": 1})
    assert out_bad["verified"] is False and out_bad["errors"]
    out_r0 = mod.evaluate_outcome("fight", plan, before, after_pass, {"r": 0})
    assert out_r0["verified"] is False and out_r0["errors"]

    wplan = mod.build_plan("week-fight", before, campaign=24, week=2, sub_level=0)
    after_week = mod.parse_info_response(make_raw(wk2_progress=[1, 0], wk2_damage=[60000000, 0]))
    wout = mod.evaluate_outcome("week-fight", wplan, before, after_week,
                                {"r": 1, "p": 1, "damage": 60000000, "br": {"win": 1}})
    assert wout["verified"] is True and wout["verifiedByReadback"] is True
    assert wout["progress"] == 1 and wout["damage"] == 60000000
    wbad = mod.evaluate_outcome("week-fight", wplan, before, after_week,
                                {"r": 1, "p": 2, "damage": 60000000, "br": {"win": 1}})
    assert wbad["verified"] is False and wbad["errors"]
    wreg = mod.evaluate_outcome("week-fight", wplan, after_week, before,
                                {"r": 1, "p": 0, "damage": 0, "br": {"win": 1}})
    assert wreg["verified"] is False and wreg["errors"]

    cplan = mod.build_plan("claim-progress", before, campaign=24)
    cout = mod.evaluate_outcome("claim-progress", cplan, before, before, {"r": 1})
    assert cout["verified"] is True
    cfail = mod.evaluate_outcome("claim-progress", cplan, before, before, {"r": 0})
    assert cfail["verified"] is False and any("写请求失败" in x for x in cfail["errors"])
    ctimeout = mod.evaluate_outcome("claim-progress", cplan, before, before, {"__timeout": True})
    assert ctimeout["verified"] is False and ctimeout["verifiedByReadback"] is False
    assert any("禁止自动重试" in x and "无法回读确认" in x for x in ctimeout["errors"])


def test_cli_readonly_and_gates():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"response": make_raw()}, f)
        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["readOnly"] is True and data["writeAttempted"] == 0
        assert data["plan"]["allowed"] is True and data["plan"]["kind"] == "info"
        assert data["stateBefore"]["nextFight"]["subLevelId"] == 326

        # --op info 强制只读：忽略 --apply，不索要 --user-said，也不写
        r_info_apply = run_cli(["--op", "info", "--apply",
                                "--offline", "--state-file", state_path, "--out", out_path])
        assert r_info_apply.returncode == 0, (r_info_apply.stdout, r_info_apply.stderr)
        di = json.load(open(out_path, encoding="utf-8"))
        assert di["ok"] is True and di["readOnly"] is True and di["applied"] is False
        assert di["writeAttempted"] == 0 and di["plan"]["allowed"] is True
        assert "忽略" in r_info_apply.stderr

        r2 = run_cli(["--op", "fight", "--big-level", "0", "--sub-level", "0",
                      "--offline", "--state-file", state_path, "--out", out_path])
        assert r2.returncode == 0, (r2.stdout, r2.stderr)
        d2 = json.load(open(out_path, encoding="utf-8"))
        assert d2["plan"]["allowed"] is True and d2["applied"] is False and d2["payload"] is None
        assert d2["writeAttempted"] == 0

        r3 = run_cli(["--op", "fight", "--big-level", "0", "--sub-level", "0", "--apply",
                      "--user-said", "去打永恒战场", "--offline", "--state-file", state_path, "--out", out_path])
        assert r3.returncode == 2
        r4 = run_cli(["--op", "fight", "--big-level", "1", "--sub-level", "0",
                      "--offline", "--state-file", state_path, "--out", out_path])
        assert r4.returncode == 0, (r4.stdout, r4.stderr)
        d4 = json.load(open(out_path, encoding="utf-8"))
        assert d4["blocked"] is True and d4["plan"]["allowed"] is False
        r5 = run_cli(["--op", "week-fight", "--week", "2", "--sub-level", "0",
                      "--offline", "--state-file", state_path, "--out", out_path])
        assert r5.returncode == 0, (r5.stdout, r5.stderr)
        d5 = json.load(open(out_path, encoding="utf-8"))
        assert d5["plan"]["request"]["payload"] == {"bi": 24, "lvl": 2, "slvl": 0}
        r6 = run_cli(["--op", "claim-progress", "--offline", "--state-file", state_path, "--out", out_path])
        assert r6.returncode == 0, (r6.stdout, r6.stderr)
        d6 = json.load(open(out_path, encoding="utf-8"))
        assert d6["plan"]["request"]["payload"] == {"bi": 24, "star": -1}


def test_fight_attempt_ledger_blocks_automatic_retry():
    mod = load_mod()
    wu = mod.load_write_utils()
    with tempfile.TemporaryDirectory() as td:
        ledger = os.path.join(td, "attempts.json")
        before = mod.parse_info_response(make_raw())
        plan = mod.build_plan("fight", before, campaign=24, big_level=0, sub_level=0)
        after_pass = mod.parse_info_response(make_raw(dp0=[True, False]))
        out_fail = mod.evaluate_outcome("fight", plan, before, before,
                                        {"r": 1, "damage": 50000000, "br": {"win": 0}})
        mod.record_fight_attempt(ledger, plan, out_fail, wu)
        block = mod.fight_retry_block(ledger, 24, 0, 0)
        assert block and "禁止自动连续重试或切换增益连打" in block
        assert "50.0%" in block and "50000000" in block
        assert mod.fight_retry_block(ledger, 24, 0, 1) is None
        assert mod.fight_retry_block(ledger, 24, 1, 0) is None
        out_pass = mod.evaluate_outcome("fight", plan, before, after_pass,
                                         {"r": 1, "damage": 100000000, "br": {"win": 1}})
        mod.record_fight_attempt(ledger, plan, out_pass, wu)
        assert mod.fight_retry_block(ledger, 24, 0, 0) is None
        with open(ledger, encoding="utf-8") as f:
            data = json.load(f)
        assert data["attempts"] == {}
        parser = mod.build_parser()
        args = parser.parse_args(["--op", "fight", "--big-level", "0", "--sub-level", "0",
                                  "--apply", "--user-said", "再打一次", "--allow-retry"])
        assert args.allow_retry is True
        bad_payloads = [
            "{bad",
            json.dumps({"schema": "aoqi-ebf-attempts/1", "attempts": {"24:0:0": "failed"}}),
            json.dumps({"schema": "aoqi-ebf-attempts/1",
                        "attempts": {"24:0:0": {"lastResult": "unknown"}}}),
            json.dumps({"schema": "aoqi-ebf-attempts/1",
                        "attempts": {"bad-key": {"lastResult": "failed"}}}),
            json.dumps({"attempts": {"24:0:0": {"lastResult": "failed"}}}),
        ]
        for payload in bad_payloads:
            with open(ledger, "w", encoding="utf-8") as f:
                f.write(payload)
            try:
                mod.fight_retry_block(ledger, 24, 0, 0)
            except RuntimeError:
                pass
            else:
                raise AssertionError(f"损坏的尝试记录应报错：{payload}")


class FakeClient:
    def __init__(self, mod, state, resp, *, fail_state_calls=()):
        self.mod = mod
        self.state = copy.deepcopy(state)
        self.resp = copy.deepcopy(resp)
        self.fail_state_calls = set(fail_state_calls)
        self.state_calls = 0
        self.action_calls = []

    def connect(self):
        return None

    def __enter__(self):
        return self

    def close(self):
        return None

    def eval(self, js):
        if self.mod.CMD_INFO in js:
            self.state_calls += 1
            if self.state_calls in self.fail_state_calls:
                raise RuntimeError("state boom")
            return copy.deepcopy(self.state)
        self.action_calls.append(js)
        return copy.deepcopy(self.resp)


def test_main_readback_exception_preserves_applied():
    mod = load_mod()
    fake = FakeClient(mod, make_raw(), {"r": 1}, fail_state_calls={2})
    orig = mod.load_api_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=lambda *a, **k: fake)
    try:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            rc = mod.main([
                "--op", "claim-progress", "--apply", "--user-said", "领取进度奖励",
                "--out", out, "--wait-ms", "100",
            ])
            data = json.load(open(out, encoding="utf-8"))
    finally:
        mod.load_api_module = orig
    assert rc == 1
    assert data["applied"] is True and data["verified"] is False
    assert data["writeAttempted"] == 1 and data["writeOk"] == 1
    assert data["stateAfter"] is None
    assert "state boom" in (data["readbackError"] or "")
    assert any("写后回读异常" in x and "禁止自动重试" in x for x in data["errors"])
    assert len(fake.action_calls) == 1


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-eternalbattlefield 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()