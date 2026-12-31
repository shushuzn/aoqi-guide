#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-longtingxunli.py 离线回归：状态解析、操作计划门禁、协议载荷、回读判定与 CLI。"""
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
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-longtingxunli.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_longtingxunli_test_mod", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_cli(args):
    return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True, timeout=30)


def make_info(*, total=0, ps=None, teams=None, energy=400, cd=0, lv=1):
    ps = list(ps if ps is not None else [False] * 13)
    return {
        "r": 1,
        "lv": lv,
        "score": {"s": 0, "ks": 0, "hs": 0, "ws": 0, "ts": total},
        "progress": {"ps": ps},
        "energy": {"rt": 0, "e": energy},
        "teams": {"cd": cd, "tl": list(teams or []), "rl": []},
    }


def make_team(code=123456, m=13, damage=0, *, user_id=1001, leader=True, fight_times=0):
    return {
        "id": code,
        "m": m,
        "s": 1,
        "mft": fight_times,
        "bd": [damage],
        "isp": False,
        "tm": [{"ui": user_id, "nn": "测试账号", "d": damage, "isl": leader}],
    }


def make_state(*, info=None, tickets=None, formation=True, user_id=1001, server_now=1000000):
    data = {
        "info": info if info is not None else make_info(),
        "items": tickets if tickets is not None else {"3305": 4, "3306": 1},
        "formation": {
            "allLingChu": bool(formation),
            "pets": [{"raceId": 6506, "name": "[灵初]坚毅磐心·炼金", "isLingChu": bool(formation)}],
        },
        "userId": user_id,
        "serverNow": server_now,
    }
    return data


def test_parse_info_and_rewards():
    mod = load_mod()
    state = mod.parse_info_response(make_info(
        total=20500, ps=[True, False, True, False, False] + [False] * 8,
        teams=[make_team(123, 13, 100000000)], energy=388,
    ))
    assert state["open"] is True and state["totalScore"] == 20500
    assert state["energy"] == 388 and state["seasonLevel"] == 1
    assert state["ownTeams"][0]["code"] == "123"
    assert state["ownTeams"][0]["planIndex"] == 13
    assert state["ownTeams"][0]["planName"] == "玻丽娅"
    assert state["ownTeams"][0]["maxHp"] == 500000000
    assert state["ownTeams"][0]["damage"] == 100000000
    assert state["ownTeams"][0]["remainHp"] == 400000000
    assert state["ownTeams"][0]["costEnergy"] == 12
    assert state["ownTeams"][0]["meIsLeader"] is True
    rewards = {r["serverId"]: r for r in state["scoreRewards"]}
    assert rewards[1]["claimed"] is True and rewards[2]["claimed"] is False
    assert rewards[2]["eligible"] is True and rewards[3]["claimed"] is True
    assert rewards[4]["eligible"] is True and rewards[5]["eligible"] is True
    assert state["claimableScoreCount"] == 3
    assert state["claimableMaterialAmount"] == 500 + 1250 + 2500
    try:
        mod.parse_info_response({"r": 0})
    except RuntimeError:
        pass
    else:
        raise AssertionError("r=0 应报错")


def test_plan_rules_and_payloads():
    mod = load_mod()
    state = mod.parse_info_response(make_state(
        info=make_info(total=20500, ps=[True, False, True, False, False] + [False] * 8, teams=[make_team(777, 13, 100000000)], energy=388, cd=900000),
        server_now=1000000,
    ))
    info = mod.build_plan("info", state)
    assert info["allowed"] is True and info["kind"] == "info"

    blocked_existing = mod.build_plan("create-team", state, ticket_id=3305)
    assert blocked_existing["allowed"] is False and "已有未结束的队伍" in blocked_existing["blockedReasons"][0]

    empty = mod.parse_info_response(make_state(info=make_info(energy=400)))
    create = mod.build_plan("create-team", empty, ticket_id=3305)
    assert create["allowed"] is True and create["request"]["cmd"] == "1008_20261231_ltxl_1_1"
    assert create["request"]["payload"] == {"tid": 1}
    no_ticket = mod.parse_info_response(make_state(info=make_info(), tickets={"3305": 0, "3306": 1}))
    assert mod.build_plan("create-team", no_ticket, ticket_id=3305)["allowed"] is False
    bad_ticket = mod.build_plan("create-team", empty, ticket_id=9999)
    assert bad_ticket["allowed"] is False
    advanced = mod.build_plan("create-team", no_ticket, ticket_id=3306)
    assert advanced["allowed"] is True and advanced["request"]["payload"] == {"tid": 2}

    fight = mod.build_plan("fight", state)
    assert fight["allowed"] is True and fight["teamId"] == "777"
    assert fight["request"]["cmd"] == "1008_20261231_ltxl_1_8"
    assert fight["request"]["payload"] == {"id": 777, "use": False}
    fight_sys = mod.build_plan("fight", state, use_system_training=True)
    assert fight_sys["request"]["payload"] == {"id": 777, "use": True}

    low_energy = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(777, 13, 0)], energy=11), server_now=1000000))
    low_fight = mod.build_plan("fight", low_energy)
    assert low_fight["allowed"] is False and "体力不足" in low_fight["blockedReasons"][0]

    cd_state = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(777, 13, 0)], energy=400, cd=995000), server_now=1000000))
    cd_fight = mod.build_plan("fight", cd_state)
    assert cd_fight["allowed"] is False and "冷却" in cd_fight["blockedReasons"][0]

    not_lingchu = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(777, 13, 0)]), formation=False))
    blocked_form = mod.build_plan("fight", not_lingchu)
    assert blocked_form["allowed"] is False and "灵初" in blocked_form["blockedReasons"][0]

    no_team = mod.parse_info_response(make_state(info=make_info()))
    assert mod.build_plan("fight", no_team)["allowed"] is False

    claim = mod.build_plan("claim-score", state, index="5")
    assert claim["allowed"] is True and claim["request"]["cmd"] == "1008_20261231_ltxl_0_6"
    assert claim["request"]["payload"] == {"index": 5}
    claim_all = mod.build_plan("claim-score", state, index="all")
    assert claim_all["allowed"] is True
    assert [r["serverId"] for r in claim_all["rewards"]] == [2, 4, 5]
    assert mod.build_plan("claim-score", state, index="1")["allowed"] is False
    assert mod.build_plan("claim-score", state, index="6")["allowed"] is False
    assert mod.build_plan("claim-score", state, index="99")["allowed"] is False

    public = mod.build_plan("public-team", state)
    assert public["allowed"] is True and public["request"]["cmd"] == "1008_20261231_ltxl_1_3"
    assert public["request"]["payload"] == {"id": 777}
    public_again = mod.parse_info_response(make_state(
        info=make_info(teams=[dict(make_team(777, 13, 0), isp=True)])))
    assert mod.build_plan("public-team", public_again)["allowed"] is False
    rnd = mod.build_plan("random-join", state)
    assert rnd["allowed"] is True and rnd["request"]["cmd"] == "1008_20261231_ltxl_1_6"
    assert rnd["request"]["payload"] == {"s": -1} and rnd["request"]["event"] == "1008_20261231_ltxl_1_9"
    joined_state = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(777, 13, 0), make_team(888, 11, 0, leader=False)])))
    assert mod.build_plan("random-join", joined_state)["allowed"] is False

    dismiss = mod.build_plan("dismiss-team", state)
    assert dismiss["allowed"] is True and dismiss["request"]["payload"] == {"id": 777}
    non_leader = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(777, 13, 0, leader=False)])))
    assert mod.build_plan("dismiss-team", non_leader)["allowed"] is False
    assert mod.build_plan("exit-team", non_leader)["allowed"] is True
    assert mod.build_plan("exit-team", non_leader)["request"]["payload"] == {"id": 777}
    assert mod.build_plan("exit-team", state)["allowed"] is False


def test_action_js_and_protocol_constants():
    mod = load_mod()
    js = mod.build_action_js(mod.CMD_CREATE_TEAM, {"tid": 3305}, 5000)
    assert "1008_20261231_ltxl_1_1" in js and "sendXtMessage" in js and '"tid": 3305' in js
    assert "getNewChangeSetId" in js and "payload.ci" in js
    claim_js = mod.build_action_js(mod.CMD_CLAIM_SCORE, {"index": 1}, 5000)
    assert "getNewChangeSetId" in claim_js and "payload.ci" in claim_js
    st = mod.build_state_js(5000)
    assert "1008_20261231_ltxl_0_0" in st and "FormationService" in st and "isLingChu" in st
    fj = mod.build_fight_js(777, True, 5000)
    assert "1008_20261231_ltxl_1_8" in fj and "1008_20261231_ltxl_1_10" in fj
    assert "const teamId = 777" in fj and "use: true" in fj
    assert "getNewChangeSetId" in fj and "payload.ci" in fj
    rj = mod.build_random_join_js(-1, 5000)
    assert "1008_20261231_ltxl_1_6" in rj and "1008_20261231_ltxl_1_9" in rj and "s: -1" in rj
    assert "getNewChangeSetId" in rj and "payload.ci" in rj
    aj = mod.build_assist_js(2, True, 5000)
    assert aj.count("getNewChangeSetId") >= 2 and aj.count("payload.ci") == 2
    assert mod.build_state_js(0) == mod.build_state_js(1)
    assert mod.build_action_js(mod.CMD_CREATE_TEAM, {"tid": 3305}, 0) == mod.build_action_js(mod.CMD_CREATE_TEAM, {"tid": 3305}, 1)
    assert mod.build_fight_js(777, True, 0) == mod.build_fight_js(777, True, 1)
    assert mod.build_assist_js(2, True, 0) == mod.build_assist_js(2, True, 1)
    assert mod.main(["--wait-ms", "0"]) == 2
    assert mod.BOSS_PLANS[13]["maxHp"] == 500000000 and mod.BOSS_PLANS[13]["costEnergy"] == 12
    assert mod.BOSS_PLANS[1]["leaderScore"] == 5000
    assert mod.SCORE_REWARDS[4]["threshold"] == 20000 and mod.SCORE_REWARDS[4]["amount"] == 2500


def test_outcome_verification():
    mod = load_mod()
    before_raw = make_info(teams=[make_team(777, 13, 100000000)], energy=400)
    before = mod.parse_info_response(before_raw)
    plan_fight = mod.build_plan("fight", before)

    # 非击杀：队伍伤害增加、体力扣减、积分不变
    after_hit = mod.parse_info_response(make_info(
        teams=[make_team(777, 13, 150000000, fight_times=1)], energy=388))
    out = mod.evaluate_outcome("fight", plan_fight, before, after_hit,
                               {"ack": {"r": 1}, "result": {"id": 777, "br": {"x": 1}, "isw": False}})
    assert out["verified"] is True and out["isKill"] is False and out["errors"] == []
    assert out["verifiedByReadback"] is True

    # 击杀：队伍消失、总积分增加
    after_kill = mod.parse_info_response(make_info(total=1500, teams=[], energy=388))
    out_kill = mod.evaluate_outcome("fight", plan_fight, before, after_kill,
                                    {"ack": {"r": 1}, "result": {
                                        "id": 777, "br": {"x": 1}, "isw": True,
                                        "score": {"ts": 1500}, "energy": {"e": 388}}})
    assert out_kill["verified"] is True and out_kill["isKill"] is True
    assert out_kill["verifiedByReadback"] is True
    assert out_kill["scoreBefore"] == 0 and out_kill["scoreAfter"] == 1500
    # 击杀返还 bonusEnergy，体力可高于战前（不应误报“体力增加”）
    kill_energy_before = mod.parse_info_response(make_info(teams=[make_team(777, 11, 100000000)], energy=116))
    kill_plan = mod.build_plan("fight", kill_energy_before)
    kill_energy_after = mod.parse_info_response(make_info(total=3500, teams=[], energy=119))
    out_kill_energy = mod.evaluate_outcome(
        "fight", kill_plan, kill_energy_before, kill_energy_after,
        {"ack": {"r": 1}, "result": {"id": 777, "br": {"x": 1}, "isw": True,
                                     "score": {"ts": 3500}, "energy": {"e": 119}}})
    assert out_kill_energy["verified"] is True and out_kill_energy["errors"] == []
    too_much_energy = mod.parse_info_response(make_info(total=3500, teams=[], energy=120))
    out_bad_energy = mod.evaluate_outcome(
        "fight", kill_plan, kill_energy_before, too_much_energy,
        {"ack": {"r": 1}, "result": {"id": 777, "br": {"x": 1}, "isw": True,
                                     "score": {"ts": 3500}, "energy": {"e": 120}}})
    assert out_bad_energy["verified"] is False and any("体力异常" in x for x in out_bad_energy["errors"])

    out_bad = mod.evaluate_outcome("fight", plan_fight, before, before,
                                   {"ack": {"r": 1}, "result": {"id": 777, "br": {"x": 1}, "isw": False}})
    assert out_bad["verified"] is False and any("伤害未增加" in x for x in out_bad["errors"])
    out_no_result = mod.evaluate_outcome("fight", plan_fight, before, before,
                                         {"ack": {"r": 1}, "result": None})
    assert out_no_result["verified"] is False and any("缺少 1_10" in x for x in out_no_result["errors"])
    out_timeout = mod.evaluate_outcome("fight", plan_fight, before, before,
                                       {"ack": None, "result": None, "__timeout": True})
    assert out_timeout["verified"] is False and any("禁止自动重试" in x for x in out_timeout["errors"])

    # 创建队伍：新队伍出现 + 门票减少
    empty = mod.parse_info_response(make_state(info=make_info()))
    plan_create = mod.build_plan("create-team", empty, ticket_id=3305)
    after_create = mod.parse_info_response(make_state(
        info=make_info(teams=[make_team(888, 13, 0)]), tickets={"3305": 3, "3306": 1}))
    out_c = mod.evaluate_outcome("create-team", plan_create, empty, after_create,
                                 {"ack": {"r": 1, "team": make_team(888, 13, 0)}})
    assert out_c["verified"] is True and out_c["teamId"] == "888"
    assert out_c["verifiedByReadback"] is True
    out_c_missing = mod.evaluate_outcome("create-team", plan_create, empty, empty,
                                         {"ack": {"r": 1, "team": make_team(888, 13, 0)}})
    assert out_c_missing["verified"] is False

    # 积分奖励：回读 ps 标记为已领
    before_claim = mod.parse_info_response(make_state(info=make_info(total=20500)))
    plan_claim = mod.build_plan("claim-score", before_claim, index="5")
    after_claim = mod.parse_info_response(make_state(
        info=make_info(total=20500, ps=[False, False, False, False, True] + [False] * 8)))
    out_claim = mod.evaluate_outcome("claim-score", plan_claim, before_claim, after_claim, {"r": 1})
    assert out_claim["verified"] is True and out_claim["verifiedByReadback"] is True
    out_claim_fail = mod.evaluate_outcome("claim-score", plan_claim, before_claim, before_claim, {"r": 1})
    assert out_claim_fail["verified"] is False

    # 公开队伍：回读 isp=true
    before_public = mod.parse_info_response(make_state(info=make_info(teams=[make_team(777, 13, 0)])))
    plan_public = mod.build_plan("public-team", before_public)
    after_public = mod.parse_info_response(make_state(
        info=make_info(teams=[dict(make_team(777, 13, 0), isp=True)])))
    out_pub = mod.evaluate_outcome("public-team", plan_public, before_public, after_public, {"r": 1})
    assert out_pub["verified"] is True and out_pub["verifiedByReadback"] is True
    out_pub_bad = mod.evaluate_outcome("public-team", plan_public, before_public, before_public, {"r": 1})
    assert out_pub_bad["verified"] is False

    # 随机匹配：回读出现非队长队伍
    empty_join = mod.parse_info_response(make_state(info=make_info()))
    plan_join = mod.build_plan("random-join", empty_join)
    joined_team = make_team(999, 11, 0, user_id=2002, leader=True)
    joined_team["tm"][0]["ui"] = 2002
    after_join = mod.parse_info_response(make_state(
        info=make_info(teams=[joined_team]), user_id=1001))
    out_join = mod.evaluate_outcome("random-join", plan_join, empty_join, after_join,
                                    {"ack": {"r": 1}, "result": {"team": joined_team}})
    assert out_join["verified"] is True and out_join["verifiedByReadback"] is True
    assert out_join["teamId"] == "999"
    out_join_missing = mod.evaluate_outcome("random-join", plan_join, empty_join, empty_join,
                                            {"ack": {"r": 1}, "result": {"team": joined_team}})
    assert out_join_missing["verified"] is False

    # 解散队伍：回读队伍消失
    plan_dismiss = mod.build_plan("dismiss-team", before)
    after_dismiss = mod.parse_info_response(make_info(teams=[], energy=400))
    out_d = mod.evaluate_outcome("dismiss-team", plan_dismiss, before, after_dismiss, {"r": 1})
    assert out_d["verified"] is True
    out_d_bad = mod.evaluate_outcome("dismiss-team", plan_dismiss, before, before, {"r": 1})
    assert out_d_bad["verified"] is False


def test_assist_plan_and_outcome():
    mod = load_mod()
    before = mod.parse_info_response(make_state(info=make_info(energy=372)))
    plan = mod.build_plan("assist", before)
    assert plan["allowed"] is True and plan["request"]["cmd"] == "1008_20261231_ltxl_1_6"
    assert plan["request"]["then"] == "1008_20261231_ltxl_1_8"
    js = mod.build_assist_js(2, True, 5000)
    assert "1008_20261231_ltxl_1_6" in js and "1008_20261231_ltxl_1_9" in js
    assert "1008_20261231_ltxl_1_8" in js and "1008_20261231_ltxl_1_10" in js

    team = {"id": "888", "m": 2, "s": 3, "bd": [1000], "tm": [{"ui": 1001, "nn": "测试账号", "isl": True, "d": 1000}]}
    resp = {
        "joinAck": {"r": 1},
        "team": team,
        "fights": [{
            "ack": {"r": 1},
            "result": {"id": "888", "isw": False, "isbe": False, "hasBr": True,
                       "bd": [2000], "tm": [{"ui": 1001, "d": 1000}], "score": None, "energy": None},
        }],
    }
    after = mod.parse_info_response(make_state(info=make_info(energy=352)))
    out = mod.evaluate_outcome("assist", plan, before, after, resp)
    assert out["verified"] is True and out["isKill"] is False
    assert out["assist"]["damageBefore"] == 1000 and out["assist"]["damageAfter"] == 2000
    assert out["assist"]["myDamage"] == 1000 and out["assist"]["fightCount"] == 1

    kill_resp = {
        "joinAck": {"r": 1},
        "team": team,
        "fights": [{
            "ack": {"r": 1},
            "result": {"id": "888", "isw": True, "isbe": False, "hasBr": True,
                       "bd": [2000], "tm": [{"ui": 1001, "d": 1000}], "score": {"ts": 1900}, "energy": {"e": 350}},
        }],
    }
    after_kill = mod.parse_info_response(make_state(info=make_info(total=1900, energy=350)))
    out_kill = mod.evaluate_outcome("assist", plan, before, after_kill, kill_resp)
    assert out_kill["verified"] is True and out_kill["isKill"] is True

    bad = {"joinAck": {"r": 1}, "team": team, "fights": [{"ack": {"r": 1}, "result": {"id": "888", "isbe": True}}]}
    assert mod.evaluate_outcome("assist", plan, before, after, bad)["verified"] is not True


def test_cli_readonly_and_gates():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, "state.json")
        out_path = os.path.join(td, "out.json")
        state = make_state(info=make_info(
            total=20500, ps=[False] * 13, teams=[make_team(777, 13, 100000000)], energy=388))
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)

        r = run_cli(["--op", "info", "--offline", "--state-file", state_path, "--out", out_path])
        assert r.returncode == 0, (r.stdout, r.stderr)
        data = json.load(open(out_path, encoding="utf-8"))
        assert data["ok"] is True and data["readOnly"] is True and data["writeAttempted"] == 0
        assert data["stateBefore"]["totalScore"] == 20500
        assert data["stateBefore"]["ownTeams"][0]["planName"] == "玻丽娅"

        r_info_apply = run_cli(["--op", "info", "--apply", "--offline",
                                "--state-file", state_path, "--out", out_path])
        assert r_info_apply.returncode == 0
        assert json.load(open(out_path, encoding="utf-8"))["writeAttempted"] == 0
        assert "忽略" in r_info_apply.stderr

        r_fight = run_cli(["--op", "fight", "--offline", "--state-file", state_path, "--out", out_path])
        assert r_fight.returncode == 0, (r_fight.stdout, r_fight.stderr)
        d_fight = json.load(open(out_path, encoding="utf-8"))
        assert d_fight["plan"]["allowed"] is True and d_fight["applied"] is False
        assert d_fight["plan"]["request"]["payload"] == {"id": 777, "use": False}

        r_apply = run_cli(["--op", "fight", "--apply", "--user-said", "继续",
                           "--offline", "--state-file", state_path, "--out", out_path])
        assert r_apply.returncode == 2

        r_create = run_cli(["--op", "create-team", "--offline",
                            "--state-file", state_path, "--out", out_path])
        assert r_create.returncode == 0
        d_create = json.load(open(out_path, encoding="utf-8"))
        assert d_create["blocked"] is True and d_create["plan"]["allowed"] is False

        r_claim = run_cli(["--op", "claim-score", "--index", "5", "--offline",
                           "--state-file", state_path, "--out", out_path])
        assert r_claim.returncode == 0
        d_claim = json.load(open(out_path, encoding="utf-8"))
        assert d_claim["plan"]["allowed"] is True
        assert d_claim["plan"]["request"]["payload"] == {"index": 5}



def test_unknown_formation_not_treated_as_non_lingchu():
    mod = load_mod()
    unknown = make_state(info=make_info(teams=[make_team(777, 13, 0)]))
    unknown["formation"] = {
        "allLingChu": None,
        "pets": [{"raceId": 6506, "name": "未知", "isLingChu": None}],
    }
    state = mod.parse_info_response(unknown)
    assert state["formation"]["allLingChu"] is None
    plan = mod.build_plan("fight", state)
    assert plan["allowed"] is False
    assert "时代无法确认" in plan["blockedReasons"][0]
    assert "非灵初" not in plan["blockedReasons"][0]
    assert "allKnown" in mod.build_state_js(5000)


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
    state = make_state(info=make_info(
        teams=[make_team(777, 13, 0)], energy=388), tickets={"3305": 4, "3306": 1})
    fake = FakeClient(mod, state, {"r": 1}, fail_state_calls={2})
    orig = mod.load_api_module
    mod.load_api_module = lambda: types.SimpleNamespace(AQLibClient=lambda *a, **k: fake)
    try:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "out.json")
            rc = mod.main([
                "--op", "public-team", "--apply", "--user-said", "公开队伍",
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
    print(f"aoqi-longtingxunli 测试通过（{len(tests)} 项）")


if __name__ == "__main__":
    main()
