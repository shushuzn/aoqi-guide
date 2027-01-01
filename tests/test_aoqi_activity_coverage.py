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
        "20250101": [
            {"name": "oldthing", "desc": "历史活动", "entryFile": "x/OldThing.ts"},
        ],
        "allscene": [
            {"name": "novemberpass", "desc": "1月通行证", "entryFile": "x/NovemberPass.ts"},
            {"name": "aoqisafe", "desc": "安全绑定", "entryFile": "x/AoqiSafe.ts"},
        ],
    }


def test_classification_and_latest_gate():
    mod = load_mod()
    manifest = mod.load_manifest()
    report = mod.build_report(fixture_config(), manifest)
    assert report["totalEntries"] == 10
    assert report["latestBuckets"] == ["20261218", "20261225", "20261231"]
    assert report["latestUncovered"] == []
    assert report["latestEntryCount"] == 7
    by_key = {r["key"]: r for r in report["entries"]}
    assert by_key["lingchudiamonddante"]["status"] == "extended"
    assert by_key["yearpay27tab2"]["status"] == "extended"
    assert by_key["seasonpves4"]["status"] == "dedicated"
    assert by_key["seasonexchangeshop"]["wrapper"] == "scripts/aoqi-s4-shop.py"
    assert by_key["lingchuwen"]["status"] == "dedicated"
    assert by_key["lingchuvictoria"]["status"] == "dedicated"
    assert by_key["oldthing"]["status"] == "archived_unwrapped" and not by_key["oldthing"]["recent"]
    assert by_key["aoqisafe"]["status"] == "archived_unwrapped" and not by_key["aoqisafe"]["recent"]
    assert by_key["novemberpass"]["status"] == "extended" and by_key["novemberpass"]["allscene"]
    assert report["statusCounts"]["extended"] == 4
    assert report["statusCounts"]["dedicated"] == 4
    print("  ok  742 口径的活动分类、最近三批零缺口与归档归属")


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
    print("  ok  最近批次漏登记即失败与仓库外输出限制")


def main():
    test_classification_and_latest_gate()
    test_missing_recent_entry_fails_and_repo_out()
    print("aoqi-activity-coverage 测试通过")


if __name__ == "__main__":
    main()
