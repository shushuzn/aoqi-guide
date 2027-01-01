#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-seasonpves4.py 离线回归：状态解析、开放日程、操作门禁、协议载荷、回读判定与 CLI。"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import importlib.util
import io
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


def assert_js_syntax(js, label):
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tmp:
        tmp.write(js)
        path = tmp.name
    try:
        proc = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=30)
    finally:
        os.unlink(path)
    assert proc.returncode == 0, f"{label} JS 语法错误：{proc.stderr}"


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


def make_state(*, info=None, formation=None, server_now=1798719016827, user_id=335036651,
               league_id=8001):
    return {
        "info": info if info is not None else make_info(),
        "serverNow": server_now,
        "userId": user_id,
        "leagueId": league_id,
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

    quick_blocked = mod.build_plan("quick-gain", state)
    assert quick_blocked["allowed"] is False and "覆盖" in quick_blocked["blockedReasons"][0]
    assert quick_blocked["warnings"] and "覆盖" in quick_blocked["warnings"][0]
    quick = mod.build_plan("quick-gain", state, allow_overwrite_hangup=True)
    assert quick["allowed"] is True and quick["request"]["cmd"] == "1008_20261231_sp3"
    assert quick["request"]["generatesCi"] is True
    assert quick["warnings"] and "覆盖" in quick["warnings"][0]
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
    assert_js_syntax(st, "build_state_js")
    for label, js in (
        ("fight", fight), ("claim", claim), ("quick", quick),
        ("help_req", help_req), ("help_list", help_list), ("assist", assist),
    ):
        assert_js_syntax(js, label)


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
    assert out["verifiedByReadback"] is True and out["resolvedByReadback"] is True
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
        self.league_id = state.get("leagueId")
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
        elif cmd == self.mod.CMD_HELP_MEMBER:
            self.info["hl"] = max(0, int(self.info["hl"]) - 1)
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
                "leagueId": self.league_id,
            }
        cmd = None
        commands = sorted((
            self.mod.CMD_FIGHT, self.mod.CMD_CLAIM_HANGUP, self.mod.CMD_QUICK_GAIN,
            self.mod.CMD_REQUEST_HELP, self.mod.CMD_HELP_LIST, self.mod.CMD_HELP_MEMBER,
            self.mod.CMD_ASSIST_RECORDS, self.mod.CMD_GAIN_ASSIST_REWARDS,
            self.mod.CMD_UNION_PROGRESS,
        ), key=len, reverse=True)
        for name in commands:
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
    argv = list(argv)
    if "--apply" in argv and "--op" in argv and argv[argv.index("--op") + 1] == "challenge" and "--confirm-file" not in argv:
        argv += ["--confirm-file", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "local_confirm.json")]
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
            "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0, data
    assert data["ok"] is True and data["applied"] is True and data["verified"] is True
    assert data["clearedCount"] == 1 and data["attemptCount"] == 2
    assert data["verifiedByReadback"] is True
    assert data["floorsAfter"] == [20, 0, 0, 0, 0]
    assert data["errors"] == []
    assert fake.state_calls == 3
    assert data["attempts"][0]["serviceFailure"] is True
    assert data["attempts"][0]["retryableFailure"] is True
    assert data["attempts"][0]["resolution"] == "confirmed_no_effect"
    assert data["attempts"][0]["errors"] == []
    assert data["attempts"][0]["ok"] is False
    assert data["attempts"][1]["win"] is True and data["attempts"][1]["serviceFailure"] is False
    assert data["attempts"][1]["floorAfter"] == 20 and data["attempts"][1]["ok"] is True


def test_main_challenge_interval_between_requests():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [
        {"resp": {"r": -5, "$": "2-28"}},
        {"resp": {"r": 1, "br": {"win": 0}}},
    ])
    sleeps = []
    orig_sleep = mod.time.sleep
    mod.time.sleep = lambda sec: sleeps.append(sec)
    try:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            rc = run_main_fake(mod, fake, [
                "--op", "challenge", "--apply", "--user-said", "完成这个活动",
                "--challenge-interval-ms", "250", "--out", out, "--wait-ms", "100",
            ])
            data = json.load(open(out, encoding="utf-8"))
    finally:
        mod.time.sleep = orig_sleep
    assert rc == 0 and data["clearedCount"] == 1
    assert 0.25 in sleeps, sleeps


def test_main_challenge_stops_after_max_losses():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [{"resp": {"r": 1, "br": {"win": 1}}} for _ in range(10)])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--apply", "--user-said", "完成这个活动",
            "--max-fail-attempts", "10", "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
        ledger_path = os.path.join(td, ".aoqi-challenge-attempts.json")
        ledger = json.load(open(ledger_path, encoding="utf-8"))
        fake2 = FakeClient(mod, make_state(), [])
        rc2 = run_main_fake(mod, fake2, [
            "--op", "challenge", "--apply", "--user-said", "完成这个活动",
            "--max-fail-attempts", "10", "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data2 = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert data["ok"] is False and data["applied"] is True and data["verified"] is False
    assert data["attemptCount"] == 10 and data["clearedCount"] == 0
    assert data["verifiedByReadback"] is False
    assert [a["ok"] for a in data["attempts"]] == [False] * 10
    assert data["floorsAfter"] == [19, 0, 0, 0, 0]
    assert any("同阵连续 10 次挑战失败" in x and "官方通用挑战攻略" in x for x in data["errors"])
    assert all(a["resolution"] == "confirmed_no_effect" for a in data["attempts"])
    assert fake.state_calls == 11
    assert ledger["schema"] == "aoqi-challenge-attempts/1"
    assert ledger["entries"][0]["key"] == "seasonpves4:0:20:264-265"
    assert ledger["entries"][0]["exhausted"] is True and ledger["entries"][0]["attempts"] == 10
    assert rc2 == 0 and data2["ok"] is True and data2["blocked"] is True
    assert data2["attemptCount"] == 0 and data2["applied"] is False
    assert fake2.action_calls == []
    assert any("已验证不可行" in x and "禁止原样重复尝试" in x
               for x in data2["summary"]["blockedReasons"])
    assert data2["summary"]["exhaustedLineup"]["lineupKey"] == "264-265"


def test_cli_rejects_max_fail_attempts_below_ten():
    r = run_cli(["--op", "challenge", "--apply", "--user-said", "挑战", "--max-fail-attempts", "9"])
    assert r.returncode == 2 and "不得低于 10" in r.stderr, (r.returncode, r.stderr)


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



def test_parse_info_strict_fields_league_and_repeat_info():
    mod = load_mod()
    info = make_info()
    info["bp"] = [100, 0, 0, 0, 0]
    info["ba"] = [True, False, False, False, False]
    state = mod.parse_info_response(make_state(info=info, league_id=0))
    assert state["leagueId"] == 0
    assert state["repeatPowers"] == [100, 0, 0, 0, 0]
    assert state["assistedTowers"] == [True, False, False, False, False]

    bads = []
    for mutate in (
        lambda d: d["info"].pop("sc"),
        lambda d: d["info"].__setitem__("sc", "1"),
        lambda d: d["info"].__setitem__("sc", -1),
        lambda d: d["info"].__setitem__("ar", "yes"),
        lambda d: d["info"].__setitem__("ba", [True] * 5) or d["info"].pop("bp"),
        lambda d: d["info"].__setitem__("bp", [1, 2]),
        lambda d: d["info"].__setitem__("bp", [1, 2, 3, 4, "x"]),
        lambda d: d["info"].__setitem__("ba", [1, 0, "x", 0, 0]),
        lambda d: d["info"].__setitem__("f", [0, 0, 0, 0, 0, 0]),
        lambda d: d["info"].__setitem__("bp", [1, 1, 1, 1, 1, 1]),
        lambda d: d["info"].__setitem__("ba", [0, 0, 0, 0, 0, 0]),
        lambda d: d.__setitem__("serverNow", 0),
        lambda d: d.pop("serverNow"),
        lambda d: d.__setitem__("leagueId", -1),
        lambda d: d.__setitem__("leagueId", "8001"),
    ):
        d = make_state()
        mutate(d)
        try:
            mod.parse_info_response(d)
        except RuntimeError as e:
            bads.append(str(e))
        else:
            raise AssertionError("应拒绝畸形状态")
    assert any("sc" in e for e in bads) and any("ar" in e for e in bads)
    assert any("ba" in e for e in bads) and any("serverNow" in e for e in bads)
    assert any("leagueId" in e for e in bads)
    assert any("f 不是" in e for e in bads) and any("bp 不是" in e for e in bads)
    assert any("ba 不是" in e for e in bads)

    js = mod.build_state_js(1000)
    assert "LeagueService" in js and "leagueId" in js and "rawNow" in js
    assert "? leagueId : null;" in js
    assert "brief === null" in js and "brief == null" not in js
    assert "__timeout: true }), 1)" in mod.build_state_js(0)
    assert "floor_before+1" in mod.__doc__ and "回读层数未推进" not in mod.__doc__


def test_offline_response_wrapper_preserves_outer_metadata():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        base = make_state(league_id=0)
        wrapped = {
            "response": base["info"],
            "serverNow": base["serverNow"],
            "formation": base["formation"],
            "userId": base["userId"],
            "leagueId": base["leagueId"],
        }
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(wrapped, f, ensure_ascii=False)
        r = run_cli(["--op", "request-help", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["stateBefore"]["serverDate"] == "20261231"
        assert data["stateBefore"]["leagueId"] == 0
        assert data["stateBefore"]["formation"]["allLingChu"] is True
        assert data["plan"]["allowed"] is False and "未加入联盟" in data["plan"]["blockedReasons"][0]


def test_parse_help_records_union_strict():
    mod = load_mod()
    page = mod.parse_help_list_response({"r": 1, "n": 2, "l": [
        {"uid": 11, "ti": 1, "f": 20, "t": 1798719016, "ch": True, "nm": "甲"},
        {"uid": 12, "ti": 2, "f": 10, "ch": 0, "nm": "乙"},
    ]})
    assert page["total"] == 2 and page["helpAvailableCount"] == 1
    assert page["items"][0]["name"] == "甲" and page["items"][1]["ch"] is False
    assert page["totalExplicit"] is True
    page_hc = mod.parse_help_list_response({"r": 1, "hc": 7, "l": []})
    assert page_hc["helpAvailableCount"] == 7 and page_hc["helpAvailableExplicit"] is True
    page_no_n = mod.parse_help_list_response({"r": 1, "l": []})
    assert page_no_n["totalExplicit"] is False and page_no_n["total"] == 0
    for bad in (
        {"r": 1, "l": ["x"]},
        {"r": 1, "l": [{"uid": 1, "ti": 1, "f": 20}]},
        {"r": 1, "l": [{"uid": "1", "ti": 1, "f": 20, "ch": True}]},
        {"r": 1, "l": [{"uid": 1, "ti": 6, "f": 20, "ch": True}]},
        {"r": 1, "l": [{"uid": 1, "ti": 1, "f": 81, "ch": True}]},
        {"r": 1, "l": [], "hc": -1},
        {"r": 1, "l": [], "n": "2"},
    ):
        try:
            mod.parse_help_list_response(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形求助列表: {bad}")

    records = mod.parse_assist_records_response({"r": 1, "n": 1, "l": [
        {"uid": 21, "ti": 3, "f": 5, "t": 1798719016, "d": "out", "nm": "丙"},
    ]}, page=2)
    assert records["page"] == 2 and records["items"][0]["d"] == "out"
    assert records["items"][0]["name"] == "丙" and records["totalExplicit"] is True
    assert mod.parse_assist_records_response({"r": 1, "l": []})["totalExplicit"] is False
    try:
        mod.parse_assist_records_response({"r": 1, "l": [{"uid": 1, "ti": 0, "f": 5, "d": "out", "nm": "x"}]})
    except RuntimeError:
        pass
    else:
        raise AssertionError("应拒绝非法协助记录")

    union = mod.parse_union_progress_response({"r": 1, "l": [
        {"f": 20, "nm": "甲"}, {"f": 20, "nm": "乙"}, {"f": 18, "nm": "丙"},
    ]})
    assert union["count"] == 3 and union["skipped"] == 0
    assert union["floorCounts"] == {"20": 2, "18": 1}
    # 官方前端跳过 f<=0 / 空 nm 的占位成员，不因整包失败。
    union_skipped = mod.parse_union_progress_response({"r": 1, "l": [
        {"f": 0, "nm": "占位"}, {"f": 20, "nm": "甲"}, {"f": -1, "nm": "负"},
        {"f": 20, "nm": ""}, {"f": 20}, {"f": 20, "nm": None},
    ]})
    assert union_skipped["count"] == 1 and union_skipped["skipped"] == 5
    assert union_skipped["floorCounts"] == {"20": 1}
    for bad_union in (
        {"r": 1, "l": [{"nm": "甲"}]},
        {"r": 1, "l": [{"f": 20, "nm": 123}]},
        {"r": 1, "l": [{"f": 81, "nm": "甲"}]},
    ):
        try:
            mod.parse_union_progress_response(bad_union)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"应拒绝畸形联盟进度: {bad_union}")


def test_plans_help_member_records_union_and_league_gates():
    mod = load_mod()
    state = mod.parse_info_response(make_state())
    help_member = mod.build_plan("help-member", state, tower=0, uid=123)
    assert help_member["allowed"] is True
    assert help_member["request"] == {
        "cmd": "1008_20261231_sp6", "payload": {"uid": 123, "ti": 1}, "generatesCi": False,
    }
    assert mod.build_plan("help-member", state, tower=0)["allowed"] is False
    assert mod.build_plan("help-member", state, uid=123)["allowed"] is False
    assert mod.build_plan("help-member", state, tower=2, uid=123)["allowed"] is False
    no_help = mod.parse_info_response(make_state(info=make_info(hl=0)))
    assert mod.build_plan("help-member", no_help, tower=0, uid=123)["allowed"] is False
    no_league = mod.parse_info_response(make_state(league_id=0))
    assert mod.build_plan("help-member", no_league, tower=0, uid=123)["allowed"] is False
    assert mod.build_plan("request-help", no_league)["allowed"] is False
    assert mod.build_plan("help-list", no_league)["allowed"] is False
    union_no_league = mod.build_plan("union-progress", no_league)
    assert union_no_league["allowed"] is False and "未加入联盟" in union_no_league["blockedReasons"][0]
    unknown_league = mod.parse_info_response(make_state(league_id=None))
    for op, kwargs in (
        ("help-member", {"tower": 0, "uid": 123}),
        ("request-help", {}),
        ("help-list", {}),
        ("union-progress", {}),
    ):
        unknown_plan = mod.build_plan(op, unknown_league, **kwargs)
        assert unknown_plan["allowed"] is False
        assert "无法确认联盟状态" in unknown_plan["blockedReasons"][0]
    assert unknown_league["leagueId"] is None
    assert mod.build_plan("assist-records", unknown_league)["allowed"] is True

    records = mod.build_plan("assist-records", state, page=2)
    assert records["request"] == {
        "cmd": "1008_20261231_sp7", "payload": {"pg": 2}, "generatesCi": False,
    }
    assert mod.build_plan("assist-records", state, page=101)["allowed"] is False
    progress = mod.build_plan("union-progress", state)
    assert progress["allowed"] is True and progress["towerId"] == 0
    assert progress["request"] == {
        "cmd": "1008_20261231_sp10", "payload": {"ti": 1}, "generatesCi": False,
    }
    assert mod.build_plan("union-progress", state, tower=2)["allowed"] is False
    assert mod.build_plan("union-progress", state, tower=9)["allowed"] is False


def test_outcome_help_member_and_definite_failure_readback():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    plan = mod.build_plan("help-member", before, tower=0, uid=123)
    after = mod.parse_info_response(make_state(info=make_info(hl=4)))
    ok = mod.evaluate_outcome("help-member", plan, before, after,
                              {"r": 1, "uid": 123, "ti": 1})
    assert ok["verified"] is True and ok["resolution"] == "confirmed_effect"
    assert ok["helpRemainingBefore"] == 5 and ok["helpRemainingAfter"] == 4
    bad_uid = mod.evaluate_outcome("help-member", plan, before, after,
                                   {"r": 1, "uid": 999, "ti": 1})
    assert bad_uid["resolution"] == "conflict" and any("uid" in x for x in bad_uid["errors"])
    bad_ti = mod.evaluate_outcome("help-member", plan, before, after,
                                  {"r": 1, "uid": 123, "ti": 2})
    assert bad_ti["resolution"] == "conflict" and any("目标塔" in x for x in bad_ti["errors"])
    timeout = mod.evaluate_outcome("help-member", plan, before, after, {"__timeout": True})
    assert timeout["verified"] is True and timeout["resolvedByReadback"] is True
    no_change = mod.evaluate_outcome("help-member", plan, before, before, {"r": 1, "uid": 123, "ti": 1})
    assert no_change["resolution"] == "conflict"

    req_plan = mod.build_plan("request-help", before)
    mismatch = mod.evaluate_outcome("request-help", req_plan, before,
                                    mod.parse_info_response(make_state(info=make_info(rl=2))),
                                    {"r": 1, "uid": 123, "ti": 2})
    assert mismatch["resolution"] == "conflict" and any("目标塔" in x for x in mismatch["errors"])

    # 明确失败回包但回读显示状态已变化：判定为已确认生效并保留原始错误信息。
    ch_plan = mod.build_plan("challenge", before)
    after_win = mod.parse_info_response(make_state(info=make_info(floors=[20, 0, 0, 0, 0])))
    flaky = mod.evaluate_outcome("challenge", ch_plan, before, after_win, {"r": -7})
    assert flaky["verified"] is True and flaky["resolution"] == "confirmed_effect"
    assert flaky["writeError"] is None and "非灵初" in flaky["originalWriteError"]
    claim_plan = mod.build_plan("claim-hangup", before)
    after_claim = mod.parse_info_response(make_state(info=make_info(coins=0, minutes=0)))
    claim_flaky = mod.evaluate_outcome("claim-hangup", claim_plan, before, after_claim, {"r": -1})
    assert claim_flaky["verified"] is True and claim_flaky["resolution"] == "confirmed_effect"
    changed = mod.parse_info_response(make_state(info=make_info(coins=999, minutes=999)))
    conflict = mod.evaluate_outcome("claim-hangup", claim_plan, before, changed, {"r": -1})
    assert conflict["resolution"] == "conflict" and any("非预期变化" in x for x in conflict["errors"])
    regressed = mod.parse_info_response(make_state(info=make_info(floors=[18, 0, 0, 0, 0])))
    ch_conflict = mod.evaluate_outcome("challenge", ch_plan, before, regressed, {"r": -7})
    assert ch_conflict["resolution"] == "conflict" and any("回退" in x for x in ch_conflict["errors"])


def test_main_help_member_live_and_verified_by_readback():
    mod = load_mod()
    fake = FakeClient(mod, make_state(info=make_info(hl=5)), [
        {"resp": {"r": 1, "uid": 123, "ti": 1}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "help-member", "--uid", "123", "--tower", "0",
            "--apply", "--user-said", "协助盟友", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["ok"] is True
    assert data["verifiedByReadback"] is True
    assert data["stateAfter"]["helpRemaining"] == 4
    assert data["iterations"][0]["helpRemainingBefore"] == 5
    assert data["iterations"][0]["helpRemainingAfter"] == 4
    assert len(fake.action_calls) == 1
    cmd, js = fake.action_calls[0]
    assert cmd == mod.CMD_HELP_MEMBER
    assert '"uid": 123' in js and '"ti": 1' in js and "getNewChangeSetId" not in js

    fake_claim = FakeClient(mod, make_state(), [{"resp": {"r": 1}}])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake_claim, [
            "--op", "claim-hangup", "--apply", "--user-said", "领取挂机",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["verified"] is True and data["verifiedByReadback"] is True


def test_main_help_list_assist_records_union_live():
    mod = load_mod()
    fake = FakeClient(mod, make_state(info=make_info(hc=5)), [
        {"resp": {"r": 1, "n": 4, "l": [
            {"uid": 1, "ti": 1, "f": 20, "t": 1, "ch": True, "nm": "甲"},
            {"uid": 2, "ti": 2, "f": 10, "t": 2, "ch": False, "nm": "乙"},
        ]}},
        {"resp": {"r": 1, "n": 4, "l": [
            {"uid": 3, "ti": 3, "f": 5, "t": 3, "ch": True, "nm": "丙"},
            {"uid": 4, "ti": 4, "f": 5, "t": 4, "ch": True, "nm": "丁"},
        ]}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "help-list", "--all-pages", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["ok"] is True
    assert data["summary"]["pages"] == 2 and data["summary"]["count"] == 4
    assert data["summary"]["total"] == 4
    assert data["summary"]["helpAvailableCount"] == 3
    assert [x[0] for x in fake.action_calls] == [mod.CMD_HELP_LIST, mod.CMD_HELP_LIST]
    assert "getNewChangeSetId" not in fake.action_calls[0][1]

    fake2 = FakeClient(mod, make_state(), [
        {"resp": {"r": 1, "n": 1, "l": [
            {"uid": 9, "ti": 1, "f": 19, "t": 5, "d": "in", "nm": "戊"},
        ]}},
        {"resp": {"r": 1, "l": [{"f": 20, "nm": "甲"}, {"f": 20, "nm": "乙"}]}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc1 = run_main_fake(mod, fake2, [
            "--op", "assist-records", "--out", out, "--wait-ms", "100",
        ])
        d1 = json.load(open(out, encoding="utf-8"))
        rc2 = run_main_fake(mod, fake2, [
            "--op", "union-progress", "--out", out, "--wait-ms", "100",
        ])
        d2 = json.load(open(out, encoding="utf-8"))
    assert rc1 == 0 and d1["summary"]["items"][0]["d"] == "in"
    assert rc2 == 0 and d2["summary"]["floorCounts"] == {"20": 2}
    assert fake2.action_calls[0][0] == mod.CMD_ASSIST_RECORDS
    assert fake2.action_calls[1][0] == mod.CMD_UNION_PROGRESS
    assert all("getNewChangeSetId" not in js for _, js in fake2.action_calls)


def test_main_quick_gain_readback_error_clears_stale_state_and_gate():
    mod = load_mod()
    state = make_state(info=make_info(coins=0, minutes=0, quick=2))
    fake = FakeClient(mod, state, [{"resp": {"r": 1}}, {"resp": {"r": 1}}],
                      fail_state_calls={3})
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "quick-gain", "--count", "2", "--apply", "--user-said", "快速领取",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert len(data["iterations"]) == 2
    assert data["stateAfter"] is None
    assert "state boom" in (data["readbackError"] or "")
    assert data["applied"] is True
    assert data["verifiedByReadback"] is False

    blocked_fake = FakeClient(mod, make_state(), [])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, blocked_fake, [
            "--op", "quick-gain", "--apply", "--user-said", "快速领取",
            "--out", out, "--wait-ms", "100",
        ])
        blocked = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and blocked["blocked"] is True and not blocked_fake.action_calls

    offline_fake = FakeClient(mod, make_state(), [])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, offline_fake, [
            "--op", "assist-records", "--offline", "--out", out,
        ])
    assert rc == 2 and offline_fake.state_calls == 0



def test_repeat_challenge_plan_outcome_and_live():
    mod = load_mod()
    info = make_info(floors=[60, 0, 0, 0, 0])
    info["bp"] = [12345, 0, 0, 0, 0]
    state = mod.parse_info_response(make_state(info=info))
    blocked = mod.build_plan("challenge", state, tower=0)
    assert blocked["allowed"] is False and "--repeat" in blocked["blockedReasons"][0]
    plan = mod.build_plan("challenge", state, tower=0, repeat=True)
    default_repeat = mod.build_plan("challenge", state, repeat=True)
    assert default_repeat["allowed"] is True and default_repeat["towerId"] == 0
    assert plan["allowed"] is True and plan["repeatChallenge"] is True
    assert plan["targetFloor"] == 60 and plan["floorBefore"] == 60
    assert plan["repeatPower"] == 12345 and plan["assisted"] is False
    assert plan["request"]["payload"] == {"use": False, "sweep": False, "ti": 1}
    early = mod.parse_info_response(make_state())
    assert mod.build_plan("challenge", early, repeat=True)["allowed"] is False
    assisted_info = make_info(floors=[60, 0, 0, 0, 0])
    assisted_info["bp"] = [12345, 0, 0, 0, 0]
    assisted_info["ba"] = [True, False, False, False, False]
    assisted = mod.parse_info_response(make_state(info=assisted_info))
    assert mod.build_plan("challenge", assisted, tower=0, repeat=True)["repeatPower"] is None

    full_info = make_info(floors=[80, 0, 0, 0, 0])
    full = mod.parse_info_response(make_state(info=full_info, server_now=ts_ms(2027, 2, 5)))
    normal_full = mod.build_plan("challenge", full, tower=0)
    assert normal_full["allowed"] is False and "已通关全部 80 层" in normal_full["blockedReasons"][0]
    repeat_full = mod.build_plan("challenge", full, tower=0, repeat=True)
    auto_full = mod.build_plan("challenge", full, repeat=True)
    assert repeat_full["allowed"] is True and repeat_full["targetFloor"] == 80
    assert auto_full["allowed"] is True and auto_full["towerId"] == 0
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mod._print_info(full)
    assert "可重复挑战" in buf.getvalue()

    win = mod.evaluate_outcome("challenge", plan, state, state, {"r": 1, "win": True})
    assert win["verified"] is True and win["resolution"] == "confirmed_effect"
    assert win["repeatChallenge"] is True and win["win"] is True
    assert win["verifiedByReadback"] is False and win["readbackLimited"] is True
    assert win["responseConfirmed"] is True and win["readbackConsistent"] is True
    lose = mod.evaluate_outcome("challenge", plan, state, state, {"r": 1, "win": False})
    assert lose["verified"] is True and lose["resolution"] == "confirmed_no_effect"
    assert lose["verifiedByReadback"] is False and lose["readbackLimited"] is True
    timeout = mod.evaluate_outcome("challenge", plan, state, state, {"__timeout": True})
    assert timeout["resolution"] == "uncertain"
    changed = mod.parse_info_response(make_state(info=make_info(floors=[59, 0, 0, 0, 0])))
    conflict = mod.evaluate_outcome("challenge", plan, state, changed, {"r": 1, "win": True})
    assert conflict["resolution"] == "conflict"

    fake = FakeClient(mod, make_state(info=info), [{"resp": {"r": 1, "win": True}}],
                      on_action=lambda cmd, js, resp, info: None)
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--repeat", "--tower", "0",
            "--apply", "--user-said", "重复挑战",
            "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["ok"] is True
    assert data["summary"]["repeatCount"] == 1 and data["summary"]["clearedCount"] == 0
    assert data["summary"]["repeatChallenge"] is True
    assert data["repeatedFloors"][0]["floor"] == 60
    assert data["verified"] is True and data["verifiedByReadback"] is False
    assert len(fake.action_calls) == 1 and fake.action_calls[0][0] == mod.CMD_FIGHT
    assert "getNewChangeSetId" in fake.action_calls[0][1]

    bad_rc = run_cli(["--op", "info", "--repeat", "--offline", "--state-file", "x", "--out", "/tmp/x.json"])
    assert bad_rc.returncode == 2 and "--repeat" in bad_rc.stderr



def test_main_repeat_loss_then_win_attempt_flags():
    mod = load_mod()
    info = make_info(floors=[60, 0, 0, 0, 0])
    info["bp"] = [12345, 0, 0, 0, 0]
    fake = FakeClient(
        mod, make_state(info=info),
        [{"resp": {"r": 1, "win": False}}, {"resp": {"r": 1, "win": True}}],
        on_action=lambda cmd, js, resp, info: None,
    )
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--repeat", "--tower", "0",
            "--apply", "--user-said", "重复挑战",
            "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["ok"] is True and data["verified"] is True
    assert data["verifiedByReadback"] is False
    assert data["attemptCount"] == 2 and data["repeatCount"] == 1
    assert [a["ok"] for a in data["attempts"]] == [False, True]
    assert [a["win"] for a in data["attempts"]] == [False, True]


def test_main_quick_gain_aggregate_verified_overridden():
    mod = load_mod()
    state = make_state(info=make_info(coins=0, minutes=0, quick=2))

    def on_action(cmd, js, resp, info):
        if resp.get("__timeout"):
            info["ql"] = max(0, int(info["ql"]) - 1)
            info["sc"] = 0
            info["mt"] = 0

    fake = FakeClient(mod, state, [
        {"resp": {"__timeout": True}},
        {"resp": {"r": 1}},
    ], fail_state_calls={3}, on_action=on_action)
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "quick-gain", "--count", "2", "--apply", "--user-said", "快速领取",
            "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 1
    assert data["writeAttempted"] == 2 and data["writeOk"] == 1
    assert data["ambiguousWrite"] == 1 and data["ambiguousConfirmedWrite"] == 1
    # 第 1 轮不确定写已回读确认，但第 2 轮回读失败，最终不能保留 verifiedByReadback=true。
    assert data["verifiedByReadback"] is False
    assert data["verified"] is False and data["readbackError"]


def test_fetch_paged_hc_mixing_and_truncation():
    mod = load_mod()
    state = mod.parse_info_response(make_state())

    class PagedStub:
        def __init__(self, responses):
            self.responses = list(responses)
            self.calls = 0

        def eval(self, js):
            resp = self.responses[self.calls]
            self.calls += 1
            return resp

    args = types.SimpleNamespace(page=0, all_pages=True, wait_ms=100)
    stub = PagedStub([
        {"r": 1, "n": 2, "hc": 5, "l": [
            {"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"},
        ]},
        {"r": 1, "n": 2, "l": [
            {"uid": 2, "ti": 1, "f": 20, "ch": True, "nm": "乙"},
        ]},
    ])
    mixed = mod._fetch_paged(stub, state, "help-list", args)
    assert mixed["count"] == 2 and mixed["pages"] == 2
    assert mixed["helpAvailableCount"] == 5 and mixed["truncated"] is False
    assert mixed["helpAvailableExplicit"] is True and mixed["complete"] is True
    assert mixed["incomplete"] is False and mixed["inconsistent"] is False
    assert mixed["pagesLimit"] == mod.MAX_PAGES == 101 and mixed["maxPage"] == 100

    class InfiniteStub:
        def __init__(self):
            self.calls = 0

        def eval(self, js):
            idx = self.calls
            self.calls += 1
            return {"r": 1, "n": 500, "l": [
                {"uid": idx + 1, "ti": 1, "f": 20, "ch": True, "nm": f"用户{idx}"},
            ]}

    infinite = InfiniteStub()
    truncated = mod._fetch_paged(infinite, state, "help-list", args)
    assert infinite.calls == 101 and truncated["pages"] == 101
    assert truncated["count"] == 101 and truncated["total"] == 500
    assert truncated["truncated"] is True and truncated["complete"] is False
    assert truncated["incomplete"] is False
    assert truncated["pagesLimit"] == 101 and truncated["maxPage"] == 100


def test_cli_rejects_irrelevant_options():
    cases = (
        (["--op", "info", "--uid", "1"], "--uid"),
        (["--op", "challenge", "--allow-overwrite-hangup"], "--allow-overwrite-hangup"),
        (["--op", "claim-hangup", "--use-system-training"], "--use-system-training"),
        (["--op", "info", "--tower", "0"], "--tower"),
        (["--op", "info", "--count", "2"], "--count"),
        (["--op", "info", "--page", "1"], "--page"),
        (["--op", "info", "--max-fail-attempts", "5"], "--max-fail-attempts"),
        (["--op", "info", "--challenge-interval-ms", "250"], "--challenge-interval-ms"),
        (["--op", "challenge", "--challenge-interval-ms", "-1"], "--challenge-interval-ms"),
        (["--op", "info", "--floor", "20"], "--floor"),
    )
    for argv, word in cases:
        r = run_cli(argv)
        assert r.returncode == 2 and word in r.stderr, (argv, r.returncode, r.stderr)



def test_challenge_readback_exact_and_repeat_conflict():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    plan = mod.build_plan("challenge", before)
    jump = mod.parse_info_response(make_state(info=make_info(floors=[21, 0, 0, 0, 0])))
    regressed = mod.parse_info_response(make_state(info=make_info(floors=[18, 0, 0, 0, 0])))
    for resp in ({"r": 1, "win": True, "br": {"win": 0}}, {"r": 1, "win": False}):
        out = mod.evaluate_outcome("challenge", plan, before, jump, resp)
        assert out["verified"] is False and out["resolution"] == "conflict"
        assert any("异常" in x for x in out["errors"])
    out = mod.evaluate_outcome("challenge", plan, before, regressed,
                               {"r": 1, "win": False})
    assert out["resolution"] == "conflict" and any("回退" in x for x in out["errors"])
    for resp in ({"r": -5, "$": "2-28"}, {"__timeout": True}, {"r": -7}):
        out = mod.evaluate_outcome("challenge", plan, before, jump, resp)
        assert out["verified"] is False and out["resolution"] == "conflict"
        assert any("异常" in x for x in out["errors"])
        out_reg = mod.evaluate_outcome("challenge", plan, before, regressed, resp)
        assert out_reg["resolution"] == "conflict"

    rinfo = make_info(floors=[60, 0, 0, 0, 0])
    rstate = mod.parse_info_response(make_state(info=rinfo))
    rplan = mod.build_plan("challenge", rstate, tower=0, repeat=True)
    rchanged = mod.parse_info_response(make_state(info=make_info(floors=[61, 0, 0, 0, 0])))
    for resp in ({"r": 1, "win": True}, {"r": -5, "$": "2-28"},
                 {"__timeout": True}, {"r": -7}):
        out = mod.evaluate_outcome("challenge", rplan, rstate, rchanged, resp)
        assert out["verified"] is False and out["resolution"] == "conflict", (resp, out)
        assert any("重复挑战" in x for x in out["errors"])


def test_main_challenge_loss_retry_sets_verified_by_readback():
    mod = load_mod()
    fake = FakeClient(mod, make_state(), [
        {"resp": {"r": 1, "br": {"win": 1}}},
        {"resp": {"r": 1, "br": {"win": 0}}},
    ])
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        rc = run_main_fake(mod, fake, [
            "--op", "challenge", "--apply", "--user-said", "完成这个活动",
            "--challenge-interval-ms", "0", "--out", out, "--wait-ms", "100",
        ])
        data = json.load(open(out, encoding="utf-8"))
    assert rc == 0 and data["ok"] is True and data["verified"] is True
    assert data["verifiedByReadback"] is True
    assert data["attemptCount"] == 2 and data["clearedCount"] == 1
    assert data["attempts"][0]["resolution"] == "confirmed_no_effect"
    assert data["attempts"][1]["resolution"] == "confirmed_effect"
    assert [a["ok"] for a in data["attempts"]] == [False, True]


def test_help_response_strict_fields_and_floor_option():
    mod = load_mod()
    before = mod.parse_info_response(make_state())
    rq_plan = mod.build_plan("request-help", before)
    after_rq = mod.parse_info_response(make_state(info=make_info(rl=2)))
    ok_rq = mod.evaluate_outcome(
        "request-help", rq_plan, before, after_rq,
        {"r": 1, "ti": 1, "uid": 123, "f": 20})
    assert ok_rq["verified"] is True and ok_rq["verifiedByReadback"] is True
    assert ok_rq["floor"] == 20 and ok_rq["ti"] == 1 and ok_rq["uid"] == 123
    for resp, word in (
        ({"r": 1, "ti": 1, "f": 19}, "不一致"),
        ({"r": 1, "ti": 1, "f": 99}, "非法"),
        ({"r": 1, "ti": 1.9, "f": 20}, "非法"),
        ({"r": 1, "ti": 1, "uid": 0, "f": 20}, "非法"),
    ):
        out = mod.evaluate_outcome("request-help", rq_plan, before, after_rq, resp)
        assert out["verified"] is False and out["resolution"] == "conflict", (resp, out)
        assert any(word in x for x in out["errors"]), (resp, out)

    hm_plan = mod.build_plan("help-member", before, tower=0, uid=123, help_floor=20)
    assert hm_plan["allowed"] is True and hm_plan["expectedFloor"] == 20
    assert mod.build_plan("help-member", before, tower=0, uid=123, help_floor=0)["allowed"] is False
    assert mod.build_plan("help-member", before, tower=0, uid=123, help_floor=81)["allowed"] is False
    closed_floor = mod.build_plan("help-member", before, tower=0, uid=123, help_floor=61)
    assert closed_floor["allowed"] is False and "尚未开放" in closed_floor["blockedReasons"][0]
    after_hm = mod.parse_info_response(make_state(info=make_info(hl=4)))
    ok_hm = mod.evaluate_outcome(
        "help-member", hm_plan, before, after_hm,
        {"r": 1, "uid": 123, "ti": 1, "f": 20})
    assert ok_hm["verified"] is True and ok_hm["verifiedByReadback"] is True
    for resp, word in (
        ({"r": 1, "uid": 123, "ti": 1, "f": 19}, "不一致"),
        ({"r": 1, "uid": 123, "ti": 1, "f": 99}, "非法"),
        ({"r": 1, "uid": 123.0, "ti": 1, "f": 20}, "非法"),
        ({"r": 1, "uid": 123, "ti": 1.0, "f": 20}, "非法"),
    ):
        out = mod.evaluate_outcome("help-member", hm_plan, before, after_hm, resp)
        assert out["verified"] is False and out["resolution"] == "conflict", (resp, out)
        assert any(word in x for x in out["errors"]), (resp, out)
    no_floor_plan = mod.build_plan("help-member", before, tower=0, uid=123)
    no_floor_bad = mod.evaluate_outcome(
        "help-member", no_floor_plan, before, after_hm,
        {"r": 1, "uid": 123, "ti": 1, "f": 99})
    assert no_floor_bad["resolution"] == "conflict"


def test_fetch_paged_missing_total_continues_until_empty():
    mod = load_mod()
    state = mod.parse_info_response(make_state())

    class Stub:
        def __init__(self, responses):
            self.responses = list(responses)
            self.calls = 0

        def eval(self, js):
            resp = self.responses[self.calls]
            self.calls += 1
            return resp

    args = types.SimpleNamespace(page=0, all_pages=True, wait_ms=100)
    stub = Stub([
        {"r": 1, "l": [{"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"}]},
        {"r": 1, "l": [{"uid": 2, "ti": 1, "f": 20, "ch": False, "nm": "乙"}]},
        {"r": 1, "l": []},
    ])
    summary = mod._fetch_paged(stub, state, "help-list", args)
    assert stub.calls == 3 and summary["pages"] == 3 and summary["count"] == 2
    assert summary["total"] == 2 and summary["totalKnown"] is False
    assert summary["truncated"] is False and summary["complete"] is True
    assert summary["helpAvailableExplicit"] is False

    stub2 = Stub([
        {"r": 1, "l": [{"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"}]},
        {"r": 1, "n": 3, "l": [
            {"uid": 2, "ti": 1, "f": 20, "ch": True, "nm": "乙"},
            {"uid": 3, "ti": 1, "f": 20, "ch": True, "nm": "丙"},
        ]},
    ])
    mixed = mod._fetch_paged(stub2, state, "help-list", args)
    assert stub2.calls == 2 and mixed["count"] == 3 and mixed["total"] == 3
    assert mixed["totalKnown"] is True and mixed["complete"] is True


def test_fetch_paged_inconsistent_incomplete_and_help_fallback_label():
    mod = load_mod()
    state = mod.parse_info_response(make_state())

    for fn, resp in (
        (mod.parse_help_list_response, {"r": 1, "n": 0, "l": [
            {"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"}]}),
        (mod.parse_assist_records_response, {"r": 1, "n": 0, "l": [
            {"uid": 1, "ti": 1, "f": 20, "d": "out", "nm": "甲"}]}),
    ):
        try:
            fn(resp)
        except RuntimeError as exc:
            assert "小于当前页条目数" in str(exc)
        else:
            raise AssertionError("n 小于当前页条目数应报错")

    class Stub:
        def __init__(self, responses):
            self.responses = list(responses)
            self.calls = 0

        def eval(self, js):
            resp = self.responses[self.calls]
            self.calls += 1
            return resp

    args = types.SimpleNamespace(page=0, all_pages=True, wait_ms=100)
    early = mod._fetch_paged(Stub([
        {"r": 1, "n": 3, "l": [{"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"}]},
        {"r": 1, "l": []},
    ]), state, "help-list", args)
    assert early["count"] == 1 and early["total"] == 3
    assert early["incomplete"] is True and early["complete"] is False
    assert early["truncated"] is False and early["inconsistent"] is False
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mod._print_help_list(early)
    out = buf.getvalue()
    assert "可协助条数 1（回包缺 hc" in out
    assert "本周可协助次数" not in out
    assert "分页提前结束" in out

    inconsistent = mod._fetch_paged(Stub([
        {"r": 1, "n": 2, "l": [{"uid": 1, "ti": 1, "f": 20, "ch": True, "nm": "甲"}]},
        {"r": 1, "n": 5, "l": [{"uid": 2, "ti": 1, "f": 20, "ch": True, "nm": "乙"}]},
        {"r": 1, "n": 5, "l": []},
    ]), state, "assist-records", args)
    assert inconsistent["inconsistent"] is True and inconsistent["complete"] is False
    assert inconsistent["count"] == 2 and inconsistent["total"] == 5
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mod._print_assist_records(inconsistent)
    out = buf.getvalue()
    assert "显式总数 n 前后不一致" in out and "分页提前结束" in out


def test_print_info_unknown_league_and_floor_distribution():
    mod = load_mod()
    unknown = mod.parse_info_response(make_state(league_id=None))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mod._print_info(unknown)
    assert "联盟状态未知" in buf.getvalue()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        mod._print_union_progress(
            {"count": 2, "members": [{"name": "甲", "floor": 20}],
             "floorCounts": {"20": 2, "18": 1}},
            {"towerName": "秩序之塔"},
        )
    assert "楼层分布：20层 2人、18层 1人" in buf.getvalue()


def test_cli_option_value_ranges():
    cases = (
        (["--op", "info", "--wait-ms", "0"], "--wait-ms"),
        (["--op", "challenge", "--tower", "9"], "--tower"),
        (["--op", "challenge", "--tower", "-1"], "--tower"),
        (["--op", "help-member", "--uid", "0"], "--uid"),
        (["--op", "help-list", "--page", "101"], "--page"),
        (["--op", "help-member", "--uid", "1", "--tower", "0", "--floor", "0"], "--floor"),
        (["--op", "help-member", "--uid", "1", "--tower", "0", "--floor", "81"], "--floor"),
    )
    for argv, word in cases:
        r = run_cli(argv)
        assert r.returncode == 2 and word in r.stderr, (argv, r.returncode, r.stderr)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in tests:
        fn()
    print(f"aoqi-seasonpves4 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
