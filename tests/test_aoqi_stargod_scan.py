#!/usr/bin/env python3
"""aoqi-stargod-scan.py 参数与只读采集配置的离线回归测试。"""
from __future__ import annotations

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-stargod-scan.py")
    spec = importlib.util.spec_from_file_location("aoqi_stargod_scan_for_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_eras_and_js():
    mod = load_mod()
    assert mod.parse_eras("灵初,神运") == ["灵初", "神运"]
    assert mod.parse_eras(" 灵初，神运 ") == ["灵初", "神运"]
    js = mod.build_scan_js(["灵初", "神运"], 850)
    assert 'const eras = ["灵初", "神运"]' in js
    assert "const throttleMs = 850" in js
    assert "packSkippedOldEra" not in js
    assert "warehouseSkippedOldEra" in js and "warehouseTargeted" in js
    assert "viewSinglePet" in js and "getMyPets" in js
    assert "IdealPetService" in js and "getHypotheticalPet" in js
    assert "recommendedRed" in js and "dataIndex) === 7" in js
    assert "getMyItemQuantityById" in js and "inventory" in js
    assert "_limitJobExclusion" in js and "_starGodType" in js and "_quality" in js
    assert "_changeable" in js and "_defineIdSource" in js
    assert "starGodUniquePack" in js
    assert "ensurePetDataHydrated(pd)" in js and "resetPetBuildCache(p)" in js
    assert "A.PetDataItem" in js and "ItemCtor.create" in js and "config/petdata.json.aqz" in js
    assert "out.errs.push('pet:' + bag" in js
    assert "pack:item " in js and "warehouse:list " in js and "warehouse:item " in js
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 0}) is True
    assert mod.scan_result_ok({"pets": [], "errs": ["pet:vip:bad"], "warehouseFailed": 0}) is False
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 2}) is False
    assert "indexEraNames" in js and "诸神禁忌·修伯里斯" in mod.load_index_era_names(["灵初"])
    js_era = mod.build_scan_js(["灵初"], 850, index_era_names=["诸神禁忌·修伯里斯"])
    assert '"诸神禁忌·修伯里斯"' in js_era and "__INDEX_ERA_NAMES__" not in js_era
    assert mod.scan_result_ok("bad") is False
    print("  ok  星神扫描默认限定时代、节流、推荐红星与库存字段配置；单宠异常隔离与失败判定")


def main():
    test_eras_and_js()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()