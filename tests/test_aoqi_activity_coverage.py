#!/usr/bin/env python3
"""aoqi-activity-coverage.py 离线回归测试：`python3 tests/test_aoqi_activity_coverage.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-activity-coverage.py")


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_activity_coverage_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fixture_config():
    return {
        "20261231": [
            {"name": "seasonpves4", "desc": "S4赛季灵初挑战", "entryFile": "x/SeasonPveS4.ts"},
            {"name": "seasonexchangeshop", "desc": "赛季商店", "entryFile": "x/SeasonExchangeShop.ts"},
            {"name": "yearpay27tab2", "desc": "年费Tab2-皮肤抽奖", "entryFile": "x/YearPay27Tab2.ts"},
        ],
        "20261225": [
            {"name": "lingchudiamonddante", "desc": "SS级灵初但丁钻石版全民获得", "entryFile": "x/LingChuDiamondDante.ts"},
            {"name": "lingchuwen", "desc": "灵初温挑战", "entryFile": "x/LingChuWen.ts"},
        ],
        "20261218": [
            {"name": "sssxingjiangchallenge", "desc": "SSS级星绛挑战获得", "entryFile": "x/SSSXingJiangChallenge.ts"},
            {"name": "lingchuvictoria", "desc": "灵初维多利亚", "entryFile": "x/LingChuVictoria.ts"},
        ],
        "20261211": [
            {"name": "maybeactive", "desc": "可能仍在期未包装", "entryFile": "x/MaybeActive.ts"},
        ],
        "20250101": [
            {"name": "oldthing", "desc": "历史活动", "entryFile": "x/OldThing.ts"},
            {"name": "lingchukala", "desc": "旧活动仅残留文档引用", "entryFile": "x/LingChuKala.ts"},
        ],
        "allscene": [
            {"name": "novemberpass", "desc": "1月通行证", "entryFile": "x/NovemberPass.ts"},
            {"name": "aoqisafe", "desc": "安全绑定", "entryFile": "x/AoqiSafe.ts"},
        ],
    }


def test_classification_and_latest_gate():
    mod = load_mod()
    manifest = mod.load_manifest()
    report = mod.build_report(fixture_config(), manifest, recent_buckets=4)
    assert report["totalEntries"] == 12
    assert report["latestBuckets"] == ["20261218", "20261225", "20261231"]
    assert report["latestUncovered"] == []
    assert report["latestEntryCount"] == 7
    assert report["recentWindowBuckets"] == ["20261211", "20261218", "20261225", "20261231"]
    assert report["possibleActiveUnwrapped"] == ["aoqisafe", "maybeactive"], report["possibleActiveUnwrapped"]
    assert report["allsceneUnwrapped"] == ["aoqisafe"]
    by_key = {r["key"]: r for r in report["entries"]}
    assert by_key["lingchudiamonddante"]["status"] == "extended"
    assert by_key["yearpay27tab2"]["status"] == "extended"
    assert by_key["seasonpves4"]["status"] == "dedicated"
    assert by_key["seasonexchangeshop"]["wrapper"] == "scripts/aoqi-s4-shop.py"
    assert "验证:tests/test_aoqi_s4_shop.py" in by_key["seasonexchangeshop"]["detail"]
    assert by_key["lingchuwen"]["status"] == "dedicated"
    assert by_key["lingchuvictoria"]["status"] == "dedicated"
    assert by_key["lingchukala"]["status"] == "reference_only_unwrapped"
    assert by_key["lingchukala"]["wrapper"] == ""
    assert by_key["oldthing"]["status"] == "archived_unwrapped" and not by_key["oldthing"]["recent"]
    assert by_key["maybeactive"]["status"] == "archived_unwrapped" and by_key["maybeactive"]["possibleActive"]
    assert not by_key["oldthing"]["possibleActive"]
    assert by_key["aoqisafe"]["status"] == "archived_unwrapped" and not by_key["aoqisafe"]["recent"]
    assert by_key["novemberpass"]["status"] == "extended" and by_key["novemberpass"]["allscene"]
    assert report["statusCounts"]["extended"] == 4
    assert report["statusCounts"]["dedicated"] == 4
    assert report["statusCounts"]["reference_only_unwrapped"] == 1
    assert report["statusCounts"]["archived_unwrapped"] == 3
    # 实时状态可覆盖窗口判断：明确不可参与的入口不再列入可能仍在期
    state_report = mod.build_report(fixture_config(), manifest, recent_buckets=4,
                                    state={"entries": {"maybeactive": {"available": False},
                                                       "aoqisafe": {"available": False}}})
    assert state_report["possibleActiveUnwrapped"] == [], state_report["possibleActiveUnwrapped"]
    assert state_report["liveStateProvided"] is True
    active_report = mod.build_report(fixture_config(), manifest, recent_buckets=4,
                                     state={"maybeactive": {"available": True}, "aoqisafe": False})
    assert "maybeactive" in active_report["possibleActiveUnwrapped"]
    print("  ok  742 口径的活动分类、最近三批零缺口、参考字面假阳性剔除与可能在期单列")


def test_missing_recent_entry_fails_and_repo_out():
    mod = load_mod()
    manifest = mod.load_manifest()
    cfg = fixture_config()
    cfg["20261231"].append({"name": "brandnewunwrapped", "desc": "新活动", "entryFile": "x/New.ts"})
    report = mod.build_report(cfg, manifest)
    assert report["latestUncovered"] == ["brandnewunwrapped"]
    with tempfile.TemporaryDirectory() as td:
        cfg_path = os.path.join(td, "cfg.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False)
        out = os.path.join(td, "report.json")
        assert mod.main(["--config", cfg_path, "--out", out]) == 1
        loaded = json.load(open(out, encoding="utf-8"))
        assert loaded["latestUncovered"] == ["brandnewunwrapped"]
        try:
            mod.main(["--config", cfg_path, "--out", os.path.join(ROOT, "coverage-test.json")])
            raise AssertionError("仓库内输出应被拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
        # 可能仍在期入口支持严格模式；通过实时状态文件确认全部不可参与后放行
        cfg2 = fixture_config()
        cfg2_path = os.path.join(td, "cfg2.json")
        with open(cfg2_path, "w", encoding="utf-8") as f:
            json.dump(cfg2, f, ensure_ascii=False)
        out2 = os.path.join(td, "report2.json")
        assert mod.main(["--config", cfg2_path, "--out", out2, "--recent-buckets", "4",
                         "--strict-possible-active"]) == 1
        state_path = os.path.join(td, "state.json")
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"entries": {"maybeactive": {"available": False},
                                   "aoqisafe": {"available": False}}}, f)
        assert mod.main(["--config", cfg2_path, "--out", out2, "--recent-buckets", "4",
                         "--strict-possible-active", "--state-file", state_path]) == 0
    # 登记清单中的脚本/测试不存在必须失败，防止“登记了但没脚本”
    bad = os.path.join(tempfile.mkdtemp(), "wrappers.json")
    with open(bad, "w", encoding="utf-8") as f:
        json.dump({"schema": mod.WRAPPER_SCHEMA, "wrappers": {"ghost": {
            "script": "scripts/not-exist.py", "protocol": "xt", "protocolEvidence": ["1008_"],
            "commands": ["x"], "operations": ["status"],
            "verifiedBy": "tests/test_aoqi_activity_coverage.py"}}}, f)
    try:
        mod.load_wrappers(bad)
        raise AssertionError("不存在的脚本登记应失败")
    except mod.CoverageError as exc:
        assert "脚本不存在" in str(exc)
    # 协议/命令证据必须能在脚本/验证测试中按字面找到
    with tempfile.TemporaryDirectory() as td:
        def write_wrappers(name, item):
            path = os.path.join(td, name)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"schema": mod.WRAPPER_SCHEMA, "wrappers": {"demo": item}}, f, ensure_ascii=False)
            return path
        base = {"script": "scripts/aoqi-lingchuwen.py", "protocol": "clientsa",
                "protocolEvidence": ["1019_0"], "commands": ["1019_0"],
                "operations": ["status"], "verifiedBy": "tests/test_aoqi_activity_coverage.py"}
        stale_proto = write_wrappers("stale-proto.json", dict(base, protocolEvidence=["NO_SUCH_PROTOCOL_TOKEN"]))
        try:
            mod.load_wrappers(stale_proto)
            raise AssertionError("不存在的协议证据应失败")
        except mod.CoverageError as exc:
            assert "协议证据" in str(exc)
        stale_cmd = write_wrappers("stale-cmd.json", dict(base, commands=["CMD_NOT_FOUND_9f3a"], verifiedBy="tests/test_aoqi_lingchuwen.py"))
        try:
            mod.load_wrappers(stale_cmd)
            raise AssertionError("不存在的命令证据应失败")
        except mod.CoverageError as exc:
            assert "命令证据" in str(exc)
        # 自动刷新：从官方地址获取后审计，并记录刷新元信息
        cfg_path = os.path.join(td, "activityconfig-live.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(fixture_config(), f, ensure_ascii=False)
        out = os.path.join(td, "report-live.json")
        orig_fetch = mod.fetch_config_json
        mod.fetch_config_json = lambda url, timeout=30: fixture_config()
        try:
            rc = mod.main(["--config", cfg_path, "--out", out, "--recent-buckets", "4",
                           "--refresh-config", "--config-url", "https://example.com/activityconfig.json"])
            assert rc == 0
            live = json.load(open(out, encoding="utf-8"))
            assert live["configRefreshed"] is True
            assert live["configRefresh"]["entryCountBefore"] == 12
            assert live["configRefresh"]["entryCountAfter"] == 12
            # 入口数骤降超过 20% 拒绝覆盖
            mod.fetch_config_json = lambda url, timeout=30: {"20261231": [
                {"name": "seasonpves4", "desc": "x", "entryFile": "x"}]}
            try:
                mod.refresh_config_file(cfg_path, "https://example.com/activityconfig.json")
                raise AssertionError("入口数骤降应拒绝覆盖")
            except mod.CoverageError as exc:
                assert "骤降" in str(exc)
        finally:
            mod.fetch_config_json = orig_fetch
    print("  ok  最近批次漏登记即失败、协议/命令证据校验、自动刷新与仓库外输出限制")


def main():
    test_classification_and_latest_gate()
    test_missing_recent_entry_fails_and_repo_out()
    print("aoqi-activity-coverage 测试通过")


if __name__ == "__main__":
    main()
