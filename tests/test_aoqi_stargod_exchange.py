#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aoqi-stargod-exchange.py 星神魔盒兑换接口包装的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-stargod-exchange.py")
    spec = importlib.util.spec_from_file_location("aoqi_stargod_exchange_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def catalog():
    data = {
        32: (32, "无双", 5), 63: (63, "圣战印", 5), 64: (64, "圣魔印", 5),
        66: (66, "气贯星河", 6), 69: (69, "天煞孤星", 6),
        70: (70, "神圣命魂", 6), 71: (71, "神圣战魂", 6),
        81: (81, "乘胜追击", 6), 80: (80, "万变红星", 6),
    }
    out = {}
    for did, (_, name, quality) in data.items():
        out[str(did)] = {
            "id": did, "name": name, "quality": quality, "starGodType": 1,
            "limited": did == 81, "changeable": did == 80,
        }
    return out


def snapshot(red_diamond=64, carnival=False, gold_used=0, red_used=0, inventory=None):
    inv = {"32": 1, "63": 1, "64": 14, "66": 0, "69": 0, "70": 0, "71": 1, "79": 0}
    if inventory is not None:
        inv.update(inventory)
    return {
        "ok": True, "errors": [], "catalog": catalog(), "inventory": inv,
        "balances": {"diamond": red_diamond}, "carnival": {"redStar1to1": carnival},
        "tabs": {
            "red-to-red": {"raw": {"r": 1, "b1": {"wet1": red_used}}},
            "gold-to-red": {"raw": {"r": 1, "b1": {"tet1": gold_used}}},
            "gold-to-gold": {"raw": {"r": 1, "b1": {}}},
            "purple-to-gold": {"raw": {"r": 1, "b1": {}}},
        },
    }


def test_tabs_and_parse_used():
    mod = load_mod()
    assert mod.TABS["red-to-red"]["serverId"] == 4832
    assert mod.TABS["gold-to-red"]["serverId"] == 5824
    assert mod.TABS["gold-to-red"]["needNum"] == 16 and mod.TABS["gold-to-red"]["limit"] == 1
    assert mod.parse_used({"r": 1, "b1": {"tet1": 1}}, mod.TABS["gold-to-red"]) == 1
    assert mod.parse_used({"r": 1, "b1": {"wet1": 2}}, mod.TABS["red-to-red"]) == 2
    assert mod.parse_used({"r": 1}, mod.TABS["gold-to-red"]) == 0
    ov = mod.tab_overview(snapshot(gold_used=0))
    assert ov["gold-to-red"]["remaining"] == 1 and ov["gold-to-red"]["used"] == 0
    assert ov["red-to-red"]["remaining"] == 1 and ov["red-to-red"]["needDiamond"] == 29
    print("  ok  四页签配置、serverId 与周期已兑换计数解析")


def test_parse_pick_ids():
    mod = load_mod()
    items, errs = mod.parse_pick_ids("64:14,63:1,32:1")
    assert not errs and [x["id"] for x in items] == [64, 63, 32]
    assert sum(x["num"] for x in items) == 16
    _, errs = mod.parse_pick_ids("64:14,64:2")
    assert any("重复" in e for e in errs)
    _, errs = mod.parse_pick_ids("64:x")
    assert any("格式错误" in e for e in errs)
    _, errs = mod.parse_pick_ids("")
    assert any("--pick-ids" in e for e in errs)
    print("  ok  --pick-ids 解析、重复与格式错误阻断")


def test_gold_to_red_plan():
    mod = load_mod()
    snap = snapshot()
    plan = mod.build_plan(snap, "gold-to-red", "70", "64:14,63:1,32:1", 1)
    assert plan["canApply"] is True and plan["errors"] == []
    assert plan["targetId"] == 70 and plan["targetName"] == "神圣命魂"
    assert plan["costString"] == "64:14,63:1,32:1"
    assert plan["payloadTemplate"] == {
        "bi": 1, "ci": "<运行时生成>", "prizeId": 70, "ai": 5824,
        "costId": "64:14,63:1,32:1", "n": 1,
    }
    assert "神圣命魂" in plan["guardSurface"] and "兑换" in plan["guardSurface"]
    assert "金换红→70 神圣命魂×1" == plan["guardChoice"]
    assert plan["diamondCost"] == 0 and plan["remainingBefore"] == 1

    # 限购已用尽、材料品质不符、库存不足、数量不符、目标限定/万变/品质不符均阻断
    assert "超过限购" in "；".join(mod.build_plan(snapshot(gold_used=1), "gold-to-red", "70", "64:14,63:1,32:1", 1)["errors"])
    assert "品质不符" in "；".join(mod.build_plan(snap, "gold-to-red", "70", "64:14,63:1,66:1", 1)["errors"])
    assert "库存不足" in "；".join(mod.build_plan(snap, "gold-to-red", "70", "64:15,63:1", 1)["errors"])
    assert "材料总数不符" in "；".join(mod.build_plan(snap, "gold-to-red", "70", "64:14,63:1", 1)["errors"])
    assert "限定星神" in "；".join(mod.build_plan(snap, "gold-to-red", "81", "64:14,63:1,32:1", 1)["errors"])
    assert "万变星神" in "；".join(mod.build_plan(snap, "gold-to-red", "80", "64:14,63:1,32:1", 1)["errors"])
    assert "品质不符" in "；".join(mod.build_plan(snap, "gold-to-red", "64", "64:14,63:1,32:1", 1)["errors"])
    assert "需要 --target" in "；".join(mod.build_plan(snap, "gold-to-red", None, "64:14,63:1,32:1", 1)["errors"])
    # 名称解析
    by_name = mod.build_plan(snap, "gold-to-red", "神圣命魂", "64:14,63:1,32:1", 1)
    assert by_name["targetId"] == 70 and by_name["canApply"] is True
    print("  ok  金换红计划、载荷模板与限购/品质/库存/目标阻断")


def test_red_to_red_diamond_gate():
    mod = load_mod()
    snap = snapshot(inventory={"69": 1})
    plan = mod.build_plan(snap, "red-to-red", "70", "69:1", 1)
    assert plan["canApply"] is False and plan["diamondCost"] == 29
    assert any("钻石" in e for e in plan["errors"])

    event = snapshot(carnival=True, inventory={"69": 1})
    plan_event = mod.build_plan(event, "red-to-red", "70", "69:1", 1)
    assert plan_event["canApply"] is True and plan_event["diamondCost"] == 0
    assert plan_event["limit"] == 2 and plan_event["eventBonus"] is True
    plan_used = mod.build_plan(snapshot(carnival=True, red_used=1, inventory={"69": 1}), "red-to-red", "70", "69:1", 1)
    assert plan_used["canApply"] is False and plan_used["diamondCost"] == 29
    # 不能把目标自身作为材料
    snap_self = snapshot(carnival=True, inventory={"70": 1})
    assert "自身作为材料" in "；".join(mod.build_plan(snap_self, "red-to-red", "70", "70:1", 1)["errors"])
    print("  ok  红换红钻石消耗阻断与活动免费/次数加成判定")


def test_js_templates():
    mod = load_mod()
    read_js = mod.build_read_js(7000)
    assert "1008_20240301_shop_0" in read_js and "StarGodItemService" in read_js
    assert "4832" in read_js and "5824" in read_js and "CarnivalRunService" in read_js
    assert "isNonFatalDollar" in read_js and "__WRITE_RESP_CLASSIFIER__" not in read_js
    snap = snapshot()
    plan = mod.build_plan(snap, "gold-to-red", "70", "64:14,63:1,32:1", 1)
    apply_js = mod.build_apply_js(plan, 7000, 1200)
    assert "1008_20240301_shop_2" in apply_js
    assert "classifyWriteResp" in apply_js and "__WRITE_RESP_CLASSIFIER__" not in apply_js
    assert "isNonFatalDollar" in apply_js
    assert '"costString":"64:14,63:1,32:1"' in apply_js and '"serverId":5824' in apply_js
    assert '"targetId":70' in apply_js and '"qty":1' in apply_js
    print("  ok  只读/写 JS 模板命令、配置与共享写响应分类器注入")


def test_evaluate_apply_states():
    mod = load_mod()
    plan = mod.build_plan(snapshot(), "gold-to-red", "70", "64:14,63:1,32:1", 1)
    before = {"used": 0, "inventory": {"64": 14, "63": 1, "32": 1}, "targetQty": 0}
    after_ok = {"ok": True, "used": 1, "inventory": {"64": 0, "63": 0, "32": 0}, "targetQty": 1}
    raw_ok = {"sent": True, "resp": {"r": 1}, "before": before, "after": after_ok, "errors": []}
    res = mod.evaluate_apply(plan, raw_ok)
    assert res["ok"] is True and res["writeAttempted"] == 1 and res["writeOk"] == 1
    assert res["verify"]["verified"] is True and res["ambiguousWrite"] == 0
    assert res["verify"]["deltas"]["target"] == 1 and res["verify"]["deltas"]["used"] == 1

    # 超时但回读确认成功
    raw_timeout = {"sent": True, "resp": {"__timeout": True}, "before": before, "after": after_ok, "errors": []}
    res_t = mod.evaluate_apply(plan, raw_timeout)
    assert res_t["ok"] is True and res_t["writeOk"] == 0 and res_t["ambiguousWrite"] == 1
    assert res_t["ambiguousConfirmedWrite"] == 1 and res_t["ambiguousPendingWrite"] == 0
    assert res_t["verifiedByReadback"] is True and res_t["warnings"]

    # 超时且回读不一致：保持失败并提示待复核
    after_bad = {"ok": True, "used": 0, "inventory": {"64": 14, "63": 1, "32": 1}, "targetQty": 0}
    res_bad = mod.evaluate_apply(plan, {
        "sent": True, "resp": {"__timeout": True}, "before": before, "after": after_bad, "errors": [],
    })
    assert res_bad["ok"] is False and res_bad["ambiguousWrite"] == 1
    assert res_bad["ambiguousConfirmedWrite"] == 0 and res_bad["ambiguousPendingWrite"] == 1
    assert res_bad["verify"]["verified"] is False and any("目标星神未按计划增加" in e for e in res_bad["errors"])

    # 明确失败（服务器 r=-6）
    res_fail = mod.evaluate_apply(plan, {
        "sent": True, "resp": {"r": -6}, "before": before, "after": after_bad, "errors": [],
    })
    assert res_fail["ok"] is False and res_fail["writeOk"] == 0 and res_fail["ambiguousWrite"] == 0
    assert any("写请求失败" in e for e in res_fail["errors"])

    # 写前阻断未发送
    res_pre = mod.evaluate_apply(plan, {"sent": False, "errors": ["写前材料库存不足"]})
    assert res_pre["ok"] is False and res_pre["writeAttempted"] == 0
    assert res_pre["verifiedByReadback"] is False and any("库存不足" in e for e in res_pre["errors"])
    print("  ok  写后回读成功/超时回读确认/超时未确认/明确失败/写前阻断分类")


def test_cli_gates():
    mod = load_mod()
    try:
        mod.main(["--tab", "gold-to-red", "--apply", "--out", os.devnull])
        raise AssertionError("缺少 --user-said 应被拒绝")
    except SystemExit as e:
        assert "user-said" in str(e)
    try:
        mod.main(["--tab", "gold-to-red", "--apply", "--user-said", "确认", "--out", os.devnull])
        raise AssertionError("缺少 --task 应被拒绝")
    except SystemExit as e:
        assert "task" in str(e)
    try:
        mod.main(["--tab", "gold-to-red", "--out", os.path.join(SCRIPTS, "tmp-out.json")])
        raise AssertionError("仓库内输出应被拒绝")
    except SystemExit as e:
        assert "仓库外" in str(e)
    print("  ok  --apply 契约/确认原话与仓库外输出门禁")


def main():
    test_tabs_and_parse_used()
    test_parse_pick_ids()
    test_gold_to_red_plan()
    test_red_to_red_diamond_gate()
    test_js_templates()
    test_evaluate_apply_states()
    test_cli_gates()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()
