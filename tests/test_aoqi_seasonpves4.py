#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-seasonpves4.py 离线回归：状态解析、开放日程、操作门禁、协议载荷、回读判定与 CLI。"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-seasonpves4.py")
CST = dt.timezone(dt.timedelta(hours=8))


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_seasonpves4_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_info(*, floors=None, coins=264, minutes=4, quick=3, rl=3, hl=5, hc=0, lv=8,
              tc=False, ar=False, r=1):
    floors = list(floors if floors is not None else [19, 0, 0, 0, 0])
    return {
        "r": r, "f": floors, "mt": minutes, "lv": lv,
        "bp": [0, 0, 0, 0, 0], "tc": tc, "sc": coins, "ar": ar,
        "t": 1798718760342, "rl": rl, "ql": quick, "hc": hc, "hl": hl,
        "ba": [False, False, False, False, False],
    }


def make_formation(lingchu=True):
    return [
        {"id": 264, "raceId": 6506, "name": "[灵初]坚毅磐心·炼金", "isLingChu": bool(lingchu), "level": 120},
        {"id": 265, "raceId": 6486, "name": "[灵初]极睿知渊·哆啦", "isLingChu": bool(lingchu), "level": 120},
    ]


def make_state(*, info=None, formation=None, server_now=1798719016827, user_id=335036651):
    return {
        "info": info if info is not None else make_info(),
        "serverNow": server_now,
        "userId": user_id,
        "formation": make_formation() if formation is None else formation,
    }


def ts_ms(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=CST).timestamp() * 1000)


def test_parse_info_and_schedule():
    mod = load_mod()
    state = mod.parse_info_response(make_state())
    assert state["open"] is True and state["seasonLevel"] == 8
    assert state["floors"] == [19, 0, 0, 0, 0]
    assert state["coins"] == 264 and state["hangupMinutes"] == 4
    assert state["quickWeeklyRemaining"] == 3 and state["requestRemaining"] == 3
    assert state["serverDate"] == "20261231"
    assert [t["openFloor"] for t in state["towers"]] == [60, 40, 0, 0, 0]
    assert [t["nextFloor"] for t in state["towers"]] == [20, 1, None, None, None]
    assert state["towers"][0]["nextUnlockDate"] == "20270108"
    assert state["remainingOpenFloors"] == 81
    assert state["formation"]["allLingChu"] is True
    assert len(state["formation"]["pets"]) == 2
    assert state["assistedTowers"] == [False, False, False, False, False]
    info_ba = make_info()
    info_ba["ba"] = [True, False, True, False, False]
    assert mod.parse_info_response(make_state(info=info_ba))["assistedTowers"] == [True, False, True, False, False]

    early = mod.parse_info_response(make_state(server_now=ts_ms(2026, 12, 31)))
    assert [t["openFloor"] for t in early["towers"]] == [60, 40, 0, 0, 0]
    jan8 = mod.parse_info_response(make_state(server_now=ts_ms(2027, 1, 8)))
    assert [t["openFloor"] for t in jan8["towers"]] == [80, 60, 20, 0, 0]
    jan15 = mod.parse_info_response(make_state(server_now=ts_ms(2027, 1, 15)))
    assert [t["openFloor"] for t in jan15["towers"]] == [80, 80, 40, 20, 0]
    feb5 = mod.parse_info_response(make_state(server_now=ts_ms(2027, 2, 5)))
    assert [t["openFloor"] for t in feb5["towers"]] == [80, 80, 80, 80, 80]

    for bad in ({"r": 0, "f": [0] * 5}, {"r": 1, "f": [0, 0]},
                {"r": 1, "f": [0, 0, 0, 0, 81]}, {"r": 1, "f": "x"}):
        try:
            mod.parse_info_response(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"非法状态应报错：{bad}")
    try:
        mod.parse_info_response({"info": make_info(r=0)})
    except RuntimeError:
        pass
    else:
        raise AssertionError("r=0 应报错")


def test_plans_and_gates():
    mod = load_mod()
    state = mod.parse_info_response(make_state())
    info = mod.build_plan("info", state)
    assert info["allowed"] is True and info["kind"] == "info"

    claim = mod.build_plan("claim-hangup", state)
    assert claim["allowed"] is True and claim["request"]["cmd"] == "1008_20261231_sp2"
    assert claim["request"]["payload"] == {} and claim["request"]["generatesCi"] is True
    no_coins = mod.parse_info_response(make_state(info=make_info(coins=0)))
    blocked_claim = mod.build_plan("claim-hangup", no_coins)
    assert blocked_claim["allowed"] is False and "没有可领取" in blocked_claim["blockedReasons"][0]

    quick = mod.build_plan("quick-gain", state)
    assert quick["allowed"] is True and quick["request"]["cmd"] == "1008_20261231_sp3"
    assert quick["request"]["generatesCi"] is True
    assert quick["warnings"] and "先执行 claim-hangup" in quick["warnings"][0]
    no_quick = mod.parse_info_response(make_state(info=make_info(quick=0)))
    blocked_quick = mod.build_plan("quick-gain", no_quick)
    assert blocked_quick["allowed"] is False and "次数不足" in blocked_quick["blockedReasons"][0]

    fight = mod.build_plan("challenge", state)
    assert fight["allowed"] is True and fight["towerId"] == 0 and fight["targetFloor"] == 20
    assert fight["request"]["cmd"] == "1008_20261231_sp1"
    assert fight["request"]["payload"] == {"use": False, "sweep": False, "ti": 1}
    assert fight["request"]["generatesCi"] is True
    fight_use = mod.build_plan("challenge", state, use_system_training=True)
    assert fight_use["request"]["payload"]["use"] is True
    fight_t1 = mod.build_plan("challenge", state, tower=1)
    assert fight_t1["allowed"] is True and fight_t1["towerId"] == 1 and fight_t1["targetFloor"] == 1
    assert fight_t1["request"]["payload"]["ti"] == 2

    closed = mod.build_plan("challenge", state, tower=2)
    assert closed["allowed"] is False and "尚未开放" in closed["blockedReasons"][0]
    assert "20270108" in closed["blockedReasons"][0]
    bad_tower = mod.build_plan("challenge", state, tower=9)
    assert bad_tower["allowed"] is False and "无效的塔编号" in bad_tower["blockedReasons"][0]

    no_ling = mod.parse_info_response(make_state(formation=make_formation(False)))
    blocked_form = mod.build_plan("challenge", no_ling)
    assert blocked_form["allowed"] is False and "非灵初" in blocked_form["blockedReasons"][0]
    missing_form = mod.parse_info_response(make_state(formation=[]))
    assert missing_form["formation"] is None
    blocked_form2 = mod.build_plan("challenge", missing_form)
    assert blocked_form2["allowed"] is False and "阵型信息不可用" in blocked_form2["blockedReasons"][0]
    unknown_form = mod.parse_info_response(make_state(formation=[
        {"id": 264, "raceId": 6506, "name": "[灵初]坚毅磐心·炼金", "isLingChu": None, "level": 120},
        {"id": 265, "raceId": 6486, "name": "[灵初]极睿知渊·哆啦", "isLingChu": None, "level": 120},
    ]))
    assert unknown_form["formation"]["allLingChu"] is None
    blocked_unknown = mod.build_plan("challenge", unknown_form)
    assert blocked_unknown["allowed"] is False
    assert "时代无法确认" in blocked_unknown["blockedReasons"][0]
    assert "非灵初时代精灵" not in blocked_unknown["blockedReasons"][0]
    mixed_form = mod.parse_info_response(make_state(formation=[
        {"id": 264, "raceId": 6506, "name": "未知", "isLingChu": None, "level": 120},
        {"id": 265, "raceId": 6486, "name": "非灵初", "isLingChu": False, "level": 120},
    ]))
    assert mixed_form["formation"]["allLingChu"] is False
    assert mod.build_plan("challenge", mixed_form)["allowed"] is False

    help_plan = mod.build_plan("request-help", state)
    assert help_plan["allowed"] is True and help_plan["towerId"] == 0 and help_plan["targetFloor"] == 20
    assert help_plan["request"] == {
        "cmd": "1008_20261231_sp4", "payload": {"ti": 1}, "generatesCi": False,
    }
    help_t1 = mod.build_plan("request-help", state, tower=1)
    assert help_t1["allowed"] is True and help_t1["request"]["payload"] == {"ti": 2}
    no_rl = mod.parse_info_response(make_state(info=make_info(rl=0)))
    blocked_help = mod.build_plan("request-help", no_rl)
    assert blocked_help["allowed"] is False and "求助次数不足" in blocked_help["blockedReasons"][0]
    assert mod.build_plan("request-help", state, tower=2)["allowed"] is False

    list_plan = mod.build_plan("help-list", state, page=0)
    assert list_plan["allowed"] is True and list_plan["kind"] == "help-list"
    assert list_plan["request"] == {
        "cmd": "1008_20261231_sp5", "payload": {"pg": 0, "id": ""}, "generatesCi": False,
    }
    bad_page = mod.build_plan("help-list", state, page=-1)
    assert bad_page["allowed"] is False and "无效的页码" in bad_page["blockedReasons"][0]

    blocked_assist = mod.build_plan("claim-assist", state)
    assert blocked_assist["allowed"] is False and "协助奖励" in blocked_assist["blockedReasons"][0]
    ar_state = mod.parse_info_response(make_state(info=make_info(ar=True)))
    assist = mod.build_plan("claim-assist", ar_state)
    assert assist["allowed"] is True and assist["request"] == {
        "cmd": "1008_20261231_sp9", "payload": {}, "generatesCi": True,
    }

    done_t0 = mod.parse_info_response(make_state(info=make_info(floors=[60, 0, 0, 0, 0])))
    blocked_done = mod.build_plan("challenge", done_t0, tower=0)
    assert blocked_done["allowed"] is False and "已通关全部已开放层数" in blocked_done["blockedReasons"][0]
    auto_next = mod.build_plan("challenge", done_t0)
    assert auto_next["allowed"] is True and auto_next["towerId"] == 1 and auto_next["targetFloor"] == 1


def test_js_and_protocol_constants():
    mod = load_mod()
    st = mod.build_state_js(5000)
    assert "1008_20261231_sp0" in st and "FormationService" in st and "isLingChu" in st
    assert "let isLingChu = null;" in st and "isLingChu = false" not in st
    assert "sendXtMessage" in st and "serverNow" in st
    fight = mod.build_action_js(mod.CMD_FIGHT, {"use": False, "sweep": False, "ti": 1}, 5000)
    assert "1008_20261231_sp1" in fight and "getNewChangeSetId" in fight
    assert "sendXtMessage" in fight and '"ti": 1' in fight and '"sweep": false' in fight
    assert '"use": false' in fight and "ci: ci" in fight
    claim = mod.build_action_js(mod.CMD_CLAIM_HANGUP, {}, 5000)
    assert "1008_20261231_sp2" in claim and "getNewChangeSetId" in claim
    quick = mod.build_action_js(mod.CMD_QUICK_GAIN, {}, 5000)
    assert "1008_20261231_sp3" in quick
    help_req = mod.build_action_js(mod.CMD_REQUEST_HELP, {"ti": 1}, 5000, generate_ci=False)
    assert "1008_20261231_sp4" in help_req and '"ti": 1' in help_req
    assert "getNewChangeSetId" not in help_req and "ci: ci" not in help_req
    assert "body.__sentCi = null" in help_req
    help_list = mod.build_action_js(mod.CMD_HELP_LIST, {"pg": 0, "id": ""}, 5000, generate_ci=False)
    assert "1008_20261231_sp5" in help_list and '"pg": 0' in help_list and '"id": ""' in help_list
    assert "getNewChangeSetId" not in help_list
    assist = mod.build_action_js(mod.CMD_GAIN_ASSIST_REWARDS, {}, 5000)
    assert "1008_20261231_sp9" in assist and "getNewChangeSetId" in assist
    assert mod.CMD_REQUEST_HELP == "1008_20261231_sp4"
    assert mod.CMD_HELP_LIST == "1008_20261231_sp5"
    assert mod.CMD_GAIN_ASSIST_REWARDS == "1008_20261231_sp9"
    assert mod.TOWER_NAMES == ("秩序之塔", "命运之塔", "次元之塔", "终湮之塔", "希望之塔")
    assert mod.TOWER_COUNT == 5 and mod.FLOORS_PER_TOWER == 80
    assert mod.ERROR_MESSAGES[-7] == "出战阵容中有非灵初精灵"
    assert mod.ERROR_MESSAGES[-10] == "本周次数不足"


def test_outcome_claim_and_quick():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    plan_claim = mod.build_plan("claim-hangup", before)
    after_claim = mod.parse_info_response(make_state(info=make_info(coins=0, minutes=0)))
    out = mod.evaluate_outcome("claim-hangup", plan_claim, before, after_claim, {"r": 1})
    assert out["verified"] is True and out["verifiedByReadback"] is True
    assert out["coinsBefore"] == 264 and out["coinsAfter"] == 0
    out_bad = mod.evaluate_outcome("claim-hangup", plan_claim, before, before, {"r": 1})
    assert out_bad["verified"] is False and any("未清零" in x for x in out_bad["errors"])
    out_timeout = mod.evaluate_outcome("claim-hangup", plan_claim, before, after_claim, {"__timeout": True})
    assert out_timeout["verified"] is True and out_timeout["verifiedByReadback"] is True
    assert out_timeout["resolution"] == "confirmed_effect" and out_timeout["resolvedByReadback"] is True
    out_timeout_unchanged = mod.evaluate_outcome("claim-hangup", plan_claim, before, before, {"__timeout": True})
    assert out_timeout_unchanged["verified"] is False
    assert any("禁止自动重试" in x for x in out_timeout_unchanged["errors"])
    assert out_timeout_unchanged["resolution"] == "uncertain"

    plan_quick = mod.build_plan("quick-gain", before)
    after_quick = mod.parse_info_response(make_state(info=make_info(coins=0, quick=2, minutes=0)))
    out_q = mod.evaluate_outcome("quick-gain", plan_quick, before, after_quick, {"r": 1})
    assert out_q["verified"] is True and out_q["quickWeeklyRemainingBefore"] == 3
    assert out_q["quickWeeklyRemainingAfter"] == 2
    out_q_bad = mod.evaluate_outcome("quick-gain", plan_quick, before, before, {"r": 1})
    assert out_q_bad["verified"] is False and any("未减 1" in x for x in out_q_bad["errors"])
    out_q_err = mod.evaluate_outcome("quick-gain", plan_quick, before, before, {"r": -10})
    assert out_q_err["verified"] is False and any("本周次数不足" in x for x in out_q_err["errors"])


def test_outcome_challenge():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    plan = mod.build_plan("challenge", before)
    after_win = mod.parse_info_response(make_state(info=make_info(floors=[20, 0, 0, 0, 0])))
    out = mod.evaluate_outcome("challenge", plan, before, after_win,
                               {"r": 1, "win": True, "br": {"win": 0}})
    assert out["verified"] is True and out["win"] is True and out["advanced"] is True
    assert out["floorBefore"] == 19 and out["floorAfter"] == 20

    out_loss = mod.evaluate_outcome("challenge", plan, before, before,
                                    {"r": 1, "br": {"win": 1}})
    assert out_loss["verified"] is True and out_loss["win"] is False and out_loss["advanced"] is False
    out_no_adv = mod.evaluate_outcome("challenge", plan, before, before,
                                      {"r": 1, "win": True, "br": {"win": 0}})
    assert out_no_adv["verified"] is False and any("未推进" in x for x in out_no_adv["errors"])
    out_missing = mod.evaluate_outcome("challenge", plan, before, after_win, {"r": 1})
    assert out_missing["verified"] is False and any("胜负标记" in x for x in out_missing["errors"])
    out_timeout = mod.evaluate_outcome("challenge", plan, before, after_win, {"__timeout": True})
    assert out_timeout["verified"] is True and out_timeout["win"] is True
    assert out_timeout["resolution"] == "confirmed_effect" and out_timeout["verifiedByReadback"] is True
    out_timeout_same = mod.evaluate_outcome("challenge", plan, before, before, {"__timeout": True})
    assert out_timeout_same["verified"] is False
    assert any("禁止自动重试" in x for x in out_timeout_same["errors"])
    out_service = mod.evaluate_outcome("challenge", plan, before, before,
                                       {"r": -5, "$": "2-28"})
    assert out_service["verified"] is True and out_service["win"] is False
    assert out_service["serviceFailure"] is True and out_service["retryableFailure"] is True
    assert out_service["resolution"] == "confirmed_no_effect" and out_service["errors"] == []
    assert "战斗服务失败" in out_service["writeError"]
    out_service_after = mod.evaluate_outcome("challenge", plan, before, after_win,
                                             {"r": -5, "$": "2-28"})
    assert out_service_after["verified"] is True and out_service_after["win"] is True
    out_service_no_read = mod.evaluate_outcome("challenge", plan, before, None,
                                               {"r": -5, "$": "2-28"}, readback_error="boom")
    assert out_service_no_read["verified"] is False
    assert any("写后回读异常" in x and "禁止自动重试" in x for x in out_service_no_read["errors"])
    out_err = mod.evaluate_outcome("challenge", plan, before, before, {"r": -7})
    assert out_err["verified"] is False and any("非灵初" in x for x in out_err["errors"])
    # 顶层 win 优先于 br.win
    out_override = mod.evaluate_outcome("challenge", plan, before, before,
                                        {"r": 1, "win": False, "br": {"win": 0}})
    assert out_override["verified"] is True and out_override["win"] is False


def test_cli_readonly_and_gates():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(make_state(), f, ensure_ascii=False)

        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["readOnly"] is True and data["writeAttempted"] == 0
        assert data["stateBefore"]["coins"] == 264
        assert "秩序之塔：19/60 层" in r.stdout

        r_info_apply = run_cli(["--op", "info", "--apply", "--offline",
                                "--state-file", state_path, "--out", out_path])
        assert r_info_apply.returncode == 0
        assert json.load(open(out_path, encoding="utf-8"))["writeAttempted"] == 0
        assert "忽略" in r_info_apply.stderr

        r_challenge = run_cli(["--op", "challenge", "--offline", "--state-file", state_path, "--out", out_path])
        assert r_challenge.returncode == 0, (r_challenge.stdout, r_challenge.stderr)
        d_ch = json.load(open(out_path, encoding="utf-8"))
        assert d_ch["plan"]["allowed"] is True and d_ch["applied"] is False
        assert d_ch["plan"]["request"]["payload"] == {"use": False, "sweep": False, "ti": 1}
        assert d_ch["plan"]["request"]["generatesCi"] is True
        assert d_ch["plan"]["targetFloor"] == 20

        r_claim = run_cli(["--op", "claim-hangup", "--offline", "--state-file", state_path, "--out", out_path])
        assert r_claim.returncode == 0
        d_claim = json.load(open(out_path, encoding="utf-8"))
        assert d_claim["plan"]["allowed"] is True and d_claim["plan"]["request"]["generatesCi"] is True

        r_apply = run_cli(["--op", "challenge", "--apply", "--user-said", "完成这个活动",
                           "--offline", "--state-file", state_path, "--out", out_path])
        assert r_apply.returncode == 2
        assert "--apply 不能与 --offline 同用" in r_apply.stderr

        r_no_said = run_cli(["--op", "claim-hangup", "--apply", "--offline",
                             "--state-file", state_path, "--out", out_path])
        assert r_no_said.returncode == 2
        assert "--user-said" in r_no_said.stderr

        r_out = run_cli(["--op", "info", "--offline", "--state-file", state_path,
                         "--out", os.path.join(ROOT, "should_not_write.json")])
        assert r_out.returncode == 2
        assert "仓库外" in r_out.stderr

        closed_path = os.path.join(td, "closed.json")
        with open(closed_path, "w", encoding="utf-8") as f:
            json.dump(make_state(info=make_info(floors=[60, 40, 0, 0, 0])), f, ensure_ascii=False)
        r_closed = run_cli(["--op", "challenge", "--offline", "--state-file", closed_path, "--out", out_path])
        assert r_closed.returncode == 0
        d_closed = json.load(open(out_path, encoding="utf-8"))
        assert d_closed["blocked"] is True and "没有可挑战" in d_closed["plan"]["blockedReasons"][0]



def test_outcome_help_and_assist():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    plan_help = mod.build_plan("request-help", before)
    after_help = mod.parse_info_response(make_state(info=make_info(rl=2)))
    out_help = mod.evaluate_outcome("request-help", plan_help, before, after_help,
                                    {"r": 1, "uid": 123, "ti": 1})
    assert out_help["verified"] is True and out_help["requestRemainingBefore"] == 3
    assert out_help["requestRemainingAfter"] == 2 and out_help["uid"] == 123
    out_help_bad = mod.evaluate_outcome("request-help", plan_help, before, before, {"r": 1})
    assert out_help_bad["verified"] is False and any("未减 1" in x for x in out_help_bad["errors"])
    out_help_timeout = mod.evaluate_outcome("request-help", plan_help, before, after_help,
                                            {"__timeout": True})
    assert out_help_timeout["verified"] is True and out_help_timeout["verifiedByReadback"] is True
    assert out_help_timeout["resolvedByReadback"] is True

    ar_before = mod.parse_info_response(make_state(info=make_info(ar=True)))
    plan_assist = mod.build_plan("claim-assist", ar_before)
    after_assist = mod.parse_info_response(make_state(info=make_info(ar=False)))
    out_assist = mod.evaluate_outcome("claim-assist", plan_assist, ar_before, after_assist, {"r": 1})
    assert out_assist["verified"] is True and out_assist["hasAssistRewardAfter"] is False
    out_assist_bad = mod.evaluate_outcome("claim-assist", plan_assist, ar_before, ar_before, {"r": 1})
    assert out_assist_bad["verified"] is False and any("仍为可领取" in x for x in out_assist_bad["errors"])
    out_assist_timeout = mod.evaluate_outcome("claim-assist", plan_assist, ar_before, after_assist,
                                              {"__timeout": True})
    assert out_assist_timeout["verified"] is True and out_assist_timeout["verifiedByReadback"] is True


def test_parse_help_list():
    mod = load_mod()
    parsed = mod.parse_help_list_response({
        "r": 1, "n": 2, "hc": 3,
        "l": [
            {"uid": 123, "ti": 1, "f": 20, "t": 1798718760342, "ch": 1, "nm": "盟友甲"},
            {"uid": 456, "ti": 2, "f": 1, "t": 1798718760342, "ch": 0, "nm": "盟友乙"},
        ],
    })
    assert parsed["count"] == 2 and parsed["total"] == 2 and parsed["helpAvailableCount"] == 3
    assert parsed["items"][0] == {
        "uid": 123, "ti": 1, "f": 20, "t": 1798718760342, "ch": True, "name": "盟友甲",
    }
    assert mod.parse_help_list_response({"r": 1, "l": []})["total"] == 0
    try:
        mod.parse_help_list_response({"r": -15})
    except RuntimeError as exc:
        assert "不在联盟" in str(exc)
    else:
        raise AssertionError("r=-15 应报错")
    try:
        mod.parse_help_list_response({"r": 1, "l": "bad"})
    except RuntimeError:
        pass
    else:
        raise AssertionError("l 非数组应报错")


class FakeClient:
    def __init__(self, mod, state, actions, *, fail_state_calls=(), on_action=None):
        self.mod = mod
        self.info = copy.deepcopy(state["info"])
        self.formation = copy.deepcopy(state.get("formation"))
        self.server_now = state.get("serverNow", 0)
        self.user_id = state.get("userId")
        self.actions = list(actions)
        self.fail_state_calls = set(fail_state_calls)
        self.on_action = on_action
        self.state_calls = 0
        self.action_calls = []

    def connect(self):
        return None

    def __enter__(self):
        return self

    def close(self):
        return None

    def default_effect(self, cmd, js, resp):
        if resp.get("r") != 1:
            return
        if cmd == self.mod.CMD_FIGHT:
            win = resp.get("win") is True
            br = resp.get("br")
            if isinstance(br, dict) and br.get("win") == 0:
                win = True
            if win:
                m = re.search(r'"ti"\s*:\s*(\d+)', js)
                assert m, js
                tower = int(m.group(1)) - 1
                self.info["f"][tower] += 1
                self.info["sc"] = self.info.get("sc", 0) + 10
        elif cmd == self.mod.CMD_CLAIM_HANGUP:
            self.info["sc"] = 0
            self.info["mt"] = 0
        elif cmd == self.mod.CMD_QUICK_GAIN:
            self.info["ql"] = max(0, int(self.info["ql"]) - 1)
            self.info["sc"] = 0
            self.info["mt"] = 0
        elif cmd == self.mod.CMD_REQUEST_HELP:
            self.info["rl"] = max(0, int(self.info["rl"]) - 1)
        elif cmd == self.mod.CMD_GAIN_ASSIST_REWARDS:
            self.info["ar"] = False

    def eval(self, js):
        if self.mod.CMD_INFO in js:
            self.state_calls += 1
            if self.state_calls in self.fail_state_calls:
                raise RuntimeError("state boom")
            return {
                "info": copy.deepcopy(self.info),
                "formation": copy.deepcopy(self.formation),
                "serverNow": self.server_now,
                "userId": self.user_id,
            }
        cmd = None
        for name in (
            self.mod.CMD_FIGHT, self.mod.CMD_CLAIM_HANGUP, self.mod.CMD_QUICK_GAIN,
            self.mod.CMD_REQUEST_HELP, self.mod.CMD_HELP_LIST, self.mod.CMD_GAIN_ASSIST_REWARDS,
        ):
            if name in js:
                cmd = name
                break
        assert cmd is not None, js
        self.action_calls.append((cmd, js))
        assert self.actions, f"没有为 {cmd} 准备假回包"
        item = self.actions.pop(0)
        resp = copy.deepcopy(item["resp"])
        if self.on_action is not None:
            self.on_action(cmd, js, resp, self.info)
        else:
            self.default_effect(cmd, js, resp)
        return resp


def run_main_fake(mod, fake, argv):
    orig = mod.load_api_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=lambda *a, **k: fake)
    try:
        return mod.main(argv)
    finally:
        mod.load_api_module = orig


def test_main_challenge_service_failure_retry_and_clear():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [
        {"resp": {"r": -5, "$": "2-28"}},
        {"resp": {"r": 1, "br": {"win": 0}}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--apply", "--user-said", "完成这个活动",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0, data
    assert data["ok"] is True and data["applied"] is True and data["verified"] is True
    assert data["clearedCount"] == 1 and data["attemptCount"] == 2
    assert data["floorsAfter"] == [20, 0, 0, 0, 0]
    assert data["errors"] == []
    assert fake.state_calls == 3
    assert data["attempts"][0]["serviceFailure"] is True
    assert data["attempts"][0]["retryableFailure"] is True
    assert data["attempts"][0]["resolution"] == "confirmed_no_effect"
    assert data["attempts"][0]["errors"] == []
    assert data["attempts"][1]["win"] is True and data["attempts"][1]["serviceFailure"] is False
    assert data["attempts"][1]["floorAfter"] == 20


def test_main_challenge_stops_after_max_losses():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [
        {"resp": {"r": 1, "br": {"win": 1}}},
        {"resp": {"r": 1, "br": {"win": 1}}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--apply", "--user-said", "完成这个活动",
            "--max-fail-attempts", "2", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert data["ok"] is False and data["applied"] is True
    assert data["attemptCount"] == 2 and data["clearedCount"] == 0
    assert data["floorsAfter"] == [19, 0, 0, 0, 0]
    assert any("同阵连续 2 次挑战失败" in x for x in data["errors"])
    assert data["attempts"][0]["resolution"] == "confirmed_no_effect"
    assert data["attempts"][1]["resolution"] == "confirmed_no_effect"
    assert fake.state_calls == 3


def test_main_claim_readback_exception_keeps_applied():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [{"resp": {"r": 1}}], fail_state_calls={2})
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "claim-hangup", "--apply", "--user-said", "领取挂机收益",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert data["applied"] is True
    assert data["verified"] is False
    assert data["writeAttempted"] == 1 and data["writeOk"] == 1
    assert data["stateAfter"] is None
    assert "state boom" in (data["readbackError"] or "")
    assert any("写后回读异常" in x and "禁止自动重试" in x for x in data["errors"])
    assert len(fake.action_calls) == 1


def test_main_ambiguous_claim_readback_unchanged_warns():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [{"resp": {"__timeout": True}}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "claim-hangup", "--apply", "--user-said", "领取挂机收益",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert data["applied"] is True and data["verified"] is False
    assert data["ambiguousWrite"] == 1 and data["writeOk"] == 0
    assert data["writeUncertain"] is True
    assert data["stateAfter"]["coins"] == 264
    assert any("仍不确定" in x and "禁止自动重试" in x for x in data["errors"])
    assert fake.state_calls == 2
    assert len(fake.action_calls) == 1


def test_main_request_help_and_claim_assist():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [{"resp": {"r": 1, "uid": 123, "ti": 1}}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "request-help", "--tower", "0", "--apply",
            "--user-said", "完成这个活动", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0, data
    assert data["ok"] is True and data["verified"] is True
    assert data["plan"]["request"] == {
        "cmd": "1008_20261231_sp4", "payload": {"ti": 1}, "generatesCi": False,
    }
    assert data["stateAfter"]["requestRemaining"] == 2
    assert data["iterations"][0]["uid"] == 123
    assert data["iterations"][0]["resolution"] == "confirmed_effect"
    assert "1008_20261231_sp4" in fake.action_calls[0][1]
    assert "getNewChangeSetId" not in fake.action_calls[0][1]

    fake2 = FakeClient(mod, make_state(info=make_info(ar=True)), [{"resp": {"r": 1}}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc2 = run_main_fake(mod, fake2, [
            "--op", "claim-assist", "--apply", "--user-said", "领取协助奖励",
            "--out", out, "--wait-ms", "100",
        ])
        data2 = json.load(open(out, encoding="utf-8"))
    assert rc2 == 0, data2
    assert data2["ok"] is True and data2["verified"] is True
    assert data2["stateAfter"]["hasAssistReward"] is False
    assert data2["iterations"][0]["hasAssistRewardBefore"] is True
    assert data2["iterations"][0]["hasAssistRewardAfter"] is False
    assert "getNewChangeSetId" in fake2.action_calls[0][1]


def test_main_help_list_live_readonly():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [{"resp": {
        "r": 1, "n": 1, "hc": 2,
        "l": [{"uid": 123, "ti": 1, "f": 20, "t": 1798718760342, "ch": 1, "nm": "盟友"}],
    }}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, ["--op", "help-list", "--out", out, "--wait-ms", "100"])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0, data
    assert data["ok"] is True and data["readOnly"] is True
    assert data["writeAttempted"] == 0 and data["applied"] is False
    assert data["helpList"]["count"] == 1 and data["helpList"]["total"] == 1
    assert data["helpList"]["helpAvailableCount"] == 2
    assert data["helpList"]["items"][0]["name"] == "盟友"
    assert "getNewChangeSetId" not in fake.action_calls[0][1]
    assert fake.state_calls == 1


def test_main_quick_gain_stops_when_exhausted():
    mod = load_mod()
    fake = FakeClient(mod, make_state(info=make_info(coins=0, quick=1)), [{"resp": {"r": 1}}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "quick-gain", "--count", "3", "--apply",
            "--user-said", "快速领取", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0, data
    assert data["ok"] is True and data["verified"] is True
    assert len(data["iterations"]) == 1
    assert "次数已用完" in data["stopReason"]
    assert data["stateAfter"]["quickWeeklyRemaining"] == 0
    assert len(fake.action_calls) == 1


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-seasonpves4 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
