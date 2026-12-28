#!/usr/bin/env python3
"""aoqi-activity-config.py 离线回归测试：`python3 tests/test_aoqi_activity_config.py`。"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "aoqi-activity-config.py")

FIXTURE_JS = r"""
!function(e){var l={};l.ArrayData=[
{index:1,showId:1,tabId:1,basicDescription:"旧档位金币",simpleParams:"BatchMaterial,8:1:7000,1806",daibi:"1:2",limit:"6:270",lvFlag:"NewBack30Day$1",flag1:"",flag2:""},
{index:147,showId:147,tabId:1,basicDescription:"指定精灵满级",simpleParams:"CommonEnhancePrize,-1,1792,11,7266#7268",daibi:"1:45",limit:"6:12",lvFlag:"NewBack30Day$4",flag1:"",flag2:""},
{index:155,showId:155,tabId:1,basicDescription:"金币*7000",simpleParams:"BatchMaterial,8:1:7000,1806",daibi:"1:2",limit:"6:270",lvFlag:"NewBack30Day$4",flag1:"",flag2:""},
{index:156,showId:156,tabId:2,basicDescription:"[灵初]奇迹光衍·诺亚",simpleParams:"PetOpen,7266,0",daibi:"2:420",limit:"6:1",lvFlag:"NewBack30Day$4",flag1:"",flag2:""},
{index:162,showId:162,tabId:7,basicDescription:"SSS精灵任选",simpleParams:"Choice,PetOpen,6705|PetGain,6780",daibi:"2:800",limit:"6:1",lvFlag:"NewBack30Day$4",flag1:"",flag2:""}
]}();
"""


def load_mod():
    spec = importlib.util.spec_from_file_location("aoqi_activity_config_for_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fixture_meta():
    pets = {
        156: {"index": 156, "tabId": 2, "name": "[灵初]奇迹光衍·诺亚", "exchangeType": "PetOpen", "raceId": 7266, "daibiId": 2, "cost": 420, "limit": 1},
        162: {"index": 162, "tabId": 7, "name": "SSS精灵任选", "exchangeType": "Choice", "options": [1, 2], "daibiId": 2, "cost": 800, "limit": 1},
    }
    goods = {
        147: {"index": 147, "tabId": 1, "name": "指定精灵满级", "kind": "CommonEnhancePrize", "comboType": "11", "candidates": [7266, 7268], "daibiId": 1, "cost": 45, "limit": 12},
        155: {"index": 155, "tabId": 1, "name": "金币*7000", "kind": "BatchMaterial", "grant": {"type": 8, "id": 1, "num": 7000}, "daibiId": 1, "cost": 2, "limit": 270},
    }
    return pets, goods


def test_parse_simple_and_extract():
    mod = load_mod()
    assert mod.parse_simple_params("PetOpen,7266,0") == {"kind": "PetOpen", "raceId": 7266}
    sp = mod.parse_simple_params("CommonEnhancePrize,-1,1792,11,7266#7268")
    assert sp["kind"] == "CommonEnhancePrize" and sp["comboType"] == "11" and sp["candidates"] == [7266, 7268]
    bm = mod.parse_simple_params("BatchMaterial,8:1:7000,1806")
    assert bm["grant"] == {"type": 8, "id": 1, "num": 7000}
    ch = mod.parse_simple_params("Choice,PetOpen,6705|PetGain,6780")
    assert ch["optionCount"] == 2 and len(ch["options"]) == 2
    items = mod.extract_exchange_items(FIXTURE_JS, tier=4)
    assert [x["index"] for x in items] == [147, 155, 156, 162], items
    assert items[0]["name"] == "指定精灵满级" and items[0]["candidates"] == [7266, 7268]
    assert items[1]["grant"]["num"] == 7000 and items[1]["daibiId"] == 1 and items[1]["limit"] == 270
    assert items[2]["kind"] == "PetOpen" and items[2]["raceId"] == 7266
    assert items[3]["kind"] == "Choice" and items[3]["optionCount"] == 2
    assert len(mod.extract_exchange_items(FIXTURE_JS, tier=0)) == 5
    print("  ok  parse_simple_params 与 extract_exchange_items 归一化商品字段")


def test_compare_items_and_mismatch():
    mod = load_mod()
    pets, goods = fixture_meta()
    items = mod.extract_exchange_items(FIXTURE_JS, tier=4)
    ok = mod.compare_items(items, pets, goods)
    assert ok["ok"] and ok["checked"] == 4 and ok["expectedCount"] == 4, ok
    bad = json.loads(json.dumps(items, ensure_ascii=False))
    bad[0]["cost"] = 99
    bad[0]["candidates"] = [7266]
    bad[1]["grant"] = {"type": 8, "id": 1, "num": 1}
    bad[3]["optionCount"] = 1
    res = mod.compare_items(bad, pets, goods)
    assert not res["ok"]
    joined = "\n".join(res["mismatches"])
    assert "147 cost" in joined and "147 candidates" in joined and "155 grant" in joined and "162 optionCount" in joined
    unknown = mod.compare_items(items + [{"index": 999, "kind": "BatchMaterial"}], pets, goods)
    assert any("999" in x and "未在仓库" in x for x in unknown["mismatches"])
    missing = mod.compare_items(items[:-1], pets, goods)
    assert any("162" in x and "不在官方" in x for x in missing["mismatches"])
    print("  ok  compare_items 逐项核对价格/候选/奖励/任选数量并报告缺失或多出项")


def test_offline_cli_and_repo_out_guard():
    mod = load_mod()
    with tempfile.TemporaryDirectory() as td:
        js_path = os.path.join(td, "tab4.js")
        out = os.path.join(td, "config.json")
        with open(js_path, "w", encoding="utf-8") as f:
            f.write(FIXTURE_JS)
        rc = mod.main(["--js-file", js_path, "--out", out, "--no-compare"])
        assert rc == 0
        data = json.load(open(out, encoding="utf-8"))
        assert data["schema"] == "aoqi-activity-config/1" and data["itemCount"] == 4
        assert data["items"][0]["index"] == 147 and data["sources"] == [os.path.abspath(js_path)]
        assert "compare" not in data
        banned = os.path.join(ROOT, "aoqi-activity-config-test.json")
        try:
            mod.main(["--js-file", js_path, "--out", banned, "--no-compare"])
            raise AssertionError("仓库内输出应被拒绝")
        except SystemExit as exc:
            assert "仓库外" in str(exc)
        finally:
            if os.path.exists(banned):
                os.remove(banned)
    print("  ok  CLI 离线导出且拒绝把配置快照写入仓库")


def main():
    test_parse_simple_and_extract()
    test_compare_items_and_mismatch()
    test_offline_cli_and_repo_out_guard()
    print("aoqi-activity-config 测试通过")


if __name__ == "__main__":
    main()
