#!/usr/bin/env python3
"""aoqi-lingchu-challenge.py 离线回归测试：黑金但丁/星绛状态、阵型、协议与写后断言。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-lingchu-challenge.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_lingchu_challenge_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def black_state(passed=(True, False, False), pg=(False, False), gold=9000, formation=None):
    raw = {"r": 1, "ai": 5963, "po": [True, True], "pg": list(pg), "gold": gold,
           "p1": 1 if passed[0] else 0, "p2": 1 if passed[1] else 0, "p3": 1 if passed[2] else 0}
    if formation is not None:
        raw["formation"] = formation
    return raw


def xj_raw(passed=(True, False, False, False, False, False), po=False, pg=False, formation=None):
    raw = {"r": 1, "ai": 5945, "po": po, "pg": pg}
    for i, ok in enumerate(passed, start=1):
        raw[f"p{i}"] = 1 if ok else 0
    if formation is not None:
        raw["formation"] = formation
    return raw


def owned_fixture(path):
    data = {"pets": [
        {"id": 101, "raceId": 7001, "name": "[灵初]精灵甲", "level": 100, "bag": "pack"},
        {"id": 102, "raceId": 7002, "name": "[灵初]精灵乙", "level": 100, "bag": "pack"},
        {"id": 103, "raceId": 7003, "name": "[灵初]精灵丙", "level": 100, "bag": "pack"},
        {"id": 104, "raceId": 7004, "name": "[神运]非灵初精灵", "level": 100, "bag": "pack"},
    ]}
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return data


def test_black_dante_state_and_fight_plan():
    mod = load_mod()
    st = mod.parse_state("lingchublackdante", {"response": black_state(), "gold": 9000})
    assert st["nodes"] == [True, False, False]
    assert st["passedCount"] == 1 and st["firstUnpassed"] == 2
    assert st["blackGoldOpened"] is True and st["blackGoldOwned"] is False
    assert st["petOpened"] is True and st["petOwned"] is False
    owned = {101: {"id": 101, "name": "[灵初]精灵甲"}, 102: {"id": 102, "name": "[灵初]精灵乙"},
             103: {"id": 103, "name": "[灵初]精灵丙"}, 104: {"id": 104, "name": "[神运]非灵初精灵"}}
    ps1 = "101#102#0#0#0#0#0#0#0"
    ps2 = "103#0#0#0#0#0#0#0#0"
    # 缺阵型文件阻断
    blocked = mod.plan_action("lingchublackdante", st, "fight", 2, None, owned)
    assert blocked["allowed"] is False and any("formation-file" in x for x in blocked["blockedReasons"])
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "formations.json")
        json.dump({"2": [ps1, ps2], "1": [ps1, ps2], "3": [ps1, ps2]}, open(fp, "w"))
        ok = mod.plan_action("lingchublackdante", st, "fight", 2, fp, owned)
        assert ok["allowed"] is True, ok["blockedReasons"]
        assert ok["role"] == "1" and ok["request"]["cmd"] == "1019_1_0"
        payload = ok["request"]["payload"]
        assert payload["ai"] == 5963 and payload["role"] == "1" and len(payload["fms"]) == 2
        assert payload["fms"][0]["id"] == 11 and payload["fms"][0]["lv"] == 10 and payload["fms"][0]["ps"] == ps1
        assert payload["fms"][1]["id"] == 12 and payload["fms"][1]["ps"] == ps2
        # 顺序限制：未到第 2 阵时不能打第 3 阵
        order = mod.plan_action("lingchublackdante", st, "fight", 3, fp, owned)
        assert order["allowed"] is False and any("按顺序" in x for x in order["blockedReasons"])
        # 超过 6 只、重复实例、非灵初、未拥有都阻断
        too_many = "#".join(["101", "102", "103", "101", "102", "103", "104", "0", "0"])
        good = mod.plan_action("lingchublackdante", st, "fight", 2, fp, owned)
        assert good["allowed"] is True
        fp2 = os.path.join(td, "bad.json")
        json.dump({"2": [too_many, "104#0#0#0#0#0#0#0#0"]}, open(fp2, "w"))
        bad = mod.plan_action("lingchublackdante", st, "fight", 2, fp2, owned)
        assert bad["allowed"] is False
        text = " ".join(bad["blockedReasons"])
        assert "超过 6 只" in text and "不是灵初时代" in text
    print("  ok  黑金但丁解析 p1..p3/po/pg、顺序/阵型/灵初校验与 fms payload")


def test_xingjiang_plan_and_role_sequence():
    mod = load_mod()
    ok_form = {"count": 2, "pets": [
        {"raceId": 7001, "name": "[灵初]精灵甲", "isLingChu": True},
        {"raceId": 7002, "name": "[灵初]精灵乙", "isLingChu": True}]}
    st = mod.parse_state("sssxingjiangchallenge", xj_raw(formation=ok_form))
    assert st["nodes"] == [True, False, False, False, False, False] and st["firstUnpassed"] == 2
    p2 = mod.plan_action("sssxingjiangchallenge", st, "fight", 2)
    assert p2["allowed"] is True, p2["blockedReasons"]
    assert p2["role"] == "0-1" and p2["request"]["cmd"] == "1019_1_0"
    assert p2["request"]["payload"] == {"ai": 5945, "role": "0-1"}
    p4 = mod.plan_action("sssxingjiangchallenge", st, "fight", 4)
    assert p4["allowed"] is True and p4["role"] == "1-0"
    assert mod.format_role("sssxingjiangchallenge", 3) == "0-2"
    assert mod.format_role("sssxingjiangchallenge", 6) == "1-2"
    # 非灵初/未知时代/空阵阻断
    bad_form = dict(ok_form, pets=[{"raceId": 7004, "name": "[神运]非灵初", "isLingChu": False}])
    bad_st = mod.parse_state("sssxingjiangchallenge", xj_raw(formation=bad_form))
    blocked = mod.plan_action("sssxingjiangchallenge", bad_st, "fight", 2)
    assert blocked["allowed"] is False and any("非灵初时代" in x for x in blocked["blockedReasons"])
    unknown_form = dict(ok_form, pets=[{"raceId": 7009, "name": "未知", "isLingChu": None}])
    unknown_st = mod.parse_state("sssxingjiangchallenge", xj_raw(formation=unknown_form))
    blocked2 = mod.plan_action("sssxingjiangchallenge", unknown_st, "fight", 2)
    assert blocked2["allowed"] is False and any("时代无法确认" in x for x in blocked2["blockedReasons"])
    empty_st = mod.parse_state("sssxingjiangchallenge", xj_raw())
    blocked3 = mod.plan_action("sssxingjiangchallenge", empty_st, "fight", 2)
    assert blocked3["allowed"] is False and any("未读取到当前阵型" in x for x in blocked3["blockedReasons"])
    print("  ok  星绛 role 序列 0-0..1-2、当前阵型灵初校验与仅 role payload")


def test_restart_and_outcomes():
    mod = load_mod()
    st = mod.parse_state("lingchublackdante", black_state(passed=(True, True, False), pg=(False, True), gold=9000))
    r = mod.plan_action("lingchublackdante", st, "restart", 1)
    assert r["allowed"] is True and r["request"]["cmd"] == "1019_1_2"
    assert r["request"]["payload"] == {"ai": 5963, "role": "0"}
    no_gold = json.loads(json.dumps(st)); no_gold["gold"] = 100
    r2 = mod.plan_action("lingchublackdante", no_gold, "restart", 1)
    assert r2["allowed"] is False and any("金币不足" in x for x in r2["blockedReasons"])
    # 黑金但丁重置需已拥有黑金
    st_no_black = mod.parse_state("lingchublackdante", black_state(passed=(True, False, False), pg=(False, False)))
    r3 = mod.plan_action("lingchublackdante", st_no_black, "restart", 1)
    assert r3["allowed"] is False and any("黑金" in x for x in r3["blockedReasons"])
    # 写后结果判定
    before = mod.parse_state("lingchublackdante", black_state(passed=(True, False, False)))
    after_pass = mod.parse_state("lingchublackdante", black_state(passed=(True, True, False)))
    out = mod.evaluate_outcome("lingchublackdante", "fight", 2, before, after_pass, {"r": 1, "br": {"win": 0}})
    assert out["passed"] is True and out["verified"] is True and out["outcome"] == "passed"
    out_lost = mod.evaluate_outcome("lingchublackdante", "fight", 2, before, before, {"r": 1, "br": {"win": 1}})
    assert out_lost["passed"] is False and out_lost["verified"] is True and out_lost["outcome"] == "battle_lost"
    out_point = mod.evaluate_outcome("lingchublackdante", "fight", 2, before, before, {"r": 1, "br": {"win": 0}})
    assert out_point["passed"] is False and out_point["outcome"] == "point_failed"
    # 写回包超时不确定：回读已通过则确认，不自动重试；回读未通过则 retryBlocked
    out_amb = mod.evaluate_outcome("lingchublackdante", "fight", 2, before, after_pass,
                                   {"__timeout": True, "__error": "timeout"})
    assert out_amb["passed"] is True and out_amb["verified"] is True and out_amb["verifiedByReadback"] is True
    assert out_amb["writeAmbiguous"] is True and out_amb["retryBlocked"] is True
    out_amb_bad = mod.evaluate_outcome("lingchublackdante", "fight", 2, before, before,
                                       {"__timeout": True, "__error": "timeout"})
    assert out_amb_bad["verified"] is False and out_amb_bad["retryBlocked"] is True
    # 重置写后断言：必须回读 p1 由已通过变未通过
    after_reset = mod.parse_state("lingchublackdante", black_state(passed=(False, False, False)))
    rst_ok = mod.evaluate_outcome("lingchublackdante", "restart", 1, before, after_reset, {"r": 1})
    assert rst_ok["verified"] is True and rst_ok["outcome"] == "reset"
    still = mod.evaluate_outcome("lingchublackdante", "restart", 1, before, before, {"r": 1})
    assert still["verified"] is False and still["outcome"] == "reset_unverified"
    print("  ok  重置前置/金币校验与战斗/重置写后断言（含不确定写回读确认）")


def test_protocol_js_and_cli_gates():
    mod = load_mod()
    state_js = mod.build_state_js("lingchublackdante")
    assert '"1019_0"' in state_js and "5963" in state_js and "FormationService" in state_js
    state_js_x = mod.build_state_js("sssxingjiangchallenge")
    assert "5945" in state_js_x and "isLingChu" in state_js_x
    action_js = mod.build_action_js("1019_1_0", {"ai": 5963, "role": "0", "fms": []})
    assert '"1019_1_0"' in action_js and '"ai": 5963' in action_js and "sendXtMessage" in action_js
    with tempfile.TemporaryDirectory() as td:
        raw_path = os.path.join(td, "raw.json")
        json.dump({"response": black_state(passed=(True, False, False)), "gold": 9000},
                  open(raw_path, "w", encoding="utf-8"), ensure_ascii=False)
        out = os.path.join(td, "res.json")
        rc = mod.main(["--activity", "lingchublackdante", "--op", "status",
                       "--raw-state-file", raw_path, "--out", out])
        assert rc == 0
        data = json.load(open(out, encoding="utf-8"))
        assert data["stateBefore"]["passedCount"] == 1 and data["applied"] is False
        # --apply 与离线状态同用必须拒绝
        try:
            mod.main(["--activity", "lingchublackdante", "--op", "fight", "--stage", "2",
                      "--raw-state-file", raw_path, "--apply", "--user-said", "继续挑战", "--out", out])
            raise AssertionError("--apply 不能使用离线状态")
        except SystemExit as exc:
            assert "raw-state-file" in str(exc)
        # 仓库内输出拒绝
        try:
            mod.main(["--activity", "lingchublackdante", "--op", "status",
                      "--raw-state-file", raw_path, "--out", os.path.join(ROOT, "challenge-test.json")])
            raise AssertionError("仓库内输出应拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
    # 全部通过后的下一步提示
    st = mod.parse_state("sssxingjiangchallenge", xj_raw(passed=(True,) * 6, po=True, pg=False))
    steps = mod.build_next_steps("sssxingjiangchallenge", st)
    assert "aoqi-claim-apply.py" in steps[0] and "sssxingjiangchallenge" in steps[0]
    st_owned = mod.parse_state("sssxingjiangchallenge", xj_raw(passed=(True,) * 6, po=True, pg=True))
    assert "已拥有" in mod.build_next_steps("sssxingjiangchallenge", st_owned)[0]
    print("  ok  协议 JS 与 CLI --apply/--user-said/离线回放/仓库外输出门禁")


def main():
    test_black_dante_state_and_fight_plan()
    test_xingjiang_plan_and_role_sequence()
    test_restart_and_outcomes()
    test_protocol_js_and_cli_gates()
    print("aoqi-lingchu-challenge 测试通过")


if __name__ == "__main__":
    main()
