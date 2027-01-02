#!/usr/bin/env python3
"""aoqi-source-scan.py 参数与扫描范围配置的离线回归测试。"""
from __future__ import annotations

import os

from _loader import load_module

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, "scripts")


def load_mod():
    path = os.path.join(SCRIPTS, "aoqi-source-scan.py")
    return load_module("aoqi_source_scan_for_test", path)


def test_eras_and_js():
    mod = load_mod()
    assert mod.parse_eras("灵初,神运") == ["灵初", "神运"]
    assert mod.parse_eras(" 灵初，神运 ") == ["灵初", "神运"]
    js = mod.build_scan_js(["灵初", "神运"], 850)
    assert 'const eras = ["灵初", "神运"]' in js
    assert "const throttleMs = 850" in js
    assert "packSkippedOldEra" in js and "warehouseSkippedOldEra" in js
    assert "getStageLevelDefineBySlot" in js and "stageNextPowerGain" in js
    assert "ensurePetDataHydrated(pd)" in js and "resetPetBuildCache(p)" in js
    assert "A.PetDataItem" in js and "ItemCtor.create" in js and "config/petdata.json.aqz" in js
    assert "out.errs.push('pet:' + bag" in js
    assert "pack:item " in js and "warehouse:list " in js and "warehouse:item " in js
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 0}) is True
    assert mod.scan_result_ok({"pets": [], "errs": ["pet:pack:bad"], "warehouseFailed": 0}) is False
    assert mod.scan_result_ok({"pets": [{"id": 1}], "errs": [], "warehouseFailed": 2}) is False
    assert mod.scan_result_ok(None) is False
    print("  ok  源兽扫描默认限定时代、节流参数与下一阶战力字段；单宠异常隔离与失败判定")


def main():
    test_eras_and_js()
    print("全部通过 ✓")


if __name__ == "__main__":
    main()