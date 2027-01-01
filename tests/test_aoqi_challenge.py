#!/usr/bin/env python3
"""aoqi-challenge.py 计划校验、预览与单次发送门禁的离线回归测试。"""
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
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "local_confirm.json")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-challenge.py")
    spec = importlib.util.spec_from_file_location("aoqi_challenge_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sample_plan():
    return {
        "stage": "wanhua1",
        "title": "万化唯心第1关",
        "entry": ["灵初奈非利塔", "万化唯心", "第1关"],
        "user_named_pages": ["灵初奈非利塔", "万化唯心第1关"],
        "lineup": [
            {"cell": 0, "sid": "318831", "name": "热血"},
            {"cell": 1, "sid": "318792", "name": "暗黑"},
        ],
        "request": {
            "type": "service",
            "service": "BattleService",
            "method": "playBattleFlow",
            "args": [123],
            "callback": True,
        },
    }


def test_validate_and_hash():
    mod = load_mod()
    plan = mod.validate_plan(sample_plan())
    assert plan["lineup"][0]["sid"] == "318831"
    assert plan["request"]["method"] == "playBattleFlow"
    h1 = mod.plan_hash(plan)
    h2 = mod.plan_hash(mod.validate_plan(sample_plan()))
    assert h1 == h2 and len(h1) == 64
    changed = sample_plan()
    changed["lineup"][0]["cell"] = 4
    assert mod.plan_hash(mod.validate_plan(changed)) != h1
    print("  ok  计划校验与指纹稳定")


def test_rejects_generic_or_banned_entry():
    mod = load_mod()
    for bad in ("活动", "最新活动", "关卡", "年费福利"):
        plan = sample_plan()
        plan["entry"] = [bad]
        plan["user_named_pages"] = [bad]
        try:
            mod.validate_plan(plan)
        except mod.PlanError:
            pass
        else:
            raise AssertionError(f"应拒绝泛称/违规入口：{bad}")
    plan = sample_plan()
    plan["entry"] = ["灵初奈非利塔", "万化唯心", "第1关", "未点名页"]
    try:
        mod.validate_plan(plan)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("entry 含未点名页面应拒绝")
    print("  ok  拒绝泛称、未点名和禁止的活动快捷入口")


def test_rejects_bad_request_and_lineup():
    mod = load_mod()
    bad_reqs = [
        {"type": "service", "service": "PetDataService", "method": "getMyPets"},
        {"type": "service", "service": "BattleService", "method": "onBattleDispose"},
        {"type": "xt", "ext": "", "cmd": "x"},
        {"type": "xt", "ext": "E", "cmd": "c", "payload": []},
        {"type": "unknown"},
    ]
    for req in bad_reqs:
        plan = sample_plan()
        plan["request"] = req
        try:
            mod.validate_plan(plan)
        except mod.PlanError:
            pass
        else:
            raise AssertionError(f"应拒绝非法请求：{req}")
    plan = sample_plan()
    plan["lineup"] = [{"cell": 0, "sid": "1"}, {"cell": 0, "sid": "2"}]
    try:
        mod.validate_plan(plan)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("重复格位应拒绝")
    print("  ok  只允许 BattleService 挑战方法或 XT 请求，并校验阵容格位")


def test_preview_does_not_send():
    mod = load_mod()
    plan_path = os.path.join(tempfile.mkdtemp(), "plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(sample_plan(), f, ensure_ascii=False)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(["preview", "--plan", plan_path])
    out = buf.getvalue()
    assert rc == 0
    assert "自动挑战预览" in out and "计划指纹：" in out
    assert "未连接游戏" in out
    assert "BattleService.playBattleFlow" in out
    print("  ok  preview 只本地输出预览与计划指纹")


def test_apply_requires_hash_user_said_and_single_use():
    mod = load_mod()
    td = tempfile.mkdtemp()
    plan_path = os.path.join(td, "plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(sample_plan(), f, ensure_ascii=False)
    fp = mod.plan_hash(mod.validate_plan(sample_plan()))
    out_path = os.path.join(td, "result.json")
    calls = []

    def fake_sender(plan):
        calls.append(plan)
        return {"ok": True, "value": "sent"}

    # 指纹错误
    try:
        mod.execute_once(plan_path, "bad", "确认执行", out_path, confirm_file=FIXTURE, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("指纹不匹配应拦截")
    assert calls == [] and not os.path.exists(out_path)

    # 缺少用户确认原话
    try:
        mod.execute_once(plan_path, fp, "   ", out_path, confirm_file=FIXTURE, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("空用户确认应拦截")
    assert calls == [] and not os.path.exists(out_path)

    # 第一次执行
    rec = mod.execute_once(plan_path, fp, "确认执行", out_path, confirm_file=FIXTURE, sender=fake_sender)
    assert rec["applied"] is True and rec["ok"] is True and len(calls) == 1
    assert rec["planHash"] == fp and rec["userSaid"] == "确认执行"
    saved = json.load(open(out_path, encoding="utf-8"))
    assert saved["applied"] is True and saved["response"] == {"ok": True, "value": "sent"}

    # 同一计划第二次执行必须拒绝，且不再次发送
    try:
        mod.execute_once(plan_path, fp, "确认执行", out_path, confirm_file=FIXTURE, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("已存在执行记录应拒绝重复发送")
    assert len(calls) == 1

    # 发送异常也要留下已尝试记录，不能自动重试
    out2 = os.path.join(td, "result2.json")

    def boom(_plan):
        raise RuntimeError("timeout")

    rec2 = mod.execute_once(plan_path, fp, "确认执行", out2, confirm_file=FIXTURE, sender=boom)
    assert rec2["attempted"] is True and rec2["applied"] is False and rec2["ok"] is False
    assert "timeout" in rec2["error"] and os.path.exists(out2)
    print("  ok  apply 需指纹+用户确认原话，只发送一次且失败不自动重试")


def test_rejects_out_inside_repo():
    mod = load_mod()
    try:
        mod._assert_outside_repo(os.path.join(ROOT, "result.json"))
    except mod.PlanError:
        pass
    else:
        raise AssertionError("仓库内结果文件应拒绝")
    assert mod._assert_outside_repo(os.path.join(os.path.dirname(ROOT), "result.json"))
    print("  ok  挑战执行记录必须写在仓库外")


def test_xt_request_preview():
    mod = load_mod()
    plan = sample_plan()
    plan["request"] = {"type": "xt", "ext": "ActivityExt", "cmd": "1_2_3", "payload": {"k": 1}}
    norm = mod.validate_plan(plan)
    assert norm["request"]["cmd"] == "1_2_3"
    text = mod.summarize_plan(norm, mod.plan_hash(norm))
    assert "XT ActivityExt cmd=1_2_3" in text
    print("  ok  XT 挑战请求预览")


def sample_battle_br():
    return {
        "bi": 12345,
        "win": 0,
        "pve": 1,
        "ver": 7,
        "or": {"team": [{"id": 0}, {"id": 1}], "foo": "bar"},
        "fr": {"rl": [{
            "csn": 1, "pr": 1, "cti": 0, "cpn": "甲", "cci": "318831", "si": 101, "ses": 1,
            "trl": [{
                "tti": 1, "tpn": "敌", "tci": "1", "ishit": 1, "isIm": 0, "isbl": 0,
                "iscr": 1, "issb": 0, "isse": 1, "pred": 100, "ind": -50, "postd": -30,
                "heal": 0, "cntd": 0, "ntb": [], "dtb": [], "nsb": [], "dsb": [], "tn": {"hp": 20},
            }],
            "prl": [],
        }]},
        "1di": [{"itemId": 1}],
        "1er": [{"sid": 318831}],
    }


def test_battle_log_extract_and_normalize():
    mod = load_mod()
    br = sample_battle_br()
    assert mod.extract_battle_payload({"ok": True, "params": {"br": br}}) == br
    assert mod.extract_battle_payload({"ok": True, "value": json.dumps({"win": 0, "or": {}, "fr": {}})}) is not None
    assert mod.extract_battle_payload({"ok": True, "value": "no battle"}) is None
    log = mod.normalize_battle_log(br)
    assert log["schema"] == "aoqi-battle-log/1" and log["battleId"] == 12345
    assert log["winnerRaw"] == 0 and log["isWin"] is True
    assert log["teamCount"] == 2 and log["roundCount"] == 1
    rnd = log["rounds"][0]
    assert rnd["source"]["skillId"] == 101 and rnd["targets"][0]["playerName"] == "敌"
    assert rnd["targets"][0]["postDamage"] == -30 and rnd["targets"][0]["numResult"] == {"hp": 20}
    assert log["raw"] == br  # 原始 br 完整保留，便于回放/模拟器校准
    summary = mod.summarize_battle_log(log)
    assert summary["isWin"] is True and summary["roundCount"] == 1
    print("  ok  从响应中提取 br，生成可读逐回合摘要并保留原始战斗数据")


def test_apply_saves_battle_log_outside_repo():
    mod = load_mod()
    td = tempfile.mkdtemp()
    plan_path = os.path.join(td, "plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(sample_plan(), f, ensure_ascii=False)
    fp = mod.plan_hash(mod.validate_plan(sample_plan()))
    out_path = os.path.join(td, "result.json")
    log_path = os.path.join(td, "battle.json")
    br = sample_battle_br()

    def fake_sender(_plan):
        return {"ok": True, "params": {"br": br}}

    rec = mod.execute_once(plan_path, fp, "确认执行", out_path, confirm_file=FIXTURE, sender=fake_sender, battle_log_out=log_path)
    assert rec["applied"] is True and rec["battleLogFound"] is True
    assert rec["battleLogPath"] == log_path and os.path.exists(log_path)
    assert rec["battleLogReport"]["schema"] == "aoqi-battle-report/1"
    assert rec["battleLogReport"]["teamCount"] == 2
    saved = json.load(open(log_path, encoding="utf-8"))
    assert saved["raw"] == br and saved["isWin"] is True and saved["rounds"][0]["targets"][0]["hit"] == 1
    saved_rec = json.load(open(out_path, encoding="utf-8"))
    assert saved_rec["battleLogPath"] == log_path and saved_rec["battleLogSummary"]["roundCount"] == 1
    assert saved_rec["battleLogReport"]["actionCount"] == 1

    # 响应里没有 br 时不改变成功状态，但明确记录日志缺失原因
    out2 = os.path.join(td, "result2.json")
    log2 = os.path.join(td, "battle2.json")
    rec2 = mod.execute_once(plan_path, fp, "确认执行", out2, confirm_file=FIXTURE, sender=lambda _p: {"ok": True, "value": "sent"},
                            battle_log_out=log2)
    assert rec2["applied"] is True and rec2["battleLogFound"] is False
    assert "br" in rec2["battleLogError"] and not os.path.exists(log2)
    print("  ok  apply 可选保存原始 br 与摘要，无 br 时记录原因且不影响发送结果")


def test_battle_log_out_guards():
    mod = load_mod()
    td = tempfile.mkdtemp()
    plan_path = os.path.join(td, "plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(sample_plan(), f, ensure_ascii=False)
    fp = mod.plan_hash(mod.validate_plan(sample_plan()))
    calls = []

    def fake_sender(_plan):
        calls.append(1)
        return {"ok": True}

    try:
        mod.execute_once(plan_path, fp, "确认执行", os.path.join(td, "r.json"), confirm_file=FIXTURE, sender=fake_sender,
                         battle_log_out=os.path.join(ROOT, "battle.json"))
    except mod.PlanError:
        pass
    else:
        raise AssertionError("仓库内战斗日志应拒绝")
    assert calls == []
    same = os.path.join(td, "same.json")
    try:
        mod.execute_once(plan_path, fp, "确认执行", same, confirm_file=FIXTURE, sender=fake_sender,
                         battle_log_out=same)
    except mod.PlanError as exc:
        assert "同一文件" in str(exc)
    else:
        raise AssertionError("与 --out 同路径的战斗日志应拒绝")
    assert calls == [] and not os.path.exists(same)

    existing = os.path.join(td, "existing.json")
    with open(existing, "w", encoding="utf-8") as f:
        json.dump({"keep": True}, f)
    try:
        mod.execute_once(plan_path, fp, "确认执行", os.path.join(td, "r2.json"), confirm_file=FIXTURE, sender=fake_sender,
                         battle_log_out=existing)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("已存在的战斗日志应拒绝覆盖")
    assert calls == [] and json.load(open(existing, encoding="utf-8")) == {"keep": True}
    print("  ok  战斗日志必须写仓库外且不覆盖已有文件或与 --out 同路径")


def test_build_battle_report_variants():
    mod = load_mod()
    rl = [
        {"cti": 0, "cpn": "甲", "si": 100010, "pr": 1,
         "trl": [{"tci": 2, "tn": {"ahp": 0, "att_hps": "-200"}}]},
        {"cti": 1, "cpn": "乙", "si": 20, "pr": 1,
         "trl": [{"tci": 1, "tn": {"ahp": 50, "att_hps": "-50"}}]},
        {"cti": 1, "cpn": "乙", "si": 20, "pr": 2,
         "trl": [{"tci": 2, "tn": {"ahp": 200}}]},
    ]
    teams = [
        {"id": 0, "players": [{"nn": "甲", "fp": 1000, "sp": 100, "cts": [
            {"id": 1, "raceId": 11, "name": "A", "maxHp": 100, "nskill": 10}]}]},
        {"id": 1, "players": [{"nn": "乙", "fp": 2000, "sp": 200, "cts": [
            {"id": 2, "raceId": 22, "name": "B", "maxHp": 200, "nskill": 20}]}]},
    ]
    dict_report = mod.build_battle_report({
        "bi": 9, "win": 0, "pve": 1,
        "or": {"team": teams}, "fr": {"rl": rl},
    })
    list_report = mod.build_battle_report({
        "bi": 9, "win": 0, "pve": 1,
        "or": {"team": teams}, "fr": [{"rl": rl}],
    })
    for report in (dict_report, list_report):
        assert report["schema"] == "aoqi-battle-report/1"
        assert report["teamCount"] == 2 and report["actionCount"] == 3 and report["turnCount"] == 2
        assert report["damageTotal"] == {"me": 200, "rival": 50}
        assert report["deathCount"] == 1 and report["reviveCount"] == 1
        top = report["topDamageUnits"][0]
        assert top["name"] == "A" and top["damageDealt"] == 200 and top["teamSide"] == "me"
        me_units = {u["name"]: u for u in report["teams"][0]["units"]}
        rival_units = {u["name"]: u for u in report["teams"][1]["units"]}
        assert me_units["A"]["damageTaken"] == 50 and me_units["A"]["finalHp"] == 50
        assert me_units["A"]["aliveAtEnd"] is True
        assert rival_units["B"]["deathTurns"] == [1] and rival_units["B"]["reviveTurns"] == [2]
        assert rival_units["B"]["aliveAtEnd"] is True and rival_units["B"]["finalHp"] == 200
    empty = mod.build_battle_report({"bi": 1, "win": 1})
    assert empty["teamCount"] == 0 and empty["actionCount"] == 0
    assert empty["damageTotal"] == {} and empty["topDamageUnits"] == []
    # 指定 my_name 时，即使我方不在第一个队伍也能正确区分 side
    swapped = mod.build_battle_report({
        "bi": 9, "win": 0, "pve": 1,
        "or": {"team": list(reversed(teams))}, "fr": [{"rl": rl}],
    }, my_name="甲")
    sides = {t["name"]: t["side"] for t in swapped["teams"]}
    assert sides == {"乙": "rival", "甲": "me"}
    print("  ok  build_battle_report 支持 fr 列表/对象、单精灵统计、复活与缺省结构")


def main():
    test_validate_and_hash()
    test_rejects_generic_or_banned_entry()
    test_rejects_bad_request_and_lineup()
    test_preview_does_not_send()
    test_apply_requires_hash_user_said_and_single_use()
    test_rejects_out_inside_repo()
    test_xt_request_preview()
    test_battle_log_extract_and_normalize()
    test_apply_saves_battle_log_outside_repo()
    test_battle_log_out_guards()
    test_build_battle_report_variants()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
