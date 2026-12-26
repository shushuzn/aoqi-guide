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
        mod.execute_once(plan_path, "bad", "确认执行", out_path, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("指纹不匹配应拦截")
    assert calls == [] and not os.path.exists(out_path)

    # 缺少用户确认原话
    try:
        mod.execute_once(plan_path, fp, "   ", out_path, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("空用户确认应拦截")
    assert calls == [] and not os.path.exists(out_path)

    # 第一次执行
    rec = mod.execute_once(plan_path, fp, "确认执行", out_path, sender=fake_sender)
    assert rec["applied"] is True and rec["ok"] is True and len(calls) == 1
    assert rec["planHash"] == fp and rec["userSaid"] == "确认执行"
    saved = json.load(open(out_path, encoding="utf-8"))
    assert saved["applied"] is True and saved["response"] == {"ok": True, "value": "sent"}

    # 同一计划第二次执行必须拒绝，且不再次发送
    try:
        mod.execute_once(plan_path, fp, "确认执行", out_path, sender=fake_sender)
    except mod.PlanError:
        pass
    else:
        raise AssertionError("已存在执行记录应拒绝重复发送")
    assert len(calls) == 1

    # 发送异常也要留下已尝试记录，不能自动重试
    out2 = os.path.join(td, "result2.json")

    def boom(_plan):
        raise RuntimeError("timeout")

    rec2 = mod.execute_once(plan_path, fp, "确认执行", out2, sender=boom)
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


def main():
    test_validate_and_hash()
    test_rejects_generic_or_banned_entry()
    test_rejects_bad_request_and_lineup()
    test_preview_does_not_send()
    test_apply_requires_hash_user_said_and_single_use()
    test_rejects_out_inside_repo()
    test_xt_request_preview()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
