#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-exchangecenter-shop.py 兑换中心 page7/8/9 商店包装离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-exchangecenter-shop.py")
    spec = importlib.util.spec_from_file_location("aoqi_exchangecenter_shop_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def snapshot(src=1866, yh=1289, es=1580, used=None, inv=None):
    counts = {"7:rare-god": {"b7": {"yet7": 0}}, "8:yuanhun": {"b8": {"tet8": 0}}}
    if used:
        for key, raw in used.items():
            counts[key] = raw
    inventory = {
        "4:1359": src, "4:1389": yh, "4:2077": es,
        "4:2112": 106, "4:2096": 51, "4:2111": 62,
        "24:34": 0, "24:56": 0, "4:1400": 0,
    }
    if inv is not None:
        inventory.update(inv)
    return {
        "ok": True, "errors": [], "inventory": inventory,
        "tabs": {
            "7:god": {"serverId": 5217, "raw": {"r": 1}},
            "7:rare-god": {"serverId": 5215, "raw": counts["7:rare-god"]},
            "8:yuanhun": {"serverId": 5363, "raw": counts["8:yuanhun"]},
            "9:normal-essence": {"serverId": 5428, "raw": {"r": 1}},
            "9:rare-essence": {"serverId": 4787, "raw": {"r": 1}},
        },
    }


def test_catalog_and_parse_used():
    mod = load_mod()
    cat = mod.load_catalog()
    tabs = mod.catalog_tabs(cat)
    assert tabs["7:god"]["serverId"] == 5217
    assert tabs["7:rare-god"]["serverId"] == 5215
    assert tabs["8:yuanhun"]["serverId"] == 5363
    assert tabs["9:normal-essence"]["serverId"] == 5428
    assert tabs["9:rare-essence"]["serverId"] == 4787
    items = mod.catalog_items(cat)
    dream = items[(7, "god", 1)]
    assert dream["name"] == "神·小梦源兽" and dream["cost"] == "4:1359:59"
    assert dream["reward"] == "24:34:1" and dream["limit"] == 0
    holy = items[(7, "rare-god", 7)]
    assert holy["name"] == "神·龙尊圣主源兽" and holy["limitType"] == 6 and holy["limit"] == 2
    light = items[(8, "yuanhun", 8)]
    assert light["name"] == "光次元魂" and light["limitType"] == 3 and light["limit"] == 1
    meng = items[(9, "normal-essence", 10)]
    assert meng["name"] == "梦梦精华" and meng["cost"] == "4:2077:2" and meng["limit"] == 0
    alien = items[(9, "rare-essence", 18)]
    assert alien["name"] == "异形族精华" and alien["limitType"] == 6 and alien["limit"] == 145
    assert mod.parse_used({"b7": {"yet7": 2}}, holy) == 2
    assert mod.parse_used({"b8": {"tet8": 1}}, light) == 1
    assert mod.parse_used({"r": 1}, light) == 0
    print("  ok  页签 serverId、商品价格/奖励/限购字段与已兑计数解析")


def test_build_plan_batch_and_gates():
    mod = load_mod()
    cat = mod.load_catalog()
    snap = snapshot()
    buys = [
        {"page": 7, "tab": "god", "itemId": 1, "qty": 1},
        {"page": 7, "tab": "rare-god", "itemId": 7, "qty": 2},
        {"page": 8, "tab": "yuanhun", "itemId": 8, "qty": 1},
        {"page": 9, "tab": "normal-essence", "itemId": 10, "qty": 3},
        {"page": 9, "tab": "rare-essence", "itemId": 18, "qty": 2},
    ]
    plan = mod.build_plan(snap, cat, buys)
    assert plan["canApply"] is True and plan["errors"] == []
    assert len(plan["buys"]) == 5
    assert plan["spends"] == {"4:1359": 59 + 119 * 2, "4:1389": 99, "4:2077": 6 + 4}
    first = plan["buys"][0]
    assert first["guardChoice"] == "神专属源兽商店 神·小梦源兽×1"
    assert first["guardSurface"].startswith("兑换中心 ") and first["guardChoice"] in first["guardSurface"]
    assert first["payloadTemplate"] == {"bi": 1, "ci": "<运行时生成>", "n": 1, "ai": 5217}

    # 限购不足
    used = {"7:rare-god": {"b7": {"yet7": 1}}}
    bad = mod.build_plan(snapshot(used=used), cat, [{"page": 7, "tab": "rare-god", "itemId": 7, "qty": 2}])
    assert bad["canApply"] is False and any("超过限购" in e for e in bad["errors"])
    # 余额不足（批量累计）
    bad = mod.build_plan(snapshot(src=100), cat, [
        {"page": 7, "tab": "god", "itemId": 1, "qty": 1},
        {"page": 7, "tab": "rare-god", "itemId": 7, "qty": 1},
    ])
    assert bad["canApply"] is False and any("余额不足" in e for e in bad["errors"])
    # 已过期商品、随机奖励、未知项、重复项、数量非正
    bad = mod.build_plan(snap, cat, [{"page": 7, "tab": "rare-god", "itemId": 14, "qty": 1}])
    assert bad["canApply"] is False and any("不在活动期" in e for e in bad["errors"])
    bad = mod.build_plan(snap, cat, [{"page": 7, "tab": "random", "itemId": 1, "qty": 1}])
    assert bad["canApply"] is False and any("随机" in e for e in bad["errors"])
    bad = mod.build_plan(snap, cat, [{"page": 9, "tab": "normal-essence", "itemId": 999, "qty": 1}])
    assert bad["canApply"] is False and any("不存在" in e for e in bad["errors"])
    bad = mod.build_plan(snap, cat, [{"page": 7, "tab": "god", "itemId": 1, "qty": 1},
                                     {"page": 7, "tab": "god", "itemId": 1, "qty": 1}])
    assert bad["canApply"] is False and any("重复" in e for e in bad["errors"])
    bad = mod.build_plan(snap, cat, [{"page": 7, "tab": "god", "itemId": 1, "qty": 0}])
    assert bad["canApply"] is False and any("正整数" in e for e in bad["errors"])
    print("  ok  批量计划、载荷模板与限购/余额/日期/随机奖励/重复门禁")


def test_js_templates():
    mod = load_mod()
    cat = mod.load_catalog()
    read_js = mod.build_read_js(cat, 7000)
    assert "1008_20240301_shop_0" in read_js and "5217" in read_js and "5428" in read_js
    assert "__WRITE_RESP_CLASSIFIER__" not in read_js and "isNonFatalDollar" in read_js
    assert "Equipment4PetService" in read_js and "Number(t) === 24" in read_js
    plan = mod.build_plan(snapshot(), cat, [{"page": 9, "tab": "normal-essence", "itemId": 10, "qty": 579}])
    buy = plan["buys"][0]
    apply_js = mod.build_apply_js(buy, 7000, 1200)
    assert "1008_20240301_shop_1" in apply_js and "classifyWriteResp" in apply_js
    assert "Equipment4PetService" in apply_js and "Number(t) === 24" in apply_js
    assert '"serverId":5428' in apply_js and '"itemId":10' in apply_js and '"qty":579' in apply_js
    assert '"costType":4' in apply_js and '"rewardId":2112' in apply_js
    print("  ok  只读/写 JS 模板命令、配置与共享写响应分类器注入")


def test_evaluate_apply_states():
    mod = load_mod()
    cat = mod.load_catalog()
    plan = mod.build_plan(snapshot(), cat, [{"page": 7, "tab": "god", "itemId": 1, "qty": 1}])["buys"][0]
    before = {"used": 0, "balance": 1866, "targetQty": 0}
    after_ok = {"ok": True, "used": 0, "balance": 1807, "targetQty": 1}
    res = mod.evaluate_apply(plan, {"sent": True, "resp": {"r": 1}, "before": before, "after": after_ok, "errors": []})
    assert res["ok"] is True and res["writeOk"] == 1 and res["verify"]["verified"] is True
    assert res["verify"]["deltas"]["balance"] == -59 and res["verify"]["deltas"]["target"] == 1

    # 限购商品计数增加校验
    plan2 = mod.build_plan(snapshot(), cat, [{"page": 8, "tab": "yuanhun", "itemId": 8, "qty": 1}])["buys"][0]
    before2 = {"used": 0, "balance": 1289, "targetQty": 0}
    after2 = {"ok": True, "used": 1, "balance": 1190, "targetQty": 1}
    res2 = mod.evaluate_apply(plan2, {"sent": True, "resp": {"r": 1}, "before": before2, "after": after2, "errors": []})
    assert res2["ok"] is True and res2["verify"]["deltas"]["used"] == 1

    # 超时但回读确认成功
    res_t = mod.evaluate_apply(plan, {"sent": True, "resp": {"__timeout": True}, "before": before, "after": after_ok, "errors": []})
    assert res_t["ok"] is True and res_t["ambiguousConfirmedWrite"] == 1 and res_t["writeOk"] == 0
    # 超时且回读不一致 -> 待复核
    after_bad = {"ok": True, "used": 0, "balance": 1866, "targetQty": 0}
    res_bad = mod.evaluate_apply(plan, {"sent": True, "resp": {"__timeout": True}, "before": before, "after": after_bad, "errors": []})
    assert res_bad["ok"] is False and res_bad["ambiguousPendingWrite"] == 1
    assert any("目标未按计划增加" in e for e in res_bad["errors"])
    # 明确失败
    res_fail = mod.evaluate_apply(plan, {"sent": True, "resp": {"r": -6}, "before": before, "after": after_bad, "errors": []})
    assert res_fail["ok"] is False and any("写请求失败" in e for e in res_fail["errors"])
    # 写前阻断未发送
    res_pre = mod.evaluate_apply(plan, {"sent": False, "errors": ["写前余额不足"]})
    assert res_pre["ok"] is False and res_pre["writeAttempted"] == 0
    print("  ok  写后回读成功/超时确认/超时待复核/明确失败/写前阻断分类")


def test_cli_gates():
    mod = load_mod()
    buy = "7:god:1:1"
    try:
        mod.main(["--buy", buy, "--apply", "--out", os.devnull])
        raise AssertionError("缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)
    try:
        mod.main(["--buy", buy, "--apply", "--user-said", "确认兑换", "--out", os.devnull])
        raise AssertionError("缺少 --task 应被拒绝")
    except SystemExit as e:
        assert "task" in str(e)
    try:
        mod.main(["--buy", buy, "--out", os.path.join(SCRIPTS, "tmp-out.json")])
        raise AssertionError("仓库内输出应被拒绝")
    except SystemExit as e:
        assert "仓库外" in str(e)
    print("  ok  --apply 契约/确认原话与仓库外输出门禁")


def main():
    test_catalog_and_parse_used()
    test_build_plan_batch_and_gates()
    test_js_templates()
    test_evaluate_apply_states()
    test_cli_gates()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
