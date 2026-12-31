#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-relation.py 羁绊接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-relation.py")
    spec = importlib.util.spec_from_file_location("aoqi_relation_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sample_team() -> dict:
    return {
        "id": 70,
        "name": "[灵初]伟大航路团队",
        "curPoints": 0,
        "maxPoints": 100,
        "curPhase": -1,
        "phases": [
            {"index": i, "phaseNo": i + 1, "name": f"阶段{i + 1}", "points": [18, 30, 36, 46, 56, 70, 82, 100][i],
             "claimed": False, "hasReward": i >= 3}
            for i in range(8)
        ],
        "members": [
            {
                "viewRaceId": 6575, "pointId": 441, "raceIds": [6575],
                "name": "[灵初]谋定千算·诸葛亮", "isActivated": False,
                "verifiedZdl": 0, "reqVerifyZdl": 26000, "isVerifiedZdl": False,
                "activatePoints": 6, "verifyZdlPoints": 4, "curPoints": 0, "maxPoints": 10,
                "pet": {"id": 246, "raceId": 6575, "name": "诸葛亮", "level": 120, "power": 14580},
                "packPetId": 246, "packPower": 14580,
            },
            {
                "viewRaceId": 6547, "pointId": 438, "raceIds": [6547],
                "name": "[灵初]千金铸运·金玉", "isActivated": False,
                "verifiedZdl": 0, "reqVerifyZdl": 26800, "isVerifiedZdl": False,
                "activatePoints": 6, "verifyZdlPoints": 4, "curPoints": 0, "maxPoints": 10,
                "pet": None, "packPetId": 0, "packPower": 0,
            },
        ],
    }


def test_constants_and_commands():
    mod = load_mod()
    assert mod.CMD_GET_INFO == "2_43_1"
    assert mod.CMD_ACTIVATE == "2_43_2"
    assert mod.CMD_VERIFY_ZDL == "2_43_3"
    assert mod.CMD_CLAIM_PHASE == "2_43_4"
    assert mod.COMMANDS == {
        "info": "2_43_1", "activate": "2_43_2",
        "verify-zdl": "2_43_3", "claim-phase": "2_43_4",
    }


def test_response_classification_uses_shared_rules():
    mod = load_mod()
    assert mod.response_ok({"r": 1}) is True
    assert mod.response_ok({}) is False
    assert mod.response_ok({"r": 1, "$": 2}) is False
    assert mod.response_ok({"__timeout": True}) is False
    assert "$=2" in mod.response_error({"r": 1, "$": 2})
    assert mod.response_error({"r": -3}) == "r=-3"
    assert mod.response_error({"__timeout": True}) == "timeout"
    assert mod.response_error({}) == "missing r"
    print("  ok  羁绊写响应统一拒绝 $/缺失 r 并保留错误文案")


def test_build_js_contains_commands_and_payloads():
    mod = load_mod()
    state_js = mod.build_state_js(70, 3000, [6575, 6547])
    assert "2_43_1" in state_js and "const teamId = 70" in state_js
    assert "6575" in state_js and "6547" in state_js
    assert "getPetRelationTeams" in state_js and "updateData" in state_js
    act_js = mod.build_command_js("2_43_2", {"pids": [246]}, 3000)
    assert "2_43_2" in act_js and "[246]" in act_js
    ver_js = mod.build_command_js("2_43_3", {"pids": [246, 247]}, 3000)
    assert "2_43_3" in ver_js and "246" in ver_js and "247" in ver_js
    claim_js = mod.build_command_js("2_43_4", {"ti": 70, "index": 3}, 3000)
    assert "2_43_4" in claim_js and '"ti": 70' in claim_js
    assert mod.build_state_js(70, 0, [6575, 6547]) == mod.build_state_js(70, 1, [6575, 6547])
    assert mod.build_command_js("2_43_2", {"pids": [246]}, 0) == mod.build_command_js("2_43_2", {"pids": [246]}, 1)
    assert mod.main(["--wait-ms", "0"]) == 2


def test_normalize_state_and_summary():
    mod = load_mod()
    raw = {
        "ok": True, "packCount": 2, "extraRaceCount": 1,
        "teams": [{
            "id": 70, "name": "[灵初]伟大航路团队", "curPoints": 0, "maxPoints": 100, "curPhase": -1,
            "phases": [{"index": 0, "phaseNo": 1, "name": "熟悉", "points": 18, "claimed": False, "hasReward": False}],
            "members": [{
                "viewRaceId": 6575, "pointId": 441, "raceIds": [6575], "name": "诸葛亮",
                "isActivated": False, "verifiedZdl": 0, "reqVerifyZdl": 26000,
                "activatePoints": 6, "verifyZdlPoints": 4,
                "pet": {"id": 246, "raceId": 6575, "name": "诸葛亮", "level": 120, "power": 14580},
            }],
        }],
    }
    st = mod.normalize_state(raw)
    t = mod.get_team(st, 70)
    assert t["curPoints"] == 0
    m = t["members"][0]
    assert m["isActivated"] is False and m["isVerifiedZdl"] is False
    assert m["packPetId"] == 246 and m["packPower"] == 14580
    text = mod.summarize_state(st, [70])
    assert "伟大航路团队" in text and "诸葛亮" in text and "需 18 点" in text


def test_plan_activate_auto_and_explicit():
    mod = load_mod()
    team = sample_team()
    auto = mod.plan_activate(team, None)
    assert auto["pids"] == [246] and auto["expectedDelta"] == 6
    assert auto["items"][0]["pointId"] == 441
    explicit = mod.plan_activate(team, [246, 999])
    assert explicit["pids"] == [246]
    assert any(x.get("reason") == "pet-not-in-team-pack" for x in explicit["blocked"])
    team["members"][0]["isActivated"] = True
    auto2 = mod.plan_activate(team, None)
    assert auto2["items"] == []
    assert any(x.get("reason") == "already-activated" for x in auto2["blocked"])


def test_plan_verify_requires_activated_and_power():
    mod = load_mod()
    team = sample_team()
    # 未激活且战力不足时拒绝
    p0 = mod.plan_verify_zdl(team, None)
    assert p0["items"] == []
    reasons = {x.get("reason") for x in p0["blocked"]}
    assert "not-activated" in reasons
    # 激活但战力不足仍拒绝
    team["members"][0]["isActivated"] = True
    p1 = mod.plan_verify_zdl(team, [246])
    assert p1["items"] == []
    assert p1["blocked"][0]["reason"] == "power-below-requirement"
    # 达到门槛后允许
    team["members"][0]["packPower"] = 26000
    p2 = mod.plan_verify_zdl(team, [246])
    assert p2["pids"] == [246] and p2["expectedDelta"] == 4
    # 已验证过则跳过
    team["members"][0]["verifiedZdl"] = 26000
    team["members"][0]["isVerifiedZdl"] = True
    p3 = mod.plan_verify_zdl(team, [246])
    assert p3["items"] == [] and p3["blocked"][0]["reason"] == "already-verified"


def test_plan_claim_phase_guards():
    mod = load_mod()
    team = sample_team()
    # 点数不够，拒绝
    try:
        mod.plan_claim_phase(team, 1)
        raise AssertionError("expected failure")
    except mod.RelationError as e:
        assert "未达到阶段" in str(e)
    team["curPoints"] = 46
    # 阶段 1 无奖励，拒绝
    try:
        mod.plan_claim_phase(team, 1)
        raise AssertionError("expected failure")
    except mod.RelationError as e:
        assert "没有可领取奖励" in str(e)
    # 阶段 4 有奖励、已达成，可领取
    plan = mod.plan_claim_phase(team, 4)
    assert plan["payload"] == {"ti": 70, "index": 3}
    team["phases"][3]["claimed"] = True
    try:
        mod.plan_claim_phase(team, 4)
        raise AssertionError("expected failure")
    except mod.RelationError as e:
        assert "已领取" in str(e)


def test_verify_after_activate_and_verify_zdl():
    mod = load_mod()
    before = sample_team()
    plan = mod.plan_activate(before, None)
    after = json.loads(json.dumps(before))
    after["curPoints"] = 6
    after["members"][0]["isActivated"] = True
    after["members"][0]["verifiedZdl"] = 0
    ok, errs = mod.verify_after_activate(before, after, plan)
    assert ok and errs == []
    bad = json.loads(json.dumps(after))
    bad["curPoints"] = 0
    ok2, errs2 = mod.verify_after_activate(before, bad, plan)
    assert not ok2 and errs2

    before_v = json.loads(json.dumps(after))
    before_v["members"][0]["packPower"] = 26000
    plan_v = mod.plan_verify_zdl(before_v, [246])
    after_v = json.loads(json.dumps(before_v))
    after_v["curPoints"] = 10
    after_v["members"][0]["verifiedZdl"] = 26000
    after_v["members"][0]["isVerifiedZdl"] = True
    ok3, errs3 = mod.verify_after_verify_zdl(before_v, after_v, plan_v)
    assert ok3 and errs3 == []
    after_bad = json.loads(json.dumps(before_v))
    after_bad["curPoints"] = 6
    ok4, errs4 = mod.verify_after_verify_zdl(before_v, after_bad, plan_v)
    assert not ok4 and errs4


def test_parse_pids_and_load_extra_race_ids(tmp_path):
    mod = load_mod()
    assert mod.parse_pids(None) is None
    assert mod.parse_pids("auto") is None
    assert mod.parse_pids("246，27,246") == [246, 27]
    try:
        mod.parse_pids("abc")
        raise AssertionError("expected failure")
    except mod.RelationError:
        pass
    p = tmp_path / "owned.json"
    p.write_text(json.dumps({"pets": [{"raceId": 6575}, {"raceId": "27"}, {"raceId": 0}]}), encoding="utf-8")
    assert mod.load_extra_race_ids(str(p)) == [27, 6575]
    assert mod.load_extra_race_ids(str(tmp_path / "missing.json")) == []
    bad = tmp_path / "bad.json"
    bad.write_text("{bad", encoding="utf-8")
    try:
        mod.load_extra_race_ids(str(bad))
        raise AssertionError("损坏拥有缓存应报错")
    except ValueError as exc:
        assert "拥有精灵缓存读取失败" in str(exc) and str(bad) in str(exc)
    bad_obj = tmp_path / "bad-obj.json"
    bad_obj.write_text(json.dumps({"pets": [{"raceId": "bad"}]}), encoding="utf-8")
    try:
        mod.load_extra_race_ids(str(bad_obj))
        raise AssertionError("非法 raceId 应报错")
    except ValueError as exc:
        assert "raceId 非法" in str(exc)


def main():
    test_constants_and_commands()
    test_response_classification_uses_shared_rules()
    test_build_js_contains_commands_and_payloads()
    test_normalize_state_and_summary()
    test_plan_activate_auto_and_explicit()
    test_plan_verify_requires_activated_and_power()
    test_plan_claim_phase_guards()
    test_verify_after_activate_and_verify_zdl()
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        test_parse_pids_and_load_extra_race_ids(Path(d))
    print("aoqi-relation tests passed")


if __name__ == "__main__":
    main()