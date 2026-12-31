#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-stargod-hunt.py 星神猎取（猎星）接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-stargod-hunt.py")
    spec = importlib.util.spec_from_file_location("aoqi_stargod_hunt_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def snapshot(gold=10234, sgms=3, inv=None):
    inventory = {"90": 402191, "33": 1, "64": 0}
    if inv:
        inventory.update(inv)
    return {
        "ok": True, "errors": [], "gold": gold, "diamond": 64,
        "starGod": {"r": 1, "sgms": sgms, "iad": True, "sgsd": 0},
        "inventory": inventory, "inventoryNonZero": {k: v for k, v in inventory.items() if v > 0},
        "catalog": {
            "34": {"id": 34, "name": "天神霸体", "quality": 5},
            "90": {"id": 90, "name": "微灵星元", "quality": 1},
        },
        "dailyTask": {"ti": [0, 1, 1, 1], "r": 1},
    }


def test_generator_states_and_config():
    mod = load_mod()
    assert [g["cost"] for g in mod.GENERATORS] == [150, 200, 300, 400, 800]
    assert mod.MULTIPLES == (1, 10, 25) and mod.COMBO_COST == 80000
    states = mod.generator_states(3)
    assert [g["available"] for g in states] == [True, True, False, False, False]
    assert mod.highest_available(states)["name"] == "空之境界"
    states2 = mod.generator_states(31)
    assert [g["available"] for g in states2] == [True, True, True, True, True]
    assert mod.highest_available(states2)["cost"] == 800
    print("  ok  五境界消耗、倍数常量与 sgms 位解析")


def test_single_plan():
    mod = load_mod()
    snap = snapshot()
    plan = mod.build_plan(snap, "single")
    assert plan["canApply"] is True and plan["errors"] == []
    assert plan["generatorIndex"] == 1 and plan["cost"] == 200 and plan["rewardCount"] == 1
    assert plan["payloadTemplate"] == {"mi": 2, "c": "<运行时生成>"}
    assert plan["label"] == "空之境界 单次猎取（消耗 200 金币）"
    # 指定可用境界
    plan0 = mod.build_plan(snap, "single", generator=0)
    assert plan0["canApply"] is True and plan0["cost"] == 150 and plan0["payloadTemplate"]["mi"] == 1
    # 未解锁境界、金币不足、非法索引
    assert "尚未解锁" in "；".join(mod.build_plan(snap, "single", generator=2)["errors"])
    assert "金币不足" in "；".join(mod.build_plan(snapshot(gold=100), "single")["errors"])
    assert "无效" in "；".join(mod.build_plan(snap, "single", generator=9)["errors"])
    print("  ok  单次猎取计划、默认最高可用境界、解锁与金币阻断")


def test_onekey_and_combo_plan():
    mod = load_mod()
    snap = snapshot()
    p1 = mod.build_plan(snap, "onekey", multiple=1)
    assert p1["canApply"] is True and p1["errors"] == []
    assert p1["cost"] == 10000 and p1["rewardCount"] == 50
    assert p1["payloadTemplate"] == {"c": "<运行时生成>", "mi": 1}
    assert "金币不足" in "；".join(mod.build_plan(snapshot(gold=9000), "onekey", multiple=1)["errors"])
    rich = snapshot(gold=300000)
    p10 = mod.build_plan(rich, "onekey", multiple=10)
    assert p10["canApply"] is True and p10["cost"] == 100000 and p10["rewardCount"] == 500
    assert p10["payloadTemplate"] == {"c": "<运行时生成>", "mi": 10}
    assert "倍数无效" in "；".join(mod.build_plan(rich, "onekey", multiple=5)["errors"])
    pc = mod.build_plan(rich, "combo")
    assert pc["canApply"] is True and pc["cost"] == 80000 and pc["payloadTemplate"] == {"ht": 2, "c": "<运行时生成>"}
    assert "金币不足" in "；".join(mod.build_plan(snap, "combo")["errors"])
    # 50 连按当前最高可用境界计费
    high = mod.build_plan(snapshot(gold=300000, sgms=7), "onekey", multiple=1)
    assert high["cost"] == 15000 and high["generator"]["name"] == "幻之境界"
    print("  ok  50连猎倍数/费用/载荷与五连猎计划阻断")


def test_js_templates():
    mod = load_mod()
    read_js = mod.build_read_js(7000)
    assert "2_4_A" in read_js and "1008_20170623_dt_0" in read_js and "TimelinessActExtension" in read_js
    assert "StarGodItemService" in read_js and "NORMAL_JIN_BI" in read_js
    assert "isNonFatalDollar" in read_js and "__WRITE_RESP_CLASSIFIER__" not in read_js
    snap = snapshot()
    plan = mod.build_plan(snap, "single")
    apply_js = mod.build_apply_js(plan, 7000, 900)
    assert "2_4_B" in apply_js and "classifyWriteResp" in apply_js and "__WRITE_RESP_CLASSIFIER__" not in apply_js
    assert "isNonFatalDollar" in apply_js
    assert '"cost":200' in apply_js and '"generatorIndex":1' in apply_js and '"mi":2' in apply_js
    plan_ok = mod.build_plan(snapshot(gold=300000), "onekey", multiple=10)
    assert '"cmd":"2_4_N"' in mod.build_apply_js(plan_ok) and '"mi":10' in mod.build_apply_js(plan_ok)
    plan_c = mod.build_plan(snapshot(gold=300000), "combo")
    assert '"cmd":"2_4_T"' in mod.build_apply_js(plan_c) and '"ht":2' in mod.build_apply_js(plan_c)
    print("  ok  只读/写 JS 模板命令、载荷与共享写响应分类器注入")


def test_parse_rewards():
    mod = load_mod()
    cat = {"34": {"name": "天神霸体", "quality": 5}, "90": {"name": "微灵星元", "quality": 1}}
    r = mod.parse_rewards({"pisa": [34], "pisan": [2], "exp": 120}, cat, multiple=10)
    assert r["items"] == [{"id": 34, "name": "天神霸体", "quality": 5, "quantity": 20}]
    assert r["expQuantity"] == 1200 and r["pisa"] == [34] and r["pisan"] == [2]
    print("  ok  猎取回包 pisa/pisan/exp 解析与倍数换算")


def test_evaluate_apply_states():
    mod = load_mod()
    plan = mod.build_plan(snapshot(), "single")
    before = {"gold": 10234, "inventory": {"90": 402191, "33": 1}, "dailyTask": {"ti": [0, 1, 1]}}
    after = {"ok": True, "gold": 10034, "inventory": {"90": 402291, "33": 1, "34": 1},
             "dailyTask": {"ti": [1, 1, 1]}}
    raw_ok = {"sent": True, "resp": {"r": 1, "pisa": [34], "pisan": [1], "exp": 100},
              "before": before, "after": after, "errors": [], "catalog": snapshot()["catalog"]}
    res = mod.evaluate_apply(plan, raw_ok)
    assert res["ok"] is True and res["writeAttempted"] == 1 and res["writeOk"] == 1
    assert res["verify"]["verified"] is True
    assert res["verify"]["deltas"]["gold"] == -200
    assert res["verify"]["deltas"]["dailyHuntTask"] == [0, 1]
    assert res["rewards"]["items"][0]["name"] == "天神霸体"

    # 超时但金币已扣减 -> 回读确认成功
    raw_timeout = {"sent": True, "resp": {"__timeout": True}, "before": before, "after": after,
                   "errors": [], "catalog": snapshot()["catalog"]}
    res_t = mod.evaluate_apply(plan, raw_timeout)
    assert res_t["ok"] is True and res_t["ambiguousWrite"] == 1 and res_t["writeOk"] == 0
    assert res_t["ambiguousConfirmedWrite"] == 1 and res_t["verifiedByReadback"] is True and res_t["warnings"]

    # 超时且金币未扣 -> 不确定写待复核
    after_bad = {"ok": True, "gold": 10234, "inventory": {"90": 402191, "33": 1}, "dailyTask": {"ti": [0, 1, 1]}}
    res_bad = mod.evaluate_apply(plan, {
        "sent": True, "resp": {"__timeout": True}, "before": before, "after": after_bad,
        "errors": [], "catalog": snapshot()["catalog"],
    })
    assert res_bad["ok"] is False and res_bad["ambiguousWrite"] == 1
    assert res_bad["ambiguousPendingWrite"] == 1 and res_bad["verify"]["verified"] is False
    assert any("金币扣减不符" in e for e in res_bad["errors"])

    # 明确失败
    res_fail = mod.evaluate_apply(plan, {
        "sent": True, "resp": {"r": 63}, "before": before, "after": after_bad,
        "errors": [], "catalog": snapshot()["catalog"],
    })
    assert res_fail["ok"] is False and res_fail["writeOk"] == 0 and res_fail["ambiguousWrite"] == 0
    assert any("写请求失败" in e for e in res_fail["errors"])

    # 写前阻断未发送
    res_pre = mod.evaluate_apply(plan, {"sent": False, "errors": ["写前复核：金币不足"]})
    assert res_pre["ok"] is False and res_pre["writeAttempted"] == 0
    assert any("金币不足" in e for e in res_pre["errors"])
    print("  ok  写后回读成功/超时回读确认/超时未确认/明确失败/写前阻断分类")


def test_cli_gates():
    mod = load_mod()
    try:
        mod.main(["--kind", "single", "--apply", "--out", os.devnull])
        raise AssertionError("缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)
    try:
        mod.main(["--kind", "single", "--apply", "--user-said", "去猎星", "--out", os.devnull])
        raise AssertionError("缺少 --task 应被拒绝")
    except SystemExit as e:
        assert "task" in str(e)
    try:
        mod.main(["--kind", "single", "--out", os.path.join(SCRIPTS, "tmp-out.json")])
        raise AssertionError("仓库内输出应被拒绝")
    except SystemExit as e:
        assert "仓库外" in str(e)
    print("  ok  --apply 契约/用户原话与仓库外输出门禁")


def main():
    test_generator_states_and_config()
    test_single_plan()
    test_onekey_and_combo_plan()
    test_js_templates()
    test_parse_rewards()
    test_evaluate_apply_states()
    test_cli_gates()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
