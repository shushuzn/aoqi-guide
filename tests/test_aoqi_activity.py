#!/usr/bin/env python3
"""aoqi-activity.py 活动领取包装的规则、开关与汇总逻辑离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-activity.py")
    spec = importlib.util.spec_from_file_location("aoqi_activity_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rules_sanity():
    mod = load_mod()
    ids = [t["id"] for t in mod.FDG_TASKS]
    assert len(ids) == 50 and len(set(ids)) == 50
    assert set(ids) == set(range(1, 53)) - {46, 47}
    assert sorted(t["id"] for t in mod.FDG_TASKS if t["disabled"]) == [2, 17, 21, 40, 45]
    assert sorted(set(t["tab"] for t in mod.FDG_TASKS)) == [1, 2, 3, 4, 5]
    assert [p["bi"] for p in mod.BILI_PRIZES] == [0, 1, 2, 3, 4]
    assert [p["need"] for p in mod.BILI_PRIZES] == [360000, 363000, 366000, 369000, 372000]
    login = {r["day"]: r for r in mod.REBACK_LOGIN_RULES}
    assert len(login) == 14
    assert login[3]["choice"] is True and login[3]["desc"] == "指定精灵神运极品"
    assert login[2]["choice"] is False and login[8]["choice"] is False
    collect = mod.REBACK_COLLECT_RULES[4]
    assert len(collect) == 16
    assert collect[9]["need"] == 300 and collect[14]["need"] == 450 and collect[15]["need"] == 480
    print("  ok  活动规则常量与红点快照一致")


def test_build_js_switches():
    mod = load_mod()
    preview = mod.build_activity_js(["fiveday", "bilibili", "reback-login", "reback-collect"], False, 1050, 8000)
    assert '"apply":false' in preview or '"apply": false' in preview
    for cmd in (
        "1008_20211105_fdt_0", "1008_20211105_fdt_1", "1019_0", "1019_1",
        "1039_0_0", "1039_0_1", "1039_2_0", "1039_2_1",
    ):
        assert cmd in preview
    assert "1039_1_" not in preview and "1019_3" not in preview
    assert "needsSelect" in preview and "A.ActUtil.getNewChangeSetId" in preview
    assert "throttleMs" in preview and "const APPLY = !!cfg.apply" in preview
    assert "runRebackSelect" in preview and "checkPetIsReachCombo" in preview
    assert "StrengthenComboItem" in preview
    apply = mod.build_activity_js(["bilibili"], True, 1200, 9000)
    assert '"apply":true' in apply or '"apply": true' in apply
    assert '"activities":["bilibili"]' in apply or '"activities": ["bilibili"]' in apply
    assert "1200" in apply and "9000" in apply
    print("  ok  默认只读、显式 --apply、只包含固定奖励领取命令")


def test_parse_activities():
    mod = load_mod()
    assert mod.parse_activities(None) == mod.SUPPORTED
    assert mod.parse_activities("bilibili, fiveday，bilibili") == ["bilibili", "fiveday"]
    try:
        mod.parse_activities("draw")
    except SystemExit:
        pass
    else:
        raise AssertionError("未知活动应被拒绝")
    print("  ok  活动名解析与未知活动拒绝")


def test_select_constants_and_config():
    mod = load_mod()
    assert mod.REBACK_ENHANCE_COMBO == "11-91-31-62-41"
    assert set(mod.REBACK_ENHANCE_RULES) == {2, 9}
    assert mod.REBACK_ENHANCE_RULES[2]["day"] == 3 and mod.REBACK_ENHANCE_RULES[9]["day"] == 10
    assert len(mod.REBACK_ENHANCE_CANDIDATES) == 93
    assert len(set(mod.REBACK_ENHANCE_CANDIDATES)) == 93
    assert 7115 in mod.REBACK_ENHANCE_CANDIDATES
    # 未提供任何自选参数时不受影响
    assert mod.build_select_config(None, None, None, None, ["reback-login"], False) is None
    # 自选参数必须显式 --apply
    try:
        mod.build_select_config("/tmp/x.json", 2, "[灵初]业火虚无·伏妖", None, ["reback-login"], False)
    except SystemExit:
        pass
    else:
        raise AssertionError("自选参数缺少 --apply 应被拒绝")
    # 必须包含 reback-login
    try:
        mod.build_select_config("/tmp/x.json", 2, "[灵初]业火虚无·伏妖", None, ["fiveday"], True)
    except SystemExit:
        pass
    else:
        raise AssertionError("未包含 reback-login 应被拒绝")
    # 不支持的 index 应被拒绝
    open("/tmp/aoqi-test-select-task.json", "w").write("{}")
    try:
        mod.build_select_config("/tmp/aoqi-test-select-task.json", 1, "x", None, ["reback-login"], True)
    except SystemExit:
        pass
    else:
        raise AssertionError("未知自选 index 应被拒绝")
    # 门禁通过时生成配置（mock guard 调用）
    calls = []
    old_run = mod.subprocess.run
    class R:
        returncode = 0
        stdout = ""
        stderr = ""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return R()
    mod.subprocess.run = fake_run
    try:
        cfg = mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "[灵初]业火虚无·伏妖", 7115, ["reback-login"], True)
    finally:
        mod.subprocess.run = old_run
    assert cfg["index"] == 2 and cfg["day"] == 3 and cfg["choice"] == "[灵初]业火虚无·伏妖"
    assert cfg["race"] == 7115 and len(cfg["candidates"]) == 93
    assert calls and calls[0][-2:] == ["--surface", "选TA：[灵初]业火虚无·伏妖"]
    js = mod.build_activity_js(["reback-login"], True, 1050, 8000, cfg)
    assert '"select":' in js and "7115" in js and "1039_0_1" in js
    # 非候选 race 应被拒绝
    mod.subprocess.run = fake_run
    try:
        try:
            mod.build_select_config("/tmp/aoqi-test-select-task.json", 2, "x", 1234, ["reback-login"], True)
        except SystemExit:
            pass
        else:
            raise AssertionError("非候选 race 应被拒绝")
    finally:
        mod.subprocess.run = old_run
    print("  ok  回归签到自选奖励门禁配置与 JS 注入")


def test_summarize():
    mod = load_mod()
    preview = mod.summarize({
        "ok": True,
        "applied": False,
        "activities": {
            "fiveday": {"ok": True, "claimable": [1, 4], "claimed": [], "failed": None, "final": None},
            "bilibili": {"ok": True, "claimable": [0, 1], "claimed": [], "initial": {"fans": 363169}, "final": None},
            "reback-login": {
                "ok": True, "claimable": [], "claimed": [],
                "needsSelect": [{"index": 2, "day": 3, "desc": "指定精灵神运极品"}], "final": None,
                "select": {"ok": True, "choice": "[灵初]业火虚无·伏妖", "petId": 217, "verified": True,
                           "error": None, "before": {"reachCombo": False}, "after": {"reachCombo": True}},
            },
            "reback-collect": {
                "ok": True, "claimable": [9, 14], "items": [{"desc": "源兽碎片*200"}, {"desc": "金币*240000"}],
                "initial": {"totalScore": 470}, "claimed": [], "final": None,
            },
        },
        "errors": [],
    })
    assert preview["applied"] is False and preview["ok"] is True
    assert preview["activities"]["fiveday"]["claimable"] == 2
    assert preview["activities"]["bilibili"]["fans"] == 363169
    assert preview["activities"]["reback-login"]["needsSelect"][0]["desc"] == "指定精灵神运极品"
    assert preview["activities"]["reback-login"]["select"]["verified"] is True
    assert preview["activities"]["reback-login"]["select"]["after"]["reachCombo"] is True
    assert preview["activities"]["reback-collect"]["remaining"] == 2
    applied = mod.summarize({
        "ok": False,
        "applied": True,
        "activities": {
            "fiveday": {"ok": False, "claimable": [1, 4], "claimed": [1], "failed": {"id": 4, "error": "server r=-1"}, "final": {"claimableCount": 1}},
        },
        "errors": ["fiveday: failed"],
    })
    assert applied["ok"] is False and applied["activities"]["fiveday"]["claimed"] == 1
    assert applied["activities"]["fiveday"]["remaining"] == 1
    assert applied["activities"]["fiveday"]["failed"]["error"] == "server r=-1"
    print("  ok  预览与执行结果汇总")


def main():
    test_rules_sanity()
    test_build_js_switches()
    test_parse_activities()
    test_select_constants_and_config()
    test_summarize()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()